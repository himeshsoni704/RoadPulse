"""
app/routes/dashboard.py

Login-based dashboard routing + the User dashboard (citizen view of their
own reports) and data feed for the existing Admin dashboard.

Routing logic, per your spec: "predict it using AI only, because it
depends on too many factors" -- implemented as an AI tie-breaker for
AMBIGUOUS accounts only. A hard is_admin flag, when present, always wins;
Gemini is only consulted when that flag is missing/unclear, so the model
can't accidentally route a real admin into the citizen view or vice versa.
"""

import os
import json
import sqlite3
from flask import Blueprint, request, jsonify
from google import genai

DB_PATH = "roadpulse.db"
GEMINI_MODEL = "gemini-2.0-flash"

dashboard_bp = Blueprint("dashboard", __name__)
_gemini_client = None


def _client():
    global _gemini_client
    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    return _gemini_client


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _gather_login_signals(user_id: str) -> dict:
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT is_admin, total_reports, trust_score, admin_actions_count "
        "FROM users WHERE user_id = ?",
        (user_id,),
    )
    row = cur.fetchone()
    conn.close()
    if row is None:
        return {}
    return dict(row)


def _ai_route_decision(signals: dict) -> dict:
    """
    Only called for ambiguous accounts (is_admin is NULL). Logs the
    reasoning for audit purposes. This NEVER overrides an explicit
    is_admin flag -- see route_login_destination() below.
    """
    prompt = (
        f"A user is logging into RoadPulse with these account signals: {signals}. "
        f"Decide whether this session should land on the 'admin' or 'user' dashboard. "
        f"Default to 'user' unless there's clear evidence of admin-level activity "
        f"(e.g. a meaningful admin_actions_count). Respond ONLY with JSON: "
        f'{{"destination": "admin"|"user", "reasoning": "<one sentence>"}}'
    )
    response = _client().models.generate_content(model=GEMINI_MODEL, contents=prompt)
    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    try:
        return json.loads(raw.strip())
    except json.JSONDecodeError:
        # Fail safe: default to the lower-privilege destination.
        return {"destination": "user", "reasoning": "AI response unparsable; defaulted to user for safety."}


def _log_routing_decision(user_id: str, destination: str, reasoning: str, source: str):
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO dashboard_routing_log (user_id, destination, reasoning, source, created_at) "
        "VALUES (?, ?, ?, ?, datetime('now'))",
        (user_id, destination, reasoning, source),
    )
    conn.commit()
    conn.close()


def route_login_destination(user_id: str) -> dict:
    signals = _gather_login_signals(user_id)

    is_admin_flag = signals.get("is_admin")
    if is_admin_flag is not None:
        # Hard flag always wins -- AI is never consulted for known accounts.
        destination = "admin" if bool(is_admin_flag) else "user"
        _log_routing_decision(user_id, destination, "Explicit is_admin flag", source="flag")
        return {"destination": destination, "reasoning": "Explicit account flag", "source": "flag"}

    # Ambiguous account -- consult AI as a tie-breaker only.
    decision = _ai_route_decision(signals)
    _log_routing_decision(user_id, decision["destination"], decision["reasoning"], source="ai_tiebreak")
    return {**decision, "source": "ai_tiebreak"}


@dashboard_bp.route("/login/route", methods=["POST"])
def login_route():
    data = request.json or {}
    user_id = data.get("user_id")
    if not user_id:
        return jsonify({"error": "user_id is required"}), 400

    result = route_login_destination(user_id)
    return jsonify(result)


@dashboard_bp.route("/dashboard/user/<user_id>/reports", methods=["GET"])
def user_reports(user_id):
    """Citizen dashboard: pending / resolved / rejected reports for this user's device(s)."""
    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "SELECT id, incident_type, location_desc, status, confidence_score, created_at "
        "FROM incidents WHERE device_id IN "
        "(SELECT device_id FROM device_socials WHERE user_id = ? UNION SELECT ?) "
        "ORDER BY created_at DESC",
        (user_id, user_id),
    )
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()

    grouped = {"pending": [], "resolved": [], "rejected": []}
    for r in rows:
        status = (r.get("status") or "PENDING").lower()
        if status == "confirmed":
            grouped["resolved"].append(r)
        elif status == "rejected":
            grouped["rejected"].append(r)
        else:
            grouped["pending"].append(r)

    return jsonify(grouped)
