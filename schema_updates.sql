-- Additive schema changes only. Nothing here modifies or drops existing
-- columns/tables -- safe to run against your current migrations/schema.sql.

-- 1. Citizen trust score (extends existing `devices` table)
ALTER TABLE devices ADD COLUMN trust_score REAL DEFAULT 0.5;
ALTER TABLE devices ADD COLUMN verified_reports INTEGER DEFAULT 0;
ALTER TABLE devices ADD COLUMN false_reports INTEGER DEFAULT 0;
ALTER TABLE devices ADD COLUMN last_updated TEXT;

-- 2. AI Knowledge Database / executive summaries
CREATE TABLE IF NOT EXISTS summaries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    period_type TEXT NOT NULL,      -- 'daily' | 'weekly' | 'monthly'
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    summary_text TEXT NOT NULL,
    generated_at TEXT NOT NULL
);

-- 3. Emergency call log
CREATE TABLE IF NOT EXISTS emergency_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL,
    call_sid TEXT NOT NULL,
    status TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id)
);

-- 4. Instagram-linked device identities (mirrors your original user_socials pattern)
CREATE TABLE IF NOT EXISTS device_socials (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_id TEXT NOT NULL,
    user_id TEXT,
    handle TEXT NOT NULL,
    platform TEXT NOT NULL,        -- 'instagram', etc.
    UNIQUE(handle, platform)
);

-- 5. Community validation
CREATE TABLE IF NOT EXISTS incident_validations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL,
    device_id TEXT NOT NULL,
    vote TEXT NOT NULL,            -- 'confirm' | 'reject'
    note TEXT,
    created_at TEXT NOT NULL,
    UNIQUE(incident_id, device_id),
    FOREIGN KEY (incident_id) REFERENCES incidents(id)
);

CREATE TABLE IF NOT EXISTS incident_photos (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incident_id INTEGER NOT NULL,
    file_path TEXT NOT NULL,
    uploaded_at TEXT NOT NULL,
    FOREIGN KEY (incident_id) REFERENCES incidents(id)
);

-- 6. Dashboard routing audit log (admin vs user, incl. AI tie-break reasoning)
CREATE TABLE IF NOT EXISTS dashboard_routing_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL,
    destination TEXT NOT NULL,     -- 'admin' | 'user'
    reasoning TEXT,
    source TEXT NOT NULL,          -- 'flag' | 'ai_tiebreak'
    created_at TEXT NOT NULL
);

-- 7. Users table additions needed for login routing (add table if it doesn't exist yet)
-- If `users` already exists, just add the missing columns below instead.
CREATE TABLE IF NOT EXISTS users (
    user_id TEXT PRIMARY KEY,
    is_admin INTEGER,              -- NULL = ambiguous/unset -> triggers AI tie-break
    total_reports INTEGER DEFAULT 0,
    trust_score REAL DEFAULT 0.5,
    admin_actions_count INTEGER DEFAULT 0
);

-- 8. View used by ml/train_confidence_model.py -- adjust joins to match
-- your actual `incidents` outcome/labeling columns once you have them.
CREATE VIEW IF NOT EXISTS incident_training_view AS
SELECT
    1.0 AS base_score,
    1.0 AS gps_accuracy_factor,
    1.0 AS duplicate_factor,
    d.trust_score AS device_trust_score,
    CAST(strftime('%H', i.created_at) AS INTEGER) AS hour_of_day,
    CASE WHEN i.status = 'CONFIRMED' THEN 1.0 ELSE 0.0 END AS image_validation_passed,
    0 AS incident_type_code,
    CASE WHEN i.status = 'CONFIRMED' THEN 1.0
         WHEN i.status = 'REJECTED' THEN 0.0
         ELSE NULL END AS confirmed_valid
FROM incidents i
LEFT JOIN devices d ON d.device_id = i.device_id
WHERE i.status IN ('CONFIRMED', 'REJECTED');
