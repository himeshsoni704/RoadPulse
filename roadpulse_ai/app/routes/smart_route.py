"""
app/routes/smart_route.py

Smart Route Recommendation.
User types a location (free text); Gemini resolves it to lat/lon coordinates,
then the TomTom routing API handles actual polyline/travel-time computation.
Optionally biases suggestions by warning about high-confidence incidents near
the destination (no full graph re-weighting -- that is explicitly out of scope).

Register with:
    from app.routes.smart_route import smart_route_bp
    app.register_blueprint(smart_route_bp)
"""

import os
import json
import requests
from flask import Blueprint, request, jsonify
from google import genai

from app.db import query_db

GEMINI_MODEL = "gemini-2.0-flash"

smart_route_bp = Blueprint("smart_route", __name__)
_gemini_client = None


def _client():
    global _gemini_client
    if _gemini_client is None:
        _gemini_client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    return _gemini_client


def geocode_with_gemini(location_text: str, city_hint: str = "Abu Dhabi") -> dict:
    """
    Asks Gemini to resolve a free-text location into approximate coordinates.
    Returns {"lat": float, "lon": float, "resolved_name": str} or raises ValueError.
    """
    prompt = (
        f"Resolve this location to approximate latitude/longitude coordinates: "
        f'"{location_text}". Assume it is in or near {city_hint} unless the text '
        f"clearly states another city. Respond ONLY with JSON: "
        f'{{"lat": <float>, "lon": <float>, "resolved_name": "<best-guess place name>"}}. '
        f"No other text."
    )
    response = _client().models.generate_content(model=GEMINI_MODEL, contents=prompt)
    raw = response.text.strip()
    if raw.startswith("```"):
        raw = raw.split("```")[1]
        if raw.startswith("json"):
            raw = raw[4:]
    raw = raw.strip()

    data = json.loads(raw)
    if "lat" not in data or "lon" not in data:
        raise ValueError("Gemini geocode response missing lat/lon")
    return data


def _nearby_incident_penalty(lat: float, lon: float, radius_km: float = 0.5) -> float:
    """
    Returns a 0-1 penalty factor based on nearby high-confidence active incidents
    near the destination. Uses the same rough Haversine approximation as duplicate.py.
    """
    rows = query_db(
        "SELECT latitude, longitude, confidence_score FROM incidents "
        "WHERE is_duplicate = 0 AND created_at > datetime('now', '-6 hours')"
    )
    penalty = 0.0
    for row in rows:
        inc_lat = row["latitude"]
        inc_lon = row["longitude"]
        confidence = row["confidence_score"]
        # Cheap flat-earth approximation; fine at sub-km radius
        dist_km = ((inc_lat - lat) ** 2 + (inc_lon - lon) ** 2) ** 0.5 * 111
        if dist_km <= radius_km:
            penalty = max(penalty, confidence)
    return penalty


@smart_route_bp.route("/smart-route", methods=["POST"])
def smart_route():
    """
    Body: {"start_text": "...", "end_text": "...", "city_hint": "Abu Dhabi" (optional)}
    Resolves both locations via Gemini, then calls TomTom to get the route polyline.
    """
    data = request.json or {}
    start_text = data.get("start_text")
    end_text = data.get("end_text")
    city_hint = data.get("city_hint", "Abu Dhabi")

    if not start_text or not end_text:
        return jsonify({"error": "start_text and end_text are required"}), 400

    try:
        start = geocode_with_gemini(start_text, city_hint)
        end = geocode_with_gemini(end_text, city_hint)
    except (ValueError, json.JSONDecodeError) as e:
        return jsonify({"error": f"Could not resolve location: {e}"}), 422

    api_key = os.getenv("TOMTOM_API_KEY")
    if not api_key:
        return jsonify({"error": "TOMTOM_API_KEY not configured"}), 500

    url = (
        f"https://api.tomtom.com/routing/1/calculateRoute/"
        f"{start['lat']},{start['lon']}:{end['lat']},{end['lon']}/json?key={api_key}"
    )

    try:
        res = requests.get(url, timeout=10).json()
        points = res["routes"][0]["legs"][0]["points"]
        polyline = [[p["latitude"], p["longitude"]] for p in points]
        incident_risk = _nearby_incident_penalty(end["lat"], end["lon"])

        return jsonify({
            "resolved_start": start,
            "resolved_end": end,
            "polyline": polyline,
            "travel_time_minutes": res["routes"][0]["summary"]["travelTimeInSeconds"] // 60,
            "distance_km": round(res["routes"][0]["summary"]["lengthInMeters"] / 1000, 2),
            "destination_incident_risk": round(incident_risk, 2),
            "risk_warning": incident_risk > 0.6,
        })
    except Exception as e:
        return jsonify({"error": str(e)}), 500
