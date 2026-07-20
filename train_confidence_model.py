"""
ml/train_confidence_model.py

Trains the RandomForest confidence model from labeled incident history
and saves it to ml/confidence_model.joblib.

Expects a table/query that gives you past incidents with a known
ground-truth outcome (confirmed_valid: 1/0), e.g. incidents that were
later confirmed by an admin or by community validation consensus.

Run manually or on a schedule as more labeled data accumulates:
    python ml/train_confidence_model.py
"""

import os
import sqlite3
import joblib
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "roadpulse.db")
MODEL_OUT = os.path.join(os.path.dirname(__file__), "confidence_model.joblib")

FEATURE_COLUMNS = [
    "base_score",
    "gps_accuracy_factor",
    "duplicate_factor",
    "device_trust_score",
    "hour_of_day",
    "image_validation_passed",
    "incident_type_code",
]
TARGET_COLUMN = "confirmed_valid"  # 1.0 if the report was later confirmed, else 0.0


def load_training_data() -> pd.DataFrame:
    conn = sqlite3.connect(DB_PATH)
    query = f"""
        SELECT {", ".join(FEATURE_COLUMNS)}, {TARGET_COLUMN}
        FROM incident_training_view
        WHERE {TARGET_COLUMN} IS NOT NULL
    """
    df = pd.read_sql_query(query, conn)
    conn.close()
    return df


def train():
    df = load_training_data()
    if len(df) < 50:
        raise RuntimeError(
            f"Only {len(df)} labeled rows found -- need more history before training "
            "a meaningful model. Keep using the legacy formula fallback until then."
        )

    X = df[FEATURE_COLUMNS]
    y = df[TARGET_COLUMN]

    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    model = RandomForestRegressor(
        n_estimators=300,
        max_depth=8,
        min_samples_leaf=5,
        random_state=42,
        n_jobs=-1,
    )
    model.fit(X_train, y_train)

    preds = model.predict(X_test)
    mae = mean_absolute_error(y_test, preds)
    print(f"Validation MAE: {mae:.4f} on {len(X_test)} held-out rows")

    joblib.dump(model, MODEL_OUT)
    print(f"Saved model to {MODEL_OUT}")


if __name__ == "__main__":
    train()
