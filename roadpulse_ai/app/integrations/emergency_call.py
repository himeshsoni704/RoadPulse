"""
app/integrations/emergency_call.py

Emergency Call integration using Twilio + Gemini voice.
Adapted from the Twilio birthday-call sample pattern (same /voice -> /listen
webhook loop), repointed at incident reporting.

Outbound (website Call button / high-severity auto-alert):
    POST /api/incidents/<id>/call  -> Twilio dials USER_PHONE_NUMBER and speaks summary
    /voice, /listen                -> TwiML for that outbound alert

Inbound (user dials the Twilio number to report an issue):
    POST /twilio/voice             -> answer, gather speech complaint
    POST /twilio/status            -> call status updates

Credentials (from .env):
    TWILIO_ACCOUNT_SID
    TWILIO_AUTH_TOKEN
    TWILIO_PHONE_NUMBER   (alias: TWILIO_NUMBER)
    USER_PHONE_NUMBER     (alias: EMERGENCY_CONTACT_NUMBER) — number that receives calls
    NGROK_URL             — public base URL for Twilio webhooks
"""

import os
import datetime
from flask import Blueprint, request, jsonify

from app.db import execute_db, query_db

# ─── Guard: only import Twilio/Gemini SDKs when available ──────────
try:
    from twilio.rest import Client as TwilioClient
    from twilio.twiml.voice_response import VoiceResponse
    _TWILIO_AVAILABLE = True
except ImportError:
    _TWILIO_AVAILABLE = False

try:
    from google import genai
    from google.genai import types as genai_types
    _GENAI_AVAILABLE = True
except ImportError:
    _GENAI_AVAILABLE = False

# ─── Config ───────────────────────────────────────────────────────
HIGH_SEVERITY_TYPES = {"accident", "flooding", "signal_outage"}
CONFIDENCE_THRESHOLD = float(os.getenv("EMERGENCY_CONFIDENCE_THRESHOLD", "0.8"))
VALID_TWILIO_VOICE = "Google.en-US-Neural2-F"
SPEECH_RECOGNITION_LANG = "en-US"
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")

SYSTEM_INSTRUCTION = (
    "You are an automated road-incident notification assistant calling on behalf "
    "of the RoadPulse city monitoring system. "
    "STRICT RULES: "
    "1. State the incident type, approximate location, and confidence level clearly. "
    "2. Keep the tone calm, factual, and brief -- this is an operational alert, not a chat. "
    "3. If asked for more detail, restate the same facts; don't speculate. "
    "4. Do not ask unrelated questions."
)

emergency_bp = Blueprint("emergency_call", __name__)
_twilio_client = None
_gemini_client = None
_active_calls: dict = {}  # call_sid -> incident_id (fine for single-process deployments)


def _twilio_phone() -> str | None:
    return os.getenv("TWILIO_PHONE_NUMBER") or os.getenv("TWILIO_NUMBER")


def _user_phone() -> str | None:
    """Phone that receives outbound alerts / Call-button dials."""
    return os.getenv("USER_PHONE_NUMBER") or os.getenv("EMERGENCY_CONTACT_NUMBER")


def _public_base_url() -> str | None:
    """Prefer NGROK_URL; fall back to request host when called inside a request."""
    ngrok = (os.getenv("NGROK_URL") or "").rstrip("/")
    if ngrok:
        return ngrok
    try:
        return request.url_root.rstrip("/")
    except RuntimeError:
        return None


def _twilio():
    global _twilio_client
    if _twilio_client is None and _TWILIO_AVAILABLE:
        sid = os.getenv("TWILIO_ACCOUNT_SID")
        token = os.getenv("TWILIO_AUTH_TOKEN")
        if not sid or not token:
            print("[emergency_call] TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN missing")
            return None
        _twilio_client = TwilioClient(sid, token)
    return _twilio_client


def _gemini_chat():
    global _gemini_client
    if _gemini_client is None and _GENAI_AVAILABLE:
        _gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    if _gemini_client is None:
        return None
    return _gemini_client.chats.create(
        model=GEMINI_MODEL,
        config=genai_types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION),
    )


def _log_call(incident_id: int | None, call_sid: str, status: str):
    try:
        execute_db(
            "INSERT INTO emergency_calls (incident_id, call_sid, status, timestamp) VALUES (?, ?, ?, ?)",
            (incident_id or 0, call_sid, status, datetime.datetime.utcnow().isoformat()),
        )
    except Exception as e:
        print(f"[emergency_call] log failed: {e}")


def _incident_summary(row) -> str:
    incident_type = row["incident_type"] if row else "unknown"
    notes = ""
    if row:
        try:
            notes = row["notes"] or ""
        except (KeyError, IndexError, TypeError):
            notes = ""
    location_desc = notes or "unknown location"
    confidence = 0.0
    if row:
        try:
            confidence = float(row["confidence_score"] or 0)
        except (KeyError, IndexError, TypeError, ValueError):
            confidence = 0.0
    return (
        f"RoadPulse alert. A {incident_type} incident was reported near {location_desc}, "
        f"with {round(confidence * 100)} percent confidence. "
        f"Please take appropriate action."
    )


def should_trigger_emergency_call(incident_type: str, confidence_score: float) -> bool:
    return incident_type in HIGH_SEVERITY_TYPES and confidence_score >= CONFIDENCE_THRESHOLD


def place_outbound_call(incident_id: int, summary: str | None = None) -> str | None:
    """
    Dial USER_PHONE_NUMBER via Twilio and play the incident summary.
    Used by the website Call button and by auto high-severity alerts.
    """
    if not _TWILIO_AVAILABLE:
        print("[emergency_call] Twilio SDK not installed -- skipping call.")
        return None

    client = _twilio()
    base = _public_base_url()
    to_number = _user_phone()
    twilio_number = _twilio_phone()

    if not client:
        return None
    if not all([base, to_number, twilio_number]):
        print(
            "[emergency_call] Missing NGROK_URL / USER_PHONE_NUMBER / TWILIO_PHONE_NUMBER "
            "-- skipping call."
        )
        return None

    try:
        call = client.calls.create(
            url=f"{base}/voice?incident_id={incident_id}",
            status_callback=f"{base}/twilio/status",
            status_callback_event=["initiated", "ringing", "answered", "completed"],
            to=to_number,
            from_=twilio_number,
        )
        _active_calls[call.sid] = incident_id
        _log_call(incident_id, call.sid, "initiated")
        return call.sid
    except Exception as e:
        _log_call(incident_id, "N/A", f"failed: {e}")
        print(f"[emergency_call] place_outbound_call failed: {e}")
        return None


def trigger_emergency_call(
    incident_id: int,
    incident_type: str,
    location_desc: str,
    confidence_score: float,
) -> str | None:
    """
    Call this after an incident is scored. Fires a Twilio call if it meets
    the severity + confidence threshold. No-op otherwise.
    Returns the call SID or None.
    """
    if not should_trigger_emergency_call(incident_type, confidence_score):
        return None
    return place_outbound_call(incident_id)


def _save_voice_complaint(transcript: str, call_sid: str | None = None) -> int:
    """Persist an inbound phone complaint into the incidents table."""
    note = (transcript or "").strip()[:500] or "Voice complaint (no speech captured)"
    device_id = f"twilio:{call_sid or 'unknown'}"

    # Ensure device row exists
    existing = query_db(
        "SELECT id FROM devices WHERE device_id = ?",
        (device_id,),
        one=True,
    )
    if not existing:
        try:
            execute_db(
                "INSERT INTO devices (device_id, device_name, last_seen, total_reports, is_active) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    device_id,
                    "Twilio Voice Caller",
                    datetime.datetime.utcnow().isoformat(),
                    1,
                    1,
                ),
            )
        except Exception:
            pass

    incident_id = execute_db(
        "INSERT INTO incidents "
        "(device_id, latitude, longitude, gps_accuracy, incident_type, severity_level, "
        "confidence_score, notes, is_duplicate) "
        "VALUES (?, 0.0, 0.0, 999.0, 'other', 'medium', 0.5, ?, 0)",
        (device_id, note),
    )
    try:
        execute_db(
            "UPDATE incidents SET source = ?, location_desc = ?, status = ? WHERE id = ?",
            ("twilio_voice", note, "PENDING", incident_id),
        )
    except Exception:
        pass
    return incident_id


# ─── Website Call button API ───────────────────────────────────────

@emergency_bp.route("/api/incidents/<int:incident_id>/call", methods=["POST"])
def api_call_incident(incident_id: int):
    """
    Website Call button: Twilio calls the configured phone number and
    speaks a short summary of the reported issue.
    """
    if not _TWILIO_AVAILABLE:
        return jsonify({"success": False, "error": "Twilio SDK not installed"}), 503

    row = query_db(
        "SELECT id, incident_type, notes, confidence_score FROM incidents WHERE id = ?",
        (incident_id,),
        one=True,
    )
    if not row:
        return jsonify({"success": False, "error": "Incident not found"}), 404

    if not _user_phone() or not _twilio_phone() or not os.getenv("TWILIO_ACCOUNT_SID"):
        return jsonify({
            "success": False,
            "error": "Twilio not configured. Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, "
                     "TWILIO_PHONE_NUMBER, USER_PHONE_NUMBER, and NGROK_URL in .env",
        }), 503

    call_sid = place_outbound_call(incident_id)
    if not call_sid:
        return jsonify({"success": False, "error": "Failed to place call"}), 500

    return jsonify({
        "success": True,
        "call_sid": call_sid,
        "message": "Calling the configured phone number with the issue summary.",
    }), 200


# ─── Outbound alert TwiML ──────────────────────────────────────────

@emergency_bp.route("/voice", methods=["POST", "GET"])
def voice():
    if not _TWILIO_AVAILABLE:
        return "Twilio not configured", 500

    incident_id = request.args.get("incident_id")
    resp = VoiceResponse()

    row = None
    if incident_id:
        row = query_db(
            "SELECT incident_type, notes, confidence_score FROM incidents WHERE id = ?",
            (incident_id,),
            one=True,
        )

    greeting = _incident_summary(row) if row else (
        "RoadPulse alert. An incident was reported, but details could not be retrieved."
    )

    resp.say(greeting, voice=VALID_TWILIO_VOICE, language=SPEECH_RECOGNITION_LANG)
    resp.gather(
        input="speech",
        action=f"/listen?incident_id={incident_id}",
        timeout=5,
        speech_timeout="auto",
        language=SPEECH_RECOGNITION_LANG,
    )
    return str(resp), 200, {"Content-Type": "application/xml"}


@emergency_bp.route("/listen", methods=["POST"])
def listen():
    if not _TWILIO_AVAILABLE:
        return "Twilio not configured", 500

    incident_id = request.args.get("incident_id")
    user_text = request.values.get("SpeechResult", "")
    resp = VoiceResponse()

    if not user_text:
        resp.say("I didn't hear anything. Could you repeat that?", voice=VALID_TWILIO_VOICE)
        resp.gather(input="speech", action=f"/listen?incident_id={incident_id}", timeout=5)
        return str(resp), 200, {"Content-Type": "application/xml"}

    if any(phrase in user_text.lower() for phrase in ["goodbye", "hang up", "bye", "acknowledged"]):
        resp.say("Understood, ending call. Goodbye.", voice=VALID_TWILIO_VOICE)
        resp.hangup()
        return str(resp), 200, {"Content-Type": "application/xml"}

    chat = _gemini_chat()
    if chat:
        try:
            ai_response = chat.send_message(user_text)
            ai_text = ai_response.text.strip()
        except Exception:
            ai_text = "I'm sorry, I missed that. Can you say it again?"
    else:
        ai_text = "AI assistant is not available right now."

    resp.say(ai_text, voice=VALID_TWILIO_VOICE, language=SPEECH_RECOGNITION_LANG)
    resp.gather(input="speech", action=f"/listen?incident_id={incident_id}", timeout=5)
    return str(resp), 200, {"Content-Type": "application/xml"}


# ─── Inbound: user calls Twilio number to report an issue ──────────

@emergency_bp.route("/twilio/voice", methods=["POST", "GET"])
def twilio_voice_inbound():
    """
    Twilio Voice webhook for incoming calls.
    Answers, asks for the complaint, then gathers speech.
    """
    if not _TWILIO_AVAILABLE:
        return "Twilio not configured", 500

    resp = VoiceResponse()
    resp.say(
        "Thank you for calling RoadPulse. "
        "Please briefly describe the road issue after the tone. "
        "Include the type of problem and the location if you can.",
        voice=VALID_TWILIO_VOICE,
        language=SPEECH_RECOGNITION_LANG,
    )
    resp.gather(
        input="speech",
        action="/twilio/voice/collect",
        timeout=8,
        speech_timeout="auto",
        language=SPEECH_RECOGNITION_LANG,
    )
    # If gather times out with no speech
    resp.say(
        "We did not catch that. Please call again to report the issue. Goodbye.",
        voice=VALID_TWILIO_VOICE,
    )
    resp.hangup()
    return str(resp), 200, {"Content-Type": "application/xml"}


@emergency_bp.route("/twilio/voice/collect", methods=["POST"])
def twilio_voice_collect():
    """Receive speech from inbound caller and save complaint to the database."""
    if not _TWILIO_AVAILABLE:
        return "Twilio not configured", 500

    transcript = request.values.get("SpeechResult", "").strip()
    call_sid = request.values.get("CallSid")
    resp = VoiceResponse()

    if not transcript:
        resp.say(
            "Sorry, I could not hear your report. Please try calling again.",
            voice=VALID_TWILIO_VOICE,
        )
        resp.hangup()
        return str(resp), 200, {"Content-Type": "application/xml"}

    try:
        incident_id = _save_voice_complaint(transcript, call_sid)
        _log_call(incident_id, call_sid or "N/A", "inbound_saved")
        resp.say(
            f"Thank you. Your report has been saved as number {incident_id}. "
            f"Our team will review it. Goodbye.",
            voice=VALID_TWILIO_VOICE,
        )
    except Exception as e:
        print(f"[emergency_call] inbound save failed: {e}")
        resp.say(
            "Sorry, we could not save your report right now. Please try again later.",
            voice=VALID_TWILIO_VOICE,
        )

    resp.hangup()
    return str(resp), 200, {"Content-Type": "application/xml"}


@emergency_bp.route("/twilio/status", methods=["POST"])
def twilio_status():
    """Twilio status callback (completed, failed, busy, etc.)."""
    call_sid = request.values.get("CallSid", "unknown")
    call_status = request.values.get("CallStatus", "unknown")
    incident_id = _active_calls.get(call_sid)
    _log_call(incident_id, call_sid, call_status)
    if call_status in ("completed", "failed", "busy", "no-answer", "canceled"):
        _active_calls.pop(call_sid, None)
    return ("", 204)
