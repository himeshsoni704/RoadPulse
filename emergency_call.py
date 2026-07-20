"""
app/integrations/emergency_call.py

Emergency Call & Report integration, adapted from your working Twilio +
Gemini voice-call script. Same webhook pattern (/voice -> /listen),
same call-trigger structure -- just repointed at incident reporting
instead of the birthday-greeting persona, and with credentials moved
to env vars (they were hard-coded in the original snippet).

Wire this Blueprint into your main Flask app with:
    from app.integrations.emergency_call import emergency_bp, maybe_trigger_emergency_call
    app.register_blueprint(emergency_bp)

Trigger condition (per your spec): high-severity incident type +
high confidence score. Call trigger_emergency_call() from wherever
an incident finishes scoring.
"""

import os
import sqlite3
import datetime
from flask import Blueprint, request
from twilio.rest import Client
from twilio.twiml.voice_response import VoiceResponse
from google import genai
from google.genai import types

DB_PATH = "roadpulse.db"

HIGH_SEVERITY_TYPES = {"accident", "flooding", "signal_outage"}
CONFIDENCE_THRESHOLD = 0.8

VALID_TWILIO_VOICE = "Google.en-US-Neural2-F"
SPEECH_RECOGNITION_LANG = "en-US"

SYSTEM_INSTRUCTION = (
    "You are an automated road-incident notification assistant calling on behalf "
    "of the RoadPulse city monitoring system. "
    "STRICT RULES: "
    "1. State the incident type, approximate location, and confidence level clearly. "
    "2. Keep the tone calm, factual, and brief -- this is an operational alert, not a chat. "
    "3. If asked for more detail, restate the same facts, don't speculate. "
    "4. Do not ask unrelated questions."
)

_twilio_client = None
_gemini_client = None
_active_calls = {}  # in-memory map: call_sid -> incident_id (fine for single-instance deployments)

emergency_bp = Blueprint("emergency_call", __name__)


def _twilio():
    global _twilio_client
    if _twilio_client is None:
        _twilio_client = Client(os.getenv("TWILIO_ACCOUNT_SID"), os.getenv("TWILIO_AUTH_TOKEN"))
    return _twilio_client


def _gemini_chat():
    global _gemini_client
    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    return _gemini_client.chats.create(
        model="gemini-2.0-flash",
        config=types.GenerateContentConfig(system_instruction=SYSTEM_INSTRUCTION),
    )


def _log_call(incident_id: int, call_sid: str, status: str):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO emergency_calls (incident_id, call_sid, status, timestamp) VALUES (?, ?, ?, ?)",
        (incident_id, call_sid, status, datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()


def should_trigger_emergency_call(incident_type: str, confidence_score: float) -> bool:
    return incident_type in HIGH_SEVERITY_TYPES and confidence_score >= CONFIDENCE_THRESHOLD


def trigger_emergency_call(incident_id: int, incident_type: str, location_desc: str, confidence_score: float):
    """
    Call this after an incident is scored. Fires a Twilio call if it meets
    the severity + confidence threshold. No-op otherwise.
    """
    if not should_trigger_emergency_call(incident_type, confidence_score):
        return None

    ngrok_url = os.getenv("NGROK_URL")
    to_number = os.getenv("EMERGENCY_CONTACT_NUMBER")
    twilio_number = os.getenv("TWILIO_NUMBER")

    try:
        call = _twilio().calls.create(
            url=f"{ngrok_url}/voice?incident_id={incident_id}",
            to=to_number,
            from_=twilio_number,
        )
        _active_calls[call.sid] = incident_id
        _log_call(incident_id, call.sid, "initiated")
        return call.sid
    except Exception as e:
        _log_call(incident_id, "N/A", f"failed: {e}")
        return None


@emergency_bp.route("/voice", methods=["POST"])
def voice():
    incident_id = request.args.get("incident_id")
    resp = VoiceResponse()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT incident_type, location_desc, confidence_score FROM incidents WHERE id = ?",
        (incident_id,),
    )
    row = cur.fetchone()
    conn.close()

    if row:
        incident_type, location_desc, confidence = row
        greeting = (
            f"RoadPulse alert. A {incident_type} was reported near {location_desc}, "
            f"with {round(confidence * 100)} percent confidence."
        )
    else:
        greeting = "RoadPulse alert. An incident was reported, but details could not be retrieved."

    resp.say(greeting, voice=VALID_TWILIO_VOICE, language=SPEECH_RECOGNITION_LANG)
    resp.gather(
        input="speech",
        action=f"/listen?incident_id={incident_id}",
        timeout=5,
        speech_timeout="auto",
        language=SPEECH_RECOGNITION_LANG,
    )
    return str(resp)


@emergency_bp.route("/listen", methods=["POST"])
def listen():
    incident_id = request.args.get("incident_id")
    user_text = request.values.get("SpeechResult", "")
    resp = VoiceResponse()

    if not user_text:
        resp.say("I didn't hear anything. Could you repeat that?", voice=VALID_TWILIO_VOICE)
        resp.gather(input="speech", action=f"/listen?incident_id={incident_id}", timeout=5)
        return str(resp)

    if any(phrase in user_text.lower() for phrase in ["goodbye", "hang up", "bye", "acknowledged"]):
        resp.say("Understood, ending call. Goodbye.", voice=VALID_TWILIO_VOICE)
        resp.hangup()
        return str(resp)

    try:
        chat = _gemini_chat()
        ai_response = chat.send_message(user_text)
        ai_text = ai_response.text.strip()
    except Exception:
        ai_text = "I'm sorry, I missed that. Can you say it again?"

    resp.say(ai_text, voice=VALID_TWILIO_VOICE, language=SPEECH_RECOGNITION_LANG)
    resp.gather(input="speech", action=f"/listen?incident_id={incident_id}", timeout=5)
    return str(resp)
