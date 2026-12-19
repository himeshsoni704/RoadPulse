# RoadPulse

A one-day hackathon build of a smart-city road incident reporting system:
a citizen photographs a pothole, flood, or debris with GPS attached, and the
system classifies it, checks whether five other people already reported the
same hole, scores how much to trust the report, and routes it to the
department that should fix it.

The interesting problem is not the photo upload. It is duplicate detection
and trust: a city dashboard full of repeated, low-quality, or false reports
is worse than no dashboard.

## Pipeline

```mermaid
flowchart LR
    A[Photo + GPS + note] --> B[Gemini classification<br/>type, severity, reason]
    B --> C[Duplicate check<br/>distance + type + time window]
    C --> D[Confidence score<br/>image, GPS, device trust]
    D --> E[Routing rules<br/>department + priority]
    E --> F[(SQLite)]
    F --> G[Admin dashboard<br/>Leaflet map, analytics]
    F --> H[Dispatch<br/>officers, queue, audit trail]
```

## What is implemented

- **Reporting API** (Flask + SQLite): `POST /api/report` accepts an image,
  coordinates, GPS accuracy, note, and device id; returns classification,
  confidence, and duplicate status. Incident listing/filtering, stats,
  analytics, area prediction, and emergency routing endpoints alongside.
- **AI classification** via the Gemini API (image + note to incident type,
  severity, and a stated reason), with a Gemini service module and
  optional Groq/Instagram-bot integrations behind environment variables.
- **Duplicate detection** using haversine distance, same incident type, and
  a time window; **confidence scoring** combining classification confidence,
  GPS accuracy, duplicate signals, and per-device trust, with an
  explainability module (`app/utils/xai.py`).
- **Confidence model training script** (`ml/train_confidence_model.py`): a
  RandomForest regressor over confirmed/rejected incident history, with a
  formula fallback until at least 50 labelled rows exist. No trained model
  or validation metric is committed, so no accuracy is claimed here.
- **Operations side**: department routing rules, dispatch assignment to
  officers/departments with queue, priority, audit trail and performance
  reports, officer location service, community validation of reports,
  notifications, and admin/console web UIs (plain HTML/CSS/JS, Leaflet +
  OpenStreetMap).

## Results and limitations

Hackathon scope, honestly: the system runs end to end locally, but there is
no recorded evaluation in the repo — no classification accuracy, no
duplicate-detection precision/recall, no trained confidence model. The
"~95% of duplicates" figure in an internal summary is an expectation, not a
measurement, and is not claimed here.

- External services are required for the full path: Gemini for
  classification, TomTom for routing; Twilio/Instagram/Groq are optional.
  Without keys, expect degraded behaviour rather than a clean offline mode.
- SQLite and a development Flask setup; not hardened or load-tested for a
  real municipal deployment. Authentication/authorisation for admin and
  dispatch routes needs review before any public deployment.
- Several design/report documents in the repo (`PROJECT_SUMMARY.md`,
  `RoadPulse_Implementation_Report.md`, checklists) describe intent at
  hackathon time; the code is the source of truth where they disagree.

## Run it

```bash
git clone https://github.com/himeshsoni704/RoadPulse.git
cd RoadPulse
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # add GEMINI_API_KEY and TOMTOM_API_KEY; set a real SECRET_KEY
python app.py          # creates instance/roadpulse.db, serves on http://localhost:5000
```

Report an incident:

```bash
curl -X POST http://localhost:5000/api/report \
  -F "image=@photo.jpg" -F "lat=25.2048" -F "lon=55.2708" \
  -F "gps_accuracy=15.0" -F "note=Large pothole" -F "device_id=my-device-001"
```

Once 50+ incidents are confirmed/rejected:
`python ml/train_confidence_model.py` trains the confidence model and
reports held-out MAE.

## Repository structure

```text
app.py                  Flask app: report/incidents/stats/analytics routes
app/routes/             dashboard, dispatch, officers, community validation, smart route
app/utils/              scoring, trust, duplicates, routing rules, XAI, knowledge DB
app/services/           Gemini integration
app/integrations/       optional Instagram bot, emergency calls
ml/                     confidence-model training script
migrations/             SQL schema for incidents, dispatch, training view
templates/ static/      citizen, admin, and console web UIs
QUICK_START.md · LOCAL_SETUP_GUIDE.md · PROJECT_SUMMARY.md
```
