"""
app/routes/smart_route.py

Smart Route Recommendation.
- Gemini geocodes free-text locations in New Delhi context.
- TomTom provides the actual road polyline & travel time.
- Incidents from the last 30 days are checked for route clashes.
- A second 'safe' route is fetched when hazards are detected, with
  hazard bounding-box avoidance passed to TomTom.
- Returns both routes + hazard locations to the frontend.
"""

import os
import json
import re
import requests
from flask import Blueprint, request, jsonify

from app.db import query_db

smart_route_bp = Blueprint("smart_route", __name__)

GEMINI_API_URL = 'https://generativelanguage.googleapis.com/v1beta/models'


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _gemini_geocode(location_text: str, city_hint: str = "New Delhi, India") -> dict:
    """
    Ask Gemini to resolve free-text to lat/lon.
    Returns {"lat": float, "lon": float, "resolved_name": str}.
    """
    model_name = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    if model_name == "gemini-1.5-flash":
        model_name = "gemini-2.5-flash"
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise ValueError("GEMINI_API_KEY not configured")

    url = f"{GEMINI_API_URL}/{model_name}:generateContent"
    prompt = (
        f'Resolve this location to approximate latitude/longitude: "{location_text}". '
        f"Assume it is in or near {city_hint} unless clearly stated otherwise. "
        f'Reply ONLY with valid JSON: {{"lat": 28.6139, "lon": 77.2090, "resolved_name": "Connaught Place"}}. '
        f"No markdown, no extra text."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json"}
    }
    resp = requests.post(
        url,
        headers={"Content-Type": "application/json"},
        json=payload,
        params={"key": api_key},
        timeout=15
    )
    resp.raise_for_status()
    rj = resp.json()
    if "candidates" not in rj or not rj["candidates"]:
        raise ValueError("No candidates in Gemini geocode response")

    raw = rj["candidates"][0]["content"]["parts"][0]["text"].strip()
    m = re.search(r"\{.*?\}", raw, re.DOTALL)
    if m:
        raw = m.group(0)
    data = json.loads(raw)

    if "lat" not in data or "lon" not in data:
        raise ValueError("Gemini geocode response missing lat/lon")
    return data


def _get_active_hazards():
    """
    Pull all non-duplicate incidents from the last 30 days.
    Returns list of dicts with lat, lon, type, severity, confidence.
    """
    rows = query_db(
        "SELECT latitude, longitude, incident_type, severity_level, confidence_score "
        "FROM incidents "
        "WHERE is_duplicate = 0 "
        "AND created_at > datetime('now', '-30 days')"
    )
    return [
        {
            "lat": r["latitude"],
            "lon": r["longitude"],
            "type": r["incident_type"],
            "severity": r["severity_level"],
            "confidence": r["confidence_score"],
        }
        for r in rows
    ]


def _clashing_hazards(polyline: list, hazards: list, radius_km: float = 0.35) -> list:
    """Return hazards that sit within radius_km of any polyline point."""
    clashing = []
    for h in hazards:
        for pt in polyline:
            dist = ((h["lat"] - pt[0]) ** 2 + (h["lon"] - pt[1]) ** 2) ** 0.5 * 111
            if dist < radius_km:
                clashing.append(h)
                break
    return clashing


def _tomtom_route(start: dict, end: dict, hazards_to_avoid: list = None) -> dict:
    """
    Call TomTom calculate-route.  When hazards_to_avoid is set, uses the POST
    /calculateRoute endpoint with avoidAreas rectangles (±0.004° ≈ 440m per side).
    Falls back to GET if POST is unavailable.
    """
    key = os.getenv("TOMTOM_API_KEY")
    if not key:
        raise ValueError("TOMTOM_API_KEY not configured")

    base = (
        f"https://api.tomtom.com/routing/1/calculateRoute/"
        f"{start['lat']},{start['lon']}:{end['lat']},{end['lon']}/json"
        f"?key={key}&traffic=true&travelMode=car"
    )

    if hazards_to_avoid:
        # Build avoidAreas body for POST request
        avoid_areas = []
        for h in hazards_to_avoid[:8]:
            avoid_areas.append({
                "southWestCorner": {
                    "latitude": round(h["lat"] - 0.004, 6),
                    "longitude": round(h["lon"] - 0.004, 6)
                },
                "northEastCorner": {
                    "latitude": round(h["lat"] + 0.004, 6),
                    "longitude": round(h["lon"] + 0.004, 6)
                }
            })
        try:
            post_url = base  # same URL, POST with body
            body = {"avoidAreas": {"rectangles": avoid_areas}}
            res = requests.post(post_url, json=body, timeout=15).json()
            if "routes" not in res or not res["routes"]:
                raise ValueError("TomTom POST avoidAreas failed")
        except Exception:
            # fallback to plain GET with no avoidance
            res = requests.get(base, timeout=10).json()
    else:
        res = requests.get(base, timeout=10).json()

    if "routes" not in res or not res["routes"]:
        raise ValueError("TomTom routing failed: " + str(res.get("detailedError", res)))

    route = res["routes"][0]
    polyline = [[p["latitude"], p["longitude"]] for leg in route["legs"] for p in leg["points"]]
    duration = route["summary"]["travelTimeInSeconds"]
    distance = route["summary"]["lengthInMeters"]

    return {
        "polyline": polyline,
        "travel_time_minutes": duration // 60,
        "distance_km": round(distance / 1000, 2),
    }


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

@smart_route_bp.route("/smart-route", methods=["POST"])
def smart_route():
    """
    Body JSON: {"start_text": "...", "end_text": "...", "city_hint": "New Delhi" (optional)}

    Response includes:
      - resolved_start / resolved_end  – geocoded locations
      - polyline                        – direct route (red if risky)
      - safe_route.polyline             – alternate hazard-avoiding route (green), if needed
      - hazard_locations                – list of incident coords on the direct path
      - risk_warning, route_clash_hazards, destination_incident_risk
    """
    data = request.json or {}
    start_text = data.get("start_text", "").strip()
    end_text   = data.get("end_text", "").strip()
    city_hint  = data.get("city_hint", "New Delhi, India")

    if not start_text or not end_text:
        return jsonify({"error": "start_text and end_text are required"}), 400

    # 1. Geocode
    try:
        start = _gemini_geocode(start_text, city_hint)
        end   = _gemini_geocode(end_text,   city_hint)
    except Exception as e:
        return jsonify({"error": f"Could not resolve location: {e}"}), 422

    try:
        # 2. Direct route
        direct = _tomtom_route(start, end)

        # 3. Get hazards from DB (last 30 days)
        all_hazards = _get_active_hazards()

        # 4. Which hazards clash with the direct path?
        on_route = _clashing_hazards(direct["polyline"], all_hazards)
        has_hazards = len(on_route) > 0

        # 5. Destination risk
        dest_risk = 0.0
        for h in all_hazards:
            d = ((h["lat"] - end["lat"]) ** 2 + (h["lon"] - end["lon"]) ** 2) ** 0.5 * 111
            if d <= 0.5:
                dest_risk = max(dest_risk, h["confidence"])

        # 6. Safe alternate route (avoid clashing hazard bounding boxes)
        safe_route = None
        if has_hazards:
            try:
                safe = _tomtom_route(start, end, hazards_to_avoid=on_route)
                safe_on_route = _clashing_hazards(safe["polyline"], all_hazards)
                safe_route = {
                    **safe,
                    "clash_count": len(safe_on_route),
                    "is_clear": len(safe_on_route) == 0,
                }
            except Exception:
                safe_route = None  # graceful fallback

        return jsonify({
            "resolved_start": start,
            "resolved_end":   end,
            # Direct (possibly risky) route
            "polyline":               direct["polyline"],
            "travel_time_minutes":    direct["travel_time_minutes"],
            "distance_km":            direct["distance_km"],
            # Hazard intelligence
            "destination_incident_risk": round(dest_risk, 2),
            "risk_warning":              has_hazards or dest_risk > 0.5,
            "route_clash_hazards":       len(on_route),
            "hazard_locations":          on_route,
            # Alternate safe route
            "safe_route": safe_route,
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500
