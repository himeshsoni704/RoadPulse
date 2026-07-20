"""
app/routes/community_validation.py

Community Validation endpoints: public confirm/reject votes on existing
incidents, plus additional-photo upload. Feeds back into both the
confidence model (as a feature, once you retrain on it) and the citizen
trust score of the voting device.

Schema addition needed (see migrations/schema_updates.sql):
    CREATE TABLE IF NOT EXISTS incident_validations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        incident_id INTEGER NOT NULL,
        device_id TEXT NOT NULL,
        vote TEXT NOT NULL,          -- 'confirm' | 'reject'
        note TEXT,
        created_at TEXT NOT NULL,
        UNIQUE(incident_id, device_id)  -- one vote per device per incident
    );
"""

import sqlite3
import datetime
from flask import Blueprint, request, jsonify

from app.utils.trust_score import apply_validation_vote_outcome

DB_PATH = "roadpulse.db"
CONSENSUS_THRESHOLD = 3  # min votes before a consensus outcome is locked in

validation_bp = Blueprint("community_validation", __name__)


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


@validation_bp.route("/incidents/<int:incident_id>/validate", methods=["POST"])
def validate_incident(incident_id):
    data = request.json or {}
    device_id = data.get("device_id")
    vote = data.get("vote")
    note = data.get("note")

    if vote not in ("confirm", "reject"):
        return jsonify({"error": "vote must be 'confirm' or 'reject'"}), 400
    if not device_id:
        return jsonify({"error": "device_id is required"}), 400

    conn = get_db()
    cur = conn.cursor()

    try:
        cur.execute(
            "INSERT INTO incident_validations (incident_id, device_id, vote, note, created_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (incident_id, device_id, vote, note, datetime.datetime.utcnow().isoformat()),
        )
        conn.commit()
    except sqlite3.IntegrityError:
        conn.close()
        return jsonify({"error": "This device has already voted on this incident"}), 409

    # Check for consensus
    cur.execute(
        "SELECT vote, COUNT(*) as c FROM incident_validations WHERE incident_id = ? GROUP BY vote",
        (incident_id,),
    )
    tally = {row["vote"]: row["c"] for row in cur.fetchall()}
    total_votes = sum(tally.values())

    consensus_reached = False
    consensus_outcome = None
    if total_votes >= CONSENSUS_THRESHOLD:
        confirm_votes = tally.get("confirm", 0)
        reject_votes = tally.get("reject", 0)
        if confirm_votes != reject_votes:  # avoid ties
            consensus_outcome = "confirm" if confirm_votes > reject_votes else "reject"
            consensus_reached = True

            new_status = "CONFIRMED" if consensus_outcome == "confirm" else "REJECTED"
            cur.execute("UPDATE incidents SET status = ? WHERE id = ?", (new_status, incident_id))
            conn.commit()

            # Update trust score for every device that voted, based on agreement with consensus
            cur.execute(
                "SELECT device_id, vote FROM incident_validations WHERE incident_id = ?",
                (incident_id,),
            )
            for row in cur.fetchall():
                agreed = row["vote"] == consensus_outcome
                apply_validation_vote_outcome(row["device_id"], agreed)

    conn.close()

    return jsonify({
        "incident_id": incident_id,
        "vote_recorded": vote,
        "current_tally": tally,
        "consensus_reached": consensus_reached,
        "consensus_outcome": consensus_outcome,
    })


@validation_bp.route("/incidents/<int:incident_id>/photos", methods=["POST"])
def add_incident_photo(incident_id):
    """
    Accepts an additional photo for an existing incident.
    Expects multipart/form-data with a 'photo' file field.
    Runs the new photo through the existing Gemini image-validation
    pipeline before attaching it.
    """
    from ai.image_validation import validate_incident_image  # existing pipeline, unchanged

    if "photo" not in request.files:
        return jsonify({"error": "photo file is required"}), 400

    photo = request.files["photo"]
    saved_path = f"uploads/incidents/{incident_id}_{datetime.datetime.utcnow().timestamp()}.jpg"
    photo.save(saved_path)

    result = validate_incident_image(saved_path)
    if not result.get("valid"):
        return jsonify({"error": f"Photo rejected: {result.get('reason')}"}), 422

    conn = get_db()
    cur = conn.cursor()
    cur.execute(
        "INSERT INTO incident_photos (incident_id, file_path, uploaded_at) VALUES (?, ?, ?)",
        (incident_id, saved_path, datetime.datetime.utcnow().isoformat()),
    )
    conn.commit()
    conn.close()

    return jsonify({"incident_id": incident_id, "photo_path": saved_path, "validation": result})
