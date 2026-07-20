"""
app/integrations/instagram_bot.py

Instagram Reporting channel, adapted from your working instagrapi DM-bot
pattern (session state machine, JSON-extraction via LLM, media reaction).
Repointed from FoodHub/MySQL orders to RoadPulse/SQLite incident reports,
and images now route through the existing Gemini image-validation
pipeline instead of a generic "looks delicious" reaction.

Credentials moved to env vars -- they were hard-coded in the original.

Run modes (unchanged from your original):
    python app/integrations/instagram_bot.py                  -> bot loop
    python app/integrations/instagram_bot.py <handle> <msg>    -> CLI single DM
"""

import os
import time
import json
import sqlite3
import datetime
from pathlib import Path
from instagrapi import Client
from openai import OpenAI

from app.utils.scoring import predict_confidence, encode_incident_type
from app.utils.trust_score import get_trust_score

# ─── CONFIG (env vars, not hard-coded) ───────────────────────
INSTAGRAM_USERNAME = os.getenv("INSTAGRAM_USERNAME")
INSTAGRAM_PASSWORD = os.getenv("INSTAGRAM_PASSWORD")
GROQ_API_KEY = os.getenv("GROQ_API_KEY")
DB_PATH = os.getenv("ROADPULSE_DB_PATH", "roadpulse.db")
SESSION_FILE = Path(__file__).parent / "instagram_session.json"

groq = OpenAI(api_key=GROQ_API_KEY, base_url="https://api.groq.com/openai/v1")
MODEL = "llama-3.3-70b-versatile"

INCIDENT_TYPES = ["pothole", "accident", "flooding", "debris", "signal_outage", "other"]


# ─── DB ───────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def save_incident_from_instagram(insta_username: str, state: dict):
    """Mirrors save_order() from your food bot, but writes to the
    RoadPulse incidents schema instead of FoodHub orders."""
    conn = get_db()
    cur = conn.cursor()

    cur.execute("SELECT device_id FROM device_socials WHERE handle = ? AND platform = 'instagram'", (insta_username,))
    row = cur.fetchone()
    device_id = row["device_id"] if row else f"ig:{insta_username}"

    trust = get_trust_score(device_id)
    incident_type_code = encode_incident_type(state.get("incident_type", "other"))

    confidence = predict_confidence({
        "base_score": 1.0,
        "gps_accuracy_factor": 0.7,  # Instagram reports have no GPS, only text location
        "duplicate_factor": 1.0,
        "device_trust_score": trust,
        "hour_of_day": datetime.datetime.utcnow().hour,
        "image_validation_passed": 1.0 if state.get("image_validated") else 0.0,
        "incident_type_code": incident_type_code,
    })

    cur.execute(
        "INSERT INTO incidents (source, device_id, incident_type, location_desc, confidence_score, created_at, status) "
        "VALUES (?, ?, ?, ?, ?, ?, 'PENDING')",
        ("instagram", device_id, state.get("incident_type"), state.get("location"), confidence,
         datetime.datetime.utcnow().isoformat()),
    )
    incident_id = cur.lastrowid
    conn.commit()
    conn.close()
    return incident_id, confidence


# ─── LLM CONVERSATION (same pattern as your food bot) ─────────
def build_system_prompt():
    types_text = ", ".join(INCIDENT_TYPES)
    return f"""You are a RoadPulse incident-reporting assistant on Instagram DM.
Keep replies SHORT (max 2 sentences).

Valid incident types: {types_text}

Rules:
- Collect: incident_type (must be one of the valid types), location (text description),
  and encourage a photo if none was sent yet
- NEVER re-ask for info already given
- Ask ONLY ONE question at a time
- Once incident_type and location are collected, confirm and thank the reporter

Always respond ONLY in this JSON format:
{{
  "reply": "short Instagram-style reply here",
  "extracted": {{
    "incident_type": "...",
    "location": "..."
  }}
}}
Only include fields in "extracted" that were just mentioned. Use null for fields not mentioned."""


def get_missing(state):
    missing = []
    if not state.get("incident_type"):
        missing.append("incident type")
    if not state.get("location"):
        missing.append("location")
    return missing


def update_state(state, extracted):
    if extracted.get("incident_type"):
        state["incident_type"] = extracted["incident_type"]
    if extracted.get("location"):
        state["location"] = extracted["location"]
    return state


def clean_reply(text):
    if "{" in text:
        text = text[:text.index("{")].strip()
    return text.strip()


def process_message(user_input, history, state, system_prompt):
    history.append({"role": "user", "content": user_input})
    messages = [{"role": "system", "content": system_prompt}] + history
    messages.append({
        "role": "system",
        "content": f"Current report: {json.dumps(state)}\nStill missing: {get_missing(state)}"
    })

    try:
        response = groq.chat.completions.create(model=MODEL, messages=messages, temperature=0.4)
        raw = response.choices[0].message.content.strip()
        if raw.startswith("```"):
            raw = raw.split("```")[1]
            if raw.startswith("json"):
                raw = raw[4:]
        raw = raw.strip()

        parsed = json.loads(raw)
        reply = clean_reply(parsed.get("reply", "Got it 👍"))
        extracted = parsed.get("extracted", {})
        if extracted:
            state = update_state(state, extracted)

        history.append({"role": "assistant", "content": reply})
        is_complete = len(get_missing(state)) == 0
        return reply, history, state, is_complete

    except json.JSONDecodeError:
        reply = clean_reply(raw) if "raw" in locals() else "Sorry, could you say that again?"
        history.append({"role": "assistant", "content": reply})
        return reply, history, state, False
    except Exception as e:
        return f"Sorry, something went wrong: {e}", history, state, False


def analyze_and_validate_media(url, media_type="image"):
    """
    Routes the image through the SAME Gemini image-validation pipeline
    used by the main app, instead of the old generic food-reaction call.
    """
    from ai.image_validation import validate_incident_image  # existing pipeline, unchanged

    result = validate_incident_image(url)  # expected: {"valid": bool, "reason": str}
    if result.get("valid"):
        reaction = "Got the photo, thanks — that helps confirm the report."
    else:
        reaction = f"That image couldn't be used ({result.get('reason', 'unclear photo')}) — got another one?"
    return reaction, result.get("valid", False)


def instagram_login():
    cl = Client()
    if SESSION_FILE.exists():
        try:
            cl.load_settings(SESSION_FILE)
            cl.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
            cl.get_timeline_feed()
            print(f"✅ Logged in via saved session as {INSTAGRAM_USERNAME}")
            return cl
        except Exception as e:
            print(f"⚠️ Saved session invalid ({e}), logging in fresh...")
            SESSION_FILE.unlink(missing_ok=True)
    try:
        cl.login(INSTAGRAM_USERNAME, INSTAGRAM_PASSWORD)
        cl.dump_settings(SESSION_FILE)
        print(f"✅ Fresh login successful, session saved to {SESSION_FILE}")
        return cl
    except Exception as e:
        print(f"❌ Instagram login failed: {e}")
        return None


def run_instagram_bot():
    cl = instagram_login()
    if not cl:
        return

    system_prompt = build_system_prompt()
    user_sessions = {}
    thread_last_seen = {}

    print("\n📱 Listening for Instagram DMs (incident reports)...\n")

    while True:
        try:
            threads = cl.direct_threads()
            for thread in threads:
                if not thread.messages:
                    continue
                msg = thread.messages[0]
                thread_id = thread.id
                if thread_last_seen.get(thread_id) == msg.id:
                    continue

                user_id = str(msg.user_id)
                username = cl.user_info(msg.user_id).username
                if username == INSTAGRAM_USERNAME:
                    thread_last_seen[thread_id] = msg.id
                    continue

                if user_id not in user_sessions:
                    user_sessions[user_id] = {
                        "history": [],
                        "state": {"incident_type": None, "location": None, "image_validated": False},
                    }

                session = user_sessions[user_id]

                if msg.text:
                    reply, session["history"], session["state"], is_complete = process_message(
                        msg.text, session["history"], session["state"], system_prompt
                    )
                    cl.direct_send(reply, [msg.user_id])

                    if is_complete:
                        incident_id, confidence = save_incident_from_instagram(username, session["state"])
                        confirm = f"✅ Report #{incident_id} logged (confidence {round(confidence * 100)}%). Thanks!"
                        cl.direct_send(confirm, [msg.user_id])
                        del user_sessions[user_id]
                else:
                    media_to_process = []
                    if msg.media:
                        media_to_process = msg.media if isinstance(msg.media, list) else [msg.media]
                    if hasattr(msg, "media_share") and msg.media_share:
                        media_to_process.append(msg.media_share)
                    for m in media_to_process:
                        url = getattr(m, "thumbnail_url", getattr(m, "url", None))
                        if url:
                            mt = getattr(m, "media_type", 1)
                            media_type_str = "image" if mt == 1 else "video"
                            reaction, is_valid = analyze_and_validate_media(url, media_type_str)
                            session["state"]["image_validated"] = is_valid
                            cl.direct_send(reaction, [msg.user_id])

                thread_last_seen[thread_id] = msg.id
        except Exception as e:
            err_msg = str(e).lower()
            if any(x in err_msg for x in ["challenge", "checkpoint", "404", "login_required"]):
                print(f"❌ Instagram Challenge/Auth Error: {e}")
                print("⌛  Backing off for 5 minutes...")
                time.sleep(300)
            else:
                print(f"⚠️ Loop error: {e}")
                time.sleep(10)

        time.sleep(5)


if __name__ == "__main__":
    import sys

    if len(sys.argv) >= 3:
        target_handle = sys.argv[1].replace("@", "")
        dm_message = sys.argv[2]
        cl = instagram_login()
        if cl:
            try:
                target_user_id = cl.user_id_from_username(target_handle)
                cl.direct_send(dm_message, [target_user_id])
                print(f"✅ DM sent to @{target_handle}: {dm_message}")
            except Exception as e:
                print(f"❌ Failed to send DM to @{target_handle}: {e}")
        else:
            print("❌ Instagram login failed — DM not sent.")
    else:
        run_instagram_bot()
