"""
app/utils/trust_score.py

Citizen trust score logic. Extends the existing `devices` table
(which currently only tracks total_reports) with a real trust score
that factors into confidence scoring (see scoring.py) and community
validation weighting.

Schema addition needed (see migrations/schema_updates.sql):
    ALTER TABLE devices ADD COLUMN trust_score REAL DEFAULT 0.5;
    ALTER TABLE devices ADD COLUMN verified_reports INTEGER DEFAULT 0;
    ALTER TABLE devices ADD COLUMN false_reports INTEGER DEFAULT 0;
    ALTER TABLE devices ADD COLUMN last_updated TEXT;
"""

import sqlite3
import datetime

DB_PATH = "roadpulse.db"


def get_connection():
    return sqlite3.connect(DB_PATH)


def get_trust_score(device_id: str) -> float:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT trust_score FROM devices WHERE device_id = ?", (device_id,))
    row = cur.fetchone()
    conn.close()
    if row is None:
        return 0.5  # neutral default for a brand-new device
    return float(row[0])


def _compute_score(verified_reports: int, false_reports: int, total_reports: int) -> float:
    """
    Simple, explainable blend:
      - accuracy component: verified / (verified + false), defaults to 0.5 with no history
      - volume dampener: new devices shouldn't jump straight to 1.0 off one good report
    """
    graded = verified_reports + false_reports
    if graded == 0:
        return 0.5

    accuracy = verified_reports / graded
    volume_confidence = min(graded / 10.0, 1.0)  # ramps up to full weight after 10 graded reports

    # Blend toward neutral (0.5) when we don't have much history yet
    score = 0.5 + (accuracy - 0.5) * volume_confidence
    return round(max(0.0, min(1.0, score)), 4)


def update_trust_score(device_id: str, was_report_confirmed: bool) -> float:
    """
    Call this whenever an incident report from this device is finally
    resolved (confirmed valid or rejected as false), including outcomes
    driven by community validation consensus.
    """
    conn = get_connection()
    cur = conn.cursor()

    cur.execute(
        "SELECT verified_reports, false_reports, total_reports FROM devices WHERE device_id = ?",
        (device_id,),
    )
    row = cur.fetchone()
    if row is None:
        # Device not yet in table -- create it with a neutral baseline.
        cur.execute(
            "INSERT INTO devices (device_id, total_reports, verified_reports, false_reports, trust_score, last_updated) "
            "VALUES (?, 0, 0, 0, 0.5, ?)",
            (device_id, datetime.datetime.utcnow().isoformat()),
        )
        verified_reports, false_reports, total_reports = 0, 0, 0
    else:
        verified_reports, false_reports, total_reports = row

    if was_report_confirmed:
        verified_reports += 1
    else:
        false_reports += 1

    new_score = _compute_score(verified_reports, false_reports, total_reports)

    cur.execute(
        "UPDATE devices SET verified_reports = ?, false_reports = ?, trust_score = ?, last_updated = ? "
        "WHERE device_id = ?",
        (verified_reports, false_reports, new_score, datetime.datetime.utcnow().isoformat(), device_id),
    )
    conn.commit()
    conn.close()
    return new_score


def apply_validation_vote_outcome(device_id: str, voted_with_consensus: bool) -> float:
    """
    Adjusts trust score for a device that *validated* (not authored) a report,
    based on whether their vote matched the eventual consensus outcome.
    Uses the same accuracy-based scoring as report authorship.
    """
    return update_trust_score(device_id, was_report_confirmed=voted_with_consensus)
