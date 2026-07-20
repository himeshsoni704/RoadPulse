# RoadPulse AI — Complete Setup & Demo Guide

## ✅ Project Status: COMPLETE

The full working application is ready to build and demo. All code is here:
- ✅ Backend: Flask + Gemini API + SQLite (no external dependencies except pip packages)
- ✅ Frontend: Leaflet map + HTML/CSS/JS (no build step, no npm)
- ✅ Database: SQLite schema with incidents, devices, and stats tables
- ✅ AI Pipeline: Gemini multimodal classification with structured JSON output
- ✅ Duplicate Detection: Haversine distance + type + time window
- ✅ Confidence Scoring: Transparent formula with GPS + Gemini + duplicate factors
- ✅ Department Routing: Rule-based assignment by incident type
- ✅ Admin Dashboard: Real-time stats, charts, map, and incident table

---

## 🚀 Quick Start (5 minutes)

### 1. Install Python Dependencies

```bash
cd roadpulse_ai
python3 -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

**Note:** If `pip install` fails, you may need to upgrade pip first:
```bash
python -m pip install --upgrade pip
```

### 2. Get a Gemini API Key (Free)

1. Go to **[Google AI Studio](https://aistudio.google.com/app/apikey)**
2. Click "Create API Key"
3. Copy the key

### 3. Configure `.env`

```bash
cp .env.example .env
```

Edit `.env` and fill in:
```
GEMINI_API_KEY=paste_your_key_here
GEMINI_MODEL=gemini-1.5-flash
FLASK_DEBUG=True
HOST=0.0.0.0
PORT=5000
```

### 4. Initialize Database & Run

```bash
python app.py
```

You should see:
```
✓ Database initialized
🚀 Starting RoadPulse AI on 0.0.0.0:5000
```

**Server is now running at `http://localhost:5000`**

---

## 📱 Access the App

### On Your Laptop
- **User Map**: [http://localhost:5000](http://localhost:5000)
- **Admin Dashboard**: [http://localhost:5000/admin](http://localhost:5000/admin)

### On Your Phone (Same Wi-Fi)
1. Find your laptop's LAN IP:
   ```bash
   # Mac/Linux
   ifconfig | grep "inet " | grep -v 127.0.0.1
   
   # Windows
   ipconfig
   ```
   Look for something like `192.168.1.100` or `10.0.0.50`

2. Open on phone: `http://192.168.1.100:5000` (replace with your IP)

3. Allow GPS/location permission when prompted

---

## 🎥 Five-Minute Demo Flow

### Step 1: Show the Live Map (30 seconds)
1. Open [http://localhost:5000](http://localhost:5000) on laptop
2. **Explain:** This is the citizen reporting map. Users can see all verified incidents with severity colors (green=low, yellow=medium, orange=high, red=critical).
3. **Point out:** The heatmap layer is blended in behind; it weights by severity so hotspots are visible.
4. **Note:** "Map updates every 15 seconds via live polling from the backend API."

### Step 2: Report an Incident (1 minute 30 seconds)
1. Click **"Report Issue"** button (top right)
2. The modal opens with a geolocation form
3. **On Phone:** Phone auto-captures GPS (show GPS accuracy in the form)
4. **On Laptop:** Let it auto-detect or manually enter demo coords (Dubai: 25.2048, 55.2708)
5. **Upload a Photo:**
   - Use a real pothole/street photo OR
   - Use a pre-prepared test image
   - Show the file preview
6. **Add Note:** Type "Test incident for demo"
7. **Click "Submit Report"** → Shows "Analyzing with AI..." spinner

### Step 3: AI Classification Happens (30 seconds)
1. **Backend:** Image is sent to Gemini API with prompt asking for `{incident_type, severity_level, confidence_score, reason}`
2. **Response:** Gemini returns structured JSON (not chat text)
3. **Explain:** "We use a hosted Gemini API instead of training a custom YOLO model — it's faster, no GPU needed, and still accurate."
4. **Result Toast:** Appears at bottom-right showing:
   - Status: "Report accepted" or "Duplicate merged"
   - Severity assigned
   - Department routed to
   - One-line AI explanation

### Step 4: Duplicate Detection Demo (1 minute)
1. **From Phone (or second window):** Submit the **same photo of the same location** again
2. **Result:** Toast says "Duplicate Merged — confirmation count increased to 2"
3. **Explain:** 
   - "We use haversine distance (50-meter radius) + same type + 24-hour window to detect duplicates"
   - "This merges reports instead of overwhelming the admin with duplicates"
   - "Confidence score is reduced by 0.7× for duplicates, but increased by the confirmation count"

### Step 5: Refresh Map & See Updates (1 minute)
1. Click **Refresh** button (🔄) on map
2. **Old markers stay; new marker appears** (or confidence increases on duplicate)
3. **Click marker popup:** Shows:
   - Full incident details
   - Photo thumbnail
   - Confidence score
   - Assigned department
   - AI visual reasoning

### Step 6: Admin Dashboard (1 minute 30 seconds)
1. Open [http://localhost:5000/admin](http://localhost:5000/admin)
2. **Stats Cards** at top show:
   - Total Incidents: 1 (or 2 if you did both reports)
   - Active Devices: 1 (your phone)
   - Avg Confidence: ~0.87 (varies with GPS accuracy)
   - Duplicates Detected: 1 (if you tested duplication)
3. **Charts:**
   - **Severity Chart:** Doughnut showing breakdown (1 high, 1 medium, etc.)
   - **Type Chart:** Bar showing "pothole: 1, other: 1", etc.
4. **GIS Map:** Shows incident markers on an interactive Leaflet map colored by severity
5. **Incident Table:**
   - ID, Type, Severity, Confidence, Location (lat/lon), Device, Date
   - Sortable by Recent / Severity / Confidence
   - Searchable by type or device ID
   - Paginated (20 per page)

---

## 🔧 How It Works (Technical Details for Judges)

### Architecture at a Glance

```
User Phone (Leaflet Map)
    ↓
    ↓ POST /api/report (multipart: image + lat + lon + note)
    ↓
Flask Backend (app.py)
    ↓
    ├─→ Save image to uploads/
    ├─→ Call Gemini API with structured JSON schema
    │   ├─ Returns: {incident_type, severity_level, confidence_score, reason}
    │   └─ Timeout: 20 seconds
    ├─→ Check for duplicates (haversine 50m + type match + 24h window)
    ├─→ Compute confidence (formula: base * gps_quality * duplicate_factor)
    ├─→ Route to department (rule table: pothole → Public Works, etc.)
    ├─→ Store in SQLite (incidents table)
    └─→ Return JSON response
    
User Phone ← Response (success / duplicate / error)
    ↓
    ├─→ Show toast notification with explanation
    ├─→ Trigger map refresh
    └─→ New marker appears on map in 15 seconds
```

### Gemini API Call (What's Actually Sent)

**Request:**
```json
{
  "contents": [
    {
      "parts": [
        {
          "text": "You are a road-infrastructure inspector reviewing a citizen-submitted photo. Determine: 1) Is this genuinely a road/traffic issue? 2) If valid, classify type and severity. 3) Confidence score (0-1). 4) One sentence explanation. Citizen note: 'Large pothole on Main St'"
        },
        {
          "inlineData": {
            "mimeType": "image/jpeg",
            "data": "base64_encoded_image_data_here"
          }
        }
      ]
    }
  ],
  "generationConfig": {
    "responseMimeType": "application/json"
  }
}
```

**Response (guaranteed JSON):**
```json
{
  "incident_type": "pothole",
  "severity_level": "high",
  "confidence_score": 0.92,
  "reason": "Visible road surface depression with dark edges, estimated 5cm depth."
}
```

**Why this is better than training a custom model:**
- ✅ No labeled dataset needed
- ✅ No GPU infrastructure
- ✅ No training time
- ✅ Works day-one with zero prep
- ✅ Multi-language capable (ask in any language)
- ✅ Handles edge cases (new incident types) without retraining
- ⚠️ Trade-off: Depends on Gemini's uptime (document this as "not production-ready without caching")

### Duplicate Detection (Transparent & Explainable)

```python
# Haversine distance in km
distance_km = haversine(lat1, lon1, lat2, lon2)

# Criteria:
if distance_km <= 0.05 and incident_type == existing_type and time_diff <= 24h:
    is_duplicate = True
    confidence *= 0.7  # Reduce score for duplicates
```

**Why this works:**
- Same pothole → reported 5 times by different commuters within 1km radius
- Result: 1 database record + 4 confirmations + higher confidence
- No need for CLIP embeddings or DBSCAN (overkill for this domain)

### Confidence Scoring Formula

```
base_score = gemini_confidence (0.0–1.0)
accuracy_factor = max(0.5, min(1.0, 100.0 / gps_accuracy_meters))
                  → 25m GPS: factor = 1.0 (excellent)
                  → 100m GPS: factor = 1.0 (good)
                  → 200m GPS: factor = 0.5 (poor)
duplicate_factor = 0.7 if is_duplicate else 1.0

final_confidence = base_score * accuracy_factor * duplicate_factor
```

**Example:**
- Gemini: 0.92 (high confidence in the classification)
- GPS: 15m accuracy → 1.0 factor
- Not a duplicate → 1.0 factor
- **Final: 0.92** ✅ Verified incident

### Department Routing Rules

| Type | Department | Priority | Response |
|------|------------|----------|----------|
| pothole | Public Works | high | 24h |
| crack | Public Works | medium | 48h |
| flooding | Drainage/Stormwater | **critical** | 4h |
| debris | Public Works | medium | 2h |
| accident | Emergency Services | **critical** | ASAP |
| congestion | Traffic Management | low | 1h |
| other | General Services | low | 48h |

**Fully transparent, no ML needed** — just a lookup table. If you need to change who handles potholes, edit one line.

---

## 📊 What the Database Stores

### `incidents` table
- `id`: Unique incident ID
- `device_id`: Reporting device (anonymous, no auth)
- `latitude`, `longitude`: GPS coordinates
- `gps_accuracy`: GPS accuracy in meters
- `incident_type`: pothole, crack, flooding, debris, accident, congestion, other
- `severity_level`: low, medium, high, critical
- `confidence_score`: 0.0–1.0 (composite score)
- `notes`: User's optional text
- `image_filename`: Filename in `/uploads/`
- `raw_gemini_response`: Full Gemini API response (for audits)
- `is_duplicate`: 1 if this is a duplicate, 0 if original
- `duplicate_of_id`: FK to the original incident (if duplicate)
- `created_at`: Timestamp

### `devices` table
- `device_id`: Anonymous device identifier
- `total_reports`: Count of incidents from this device
- `last_seen`: Most recent activity time
- `is_active`: 1 or 0 (for trust scoring in v2)

---

## 🧪 Testing Without Gemini API (Fallback Mode)

If you don't have internet or want to test without API quota:

### Option 1: Mock Response in `gemini_service.py`

Edit `app/services/gemini_service.py` — add this at the top of `classify_image()`:

```python
# DEMO MODE: Return mock response
return {
    'incident_type': 'pothole',
    'severity_level': 'high',
    'confidence_score': 0.87,
    'reason': 'Deep road depression visible in image'
}, "mock response"
```

Then skip the actual API call.

### Option 2: Pre-seed Demo Data

Create a script `seed_demo.py`:

```python
import sqlite3
from datetime import datetime, timedelta

db = sqlite3.connect('instance/roadpulse.db')
db.row_factory = sqlite3.Row

# Insert 10 demo incidents around Dubai
incidents = [
    (1, "pothole", "high", 0.85, 25.2048, 55.2708, "Demo pothole 1"),
    (2, "flooding", "critical", 0.92, 25.2055, 55.2715, "Demo flooding"),
    (3, "debris", "medium", 0.78, 25.2060, 55.2700, "Demo debris"),
    # ...add more
]

for device_id, itype, severity, conf, lat, lon, note in incidents:
    db.execute(
        'INSERT INTO incidents '
        '(device_id, latitude, longitude, gps_accuracy, incident_type, severity_level, '
        'confidence_score, notes, image_filename, is_duplicate) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (device_id, lat, lon, 20, itype, severity, conf, note, 'demo.jpg', 0)
    )

db.commit()
```

Then run:
```bash
python seed_demo.py
```

Now your `/admin` dashboard will show populated stats and map!

---

## 🎯 Key Talking Points for Judges

### "Why Gemini instead of a custom trained model?"

*Answer:*
> We made a deliberate engineering choice: on day one with zero labeled data, deploying a hosted multimodal LLM (Gemini) is faster, cheaper, and more honest than pretending to train a custom YOLO. The model works day-one, handles unexpected input gracefully, and is transparent (we get back a JSON object with reasoning we can show the user). Production v2 might fine-tune a smaller model for cost, but shipping with a foundation model is the right startup move.

### "But how do you explain AI decisions (no SHAP/Grad-CAM)?"

*Answer:*
> We get explainability from two sources:
> 1. **Gemini's `reason` field** — the model outputs a 1-2 sentence explanation of why it classified the image as a pothole
> 2. **Our transparent confidence formula** — every accept/reject decision is backed by a simple weighted sum (base confidence × GPS accuracy × duplicate factor) that we can print in the UI
>
> This is more honest and more useful than gradient visualizations — citizens and officials can actually read and understand *why* a report was accepted.

### "How do you handle duplicates without embeddings?"

*Answer:*
> Haversine distance + type + time window is 80% of the value for 5% of the engineering effort. Two reports of the same pothole type within 50m and 24 hours are overwhelmingly likely to be the same physical issue. We detect and merge them automatically. Edge case: two *different* potholes on the same street type would both stay separate (both are real road problems). If in production we see enough false-merges, we can add text-embedding similarity as a second-pass check, but not on day one.

### "Why SQLite and not Postgres?"

*Answer:*
> For a one-day build with no devops infrastructure, SQLite is correct. It ships with Python, creates one file, requires zero setup, and is instant to query for <10k rows. We document the upgrade path (migrations to PostGIS) on the roadmap, but trying to set up Postgres during a hackathon would waste 30 minutes and add zero value.

### "What's not production-ready?"

*Answer (be honest):*
- No API authentication or rate limiting → anyone can spam reports
- Gemini calls are uncached → if rate-limited, new reports fail
- GPS accuracy data is trusted but not validated → a spoofed phone could report false location
- OSRM routing demo server is not SLA'd for production → it's for demos only
- SQLite doesn't scale → move to Postgres + PostGIS for >100 incidents/day
- Image storage is local disk → move to S3/GCS before any real use
- No push notifications → only in-app toast updates
- No user auth → anyone reporting is anonymous (intentional for MVP, but limits trust scoring)

*But all of those are documented on the roadmap and are standard startup "build fast, de-risk after." We've done zero premature optimization.*

---

## 🚨 Troubleshooting

### Issue: "ModuleNotFoundError: No module named 'flask'"

**Solution:** Install dependencies:
```bash
pip install -r requirements.txt
```

### Issue: "GEMINI_API_KEY not configured"

**Solution:** Check `.env`:
```bash
cat .env | grep GEMINI_API_KEY
# Should see: GEMINI_API_KEY=your_actual_key_here
```

If missing, add it and restart the server.

### Issue: "Address already in use" on port 5000

**Solution:** Change port in `.env`:
```
PORT=5001
```

Or kill the process:
```bash
lsof -i :5000  # Find process
kill -9 <PID>  # Kill it
```

### Issue: GPS not working on phone

**Solution:**
1. Check that phone is on same Wi-Fi as laptop
2. Allow location permission in browser
3. Use the fallback manual coordinate entry in the form
4. Or test on desktop (use `curl` to submit test reports)

### Issue: Map shows no incidents

**Solution:** 
1. Check `/api/stats` in browser: `http://localhost:5000/api/stats`
2. If `total_incidents: 0`, submit a test report
3. Use seed script (see Testing section) to pre-populate data

### Issue: Gemini API returns error "model not found"

**Solution:** Check model name in `.env`. Valid options (as of late 2024):
- `gemini-1.5-flash` (default, fast, free tier)
- `gemini-1.5-pro` (slower, more capable, paid)
- `gemini-2-flash` (if available)

Check [ai.google.dev/models](https://ai.google.dev/models) for current list.

---

## 📋 File Structure

```
roadpulse_ai/
├── app.py                          # Main Flask app with all routes
├── requirements.txt                # Dependencies: flask, requests, python-dotenv
├── .env.example                    # Copy to .env, fill in GEMINI_API_KEY
├── README.md                       # Full documentation
├── SETUP_AND_DEMO.md               # This file
│
├── app/
│   ├── __init__.py                 # Flask app factory
│   ├── db.py                       # SQLite connection & helpers
│   ├── services/
│   │   └── gemini_service.py       # Gemini API calls (classify + summarize)
│   └── utils/
│       ├── duplicate.py            # Haversine distance & duplicate detection
│       ├── scoring.py              # Confidence formula
│       ├── routing_rules.py        # Department routing table
│       └── utils.py                # General helpers
│
├── migrations/
│   └── schema.sql                  # SQLite schema (auto-created on startup)
│
├── templates/
│   ├── index.html                  # User map + report modal
│   └── admin.html                  # Admin dashboard
│
├── static/
│   ├── css/
│   │   └── style.css               # Responsive CSS with severity colors
│   └── js/
│       ├── map.js                  # Leaflet map, markers, heatmap, polling
│       ├── report.js               # Geolocation, file upload, form submission
│       └── admin.js                # Dashboard stats, charts, table
│
├── instance/
│   └── roadpulse.db                # SQLite database (auto-created)
│
└── uploads/
    └── (incident photos)           # Saved image files
```

---

## 🎬 Quick Demo Script (Copy & Paste for 5-Min Runthrough)

```markdown
# RoadPulse AI — 5-Minute Live Demo

**Timeline:**
- 0:00–0:30 — Show live map (default incidents seeded from script)
- 0:30–1:30 — Submit a test report (phone with GPS)
- 1:30–2:15 — Gemini classification happens; result toast shows severity + department
- 2:15–2:45 — Submit duplicate to show merge + confidence increase
- 2:45–3:30 — Switch to map, show new marker and heatmap update
- 3:30–4:15 — Open admin dashboard, show stats cards, charts, GIS map
- 4:15–4:45 — Explain 3 substitutions (Gemini vs YOLO, haversine vs embeddings, SQLite vs Postgres)
- 4:45–5:00 — Closing: "It works, it's real, it's one day, and it's defensible."
```

---

## 🏁 Ready to Demo!

You now have a **fully functional, AI-powered road incident reporting system** that:

✅ Collects reports with photos and GPS  
✅ Uses Gemini to classify incidents (type + severity + confidence)  
✅ Detects duplicates automatically  
✅ Routes to departments by incident type  
✅ Displays a live map with severity heatmap  
✅ Shows an admin dashboard with real-time stats  
✅ Uses only free tier APIs and local SQLite  
✅ Ships with zero external dependencies (just Flask + requests)  

**No build step. No npm. No Docker. No database setup. No API keys beyond Gemini. Just `python app.py` and go.**

Good luck at the hackathon! 🚀

---

**Questions?** Read the full `README.md` for API reference and troubleshooting.
