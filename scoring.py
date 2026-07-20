"""
app/utils/scoring.py

Confidence scoring for incident reports.
Replaces the old hard-coded formula:
    base_score * gps_accuracy_factor * duplicate_factor
with a trained RandomForest model, while keeping the same public
function signature so callers elsewhere in the codebase don't break.

If no trained model is found on disk, this falls back to the original
formula automatically -- so nothing breaks before you've trained a model.
"""

import os
import joblib
import numpy as np

MODEL_PATH = os.path.join(os.path.dirname(__file__), "..", "..", "ml", "confidence_model.joblib")

_model = None
_feature_order = [
    "base_score",
    "gps_accuracy_factor",
    "duplicate_factor",
    "device_trust_score",
    "hour_of_day",
    "image_validation_passed",   # 1.0 / 0.0
    "incident_type_code",        # pre-encoded integer, see encode_incident_type()
]

INCIDENT_TYPE_CODES = {
    "pothole": 0,
    "accident": 1,
    "flooding": 2,
    "debris": 3,
    "signal_outage": 4,
    "other": 5,
}


def encode_incident_type(incident_type: str) -> int:
    return INCIDENT_TYPE_CODES.get((incident_type or "other").lower(), INCIDENT_TYPE_CODES["other"])


def _load_model():
    global _model
    if _model is None and os.path.exists(MODEL_PATH):
        _model = joblib.load(MODEL_PATH)
    return _model


def _legacy_formula(base_score, gps_accuracy_factor, duplicate_factor):
    """Original formula, kept as a safe fallback."""
    return base_score * gps_accuracy_factor * duplicate_factor


def _features_to_vector(features: dict) -> np.ndarray:
    row = [features.get(name, 0.0) for name in _feature_order]
    return np.array(row, dtype=float).reshape(1, -1)


def predict_confidence(features: dict) -> float:
    """
    Predict a confidence score in [0, 1] for an incident report.

    features dict expected keys (missing keys default to 0.0):
        base_score, gps_accuracy_factor, duplicate_factor,
        device_trust_score, hour_of_day, image_validation_passed,
        incident_type_code (use encode_incident_type() to build this)

    Returns a float confidence score. Falls back to the legacy formula
    if no trained model is available yet.
    """
    model = _load_model()

    if model is None:
        return float(np.clip(
            _legacy_formula(
                features.get("base_score", 1.0),
                features.get("gps_accuracy_factor", 1.0),
                features.get("duplicate_factor", 1.0),
            ),
            0.0, 1.0
        ))

    x = _features_to_vector(features)
    # RandomForestRegressor -> predict() gives continuous score directly.
    # If you trained a RandomForestClassifier instead, swap to predict_proba()[:, 1].
    score = model.predict(x)[0]
    return float(np.clip(score, 0.0, 1.0))


def reload_model():
    """Call after retraining so the running Flask process picks up the new model."""
    global _model
    _model = None
    return _load_model()
