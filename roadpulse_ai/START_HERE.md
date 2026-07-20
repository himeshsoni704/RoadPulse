# 🚗 RoadPulse AI — START HERE

**Welcome!** You now have a complete, working smart city road incident reporting app. This file tells you everything you need to know to get started and demo it.

---

## ⏱️ TL;DR (30 seconds)

```bash
cd roadpulse_ai
python app.py
# Open http://localhost:5000 on laptop
# Open http://192.168.1.YOUR_IP:5000 on phone (same Wi-Fi)
```

That's it. App is running. Report an incident → AI classifies it → appears on map.

---

## 📚 Read These Docs (In Order)

| Document | What It Contains | Time |
|----------|------------------|------|
| **This file** | Quick overview + what everything is | 2 min |
| **[SETUP_AND_DEMO.md](SETUP_AND_DEMO.md)** | Detailed setup + 5-min demo script + troubleshooting | 10 min |
| **[PROJECT_SUMMARY.md](PROJECT_SUMMARY.md)** | Why each choice was made + talking points for judges | 5 min |
| **[FINAL_CHECKLIST.md](FINAL_CHECKLIST.md)** | 30-min pre-demo checklist to verify everything works | 5 min |
| **[README.md](README.md)** | Full API reference + database schema (backup reference) | skim |

---

## 🎯 What This App Does (2 minutes)

### Citizen Flow
1. **Open map** on phone → sees all incidents with severity colors (green=low, red=critical)
2. **Click "Report Issue"** → modal opens
3. **GPS auto-captures** location (shows accuracy)
4. **Upload photo** of the road problem (pothole, flooding, debris, accident, etc.)
5. **Click submit** → "Analyzing with AI..." spinner
6. **Gemini Vision API classifies** the photo (type + severity + confidence + reasoning)
7. **System checks for duplicates** (same location, same type, within 24h) → merges if found
8. **Routes to department** (pothole → Public Works, flooding → Drainage, etc.)
9. **Map refreshes** every 15 seconds → new marker appears on map
10. **Admin can view** stats, charts, GIS map of all incidents

### Admin Flow
1. **Open `/admin`** dashboard on laptop
2. **See real-time stats:** total incidents, active devices, average confidence, duplicates detected
3. **See charts:** severity breakdown (doughnut) + type breakdown (bar chart)
4. **See GIS map** with incident markers
5. **Search/sort incident table** by type, severity, confidence
6. **All updates automatically every 30 seconds**

---

## 🏗️ Architecture (The Honest Version)

```
┌─────────────────────────────────────┐
│  User Phone with Leaflet.js Map     │
│  - GPS geolocation                  │
│  - Photo upload (device camera)     │
│  - Real-time markers + heatmap      │
└──────────────┬──────────────────────┘
               │
               │ POST /api/report
               │ (multipart: image + lat + lon + note)
               ▼
┌──────────────────────────────────────┐
│  Flask Backend (app.py)              │
│                                      │
│  1. Save image to /uploads/          │
│  2. Call Gemini REST API             │
│     Input: image + user note         │
│     Output: JSON {type, severity,    │
│               confidence, reason}    │
│  3. Check for duplicates             │
│     (haversine 50m + type + 24h)     │
│  4. Compute confidence               │
│     (formula: base * gps * dup)      │
│  5. Route to department (table)      │
│  6. Insert into SQLite DB            │
│  7. Return JSON response             │
└──────────────┬──────────────────────┘
               │
               ▼
┌──────────────────────────────────────┐
│  SQLite Database                     │
│  - incidents (id, lat, lon, type,    │
│               severity, confidence)  │
│  - devices (id, device_id, reports)  │
│  - verified_incidents (admin notes)  │
└──────────────────────────────────────┘
               │
               │ GET /api/incidents
               │ GET /api/stats
               ▼
┌──────────────────────────────────────┐
│  Frontend JS (map.js, admin.js)      │
│  - Fetch incidents every 15 sec      │
│  - Render Leaflet markers            │
│  - Update heatmap by severity        │
│  - Show admin dashboard charts       │
└──────────────────────────────────────┘
```

**Key architectural choices:**
- **Gemini instead of YOLO:** Works day-one, no training data needed
- **Haversine instead of embeddings:** 80% of value, 5% of effort
- **SQLite instead of Postgres:** Zero setup, instant startup
- **Plain HTML/CSS/JS instead of React:** No build step, opens in browser instantly

---

## 📁 Folder Structure (What You Get)

```
roadpulse_ai/
│
├─ app.py                          ← Main Flask app (500 lines)
├─ requirements.txt                ← pip packages (4 deps: flask, requests, python-dotenv, pillow)
├─ .env.example                    ← Copy to .env, add Gemini key
│
├─ app/                            ← Backend Python modules
│  ├─ __init__.py                  ← Flask app factory
│  ├─ db.py                        ← SQLite connection + queries
│  ├─ services/
│  │  └─ gemini_service.py         ← Gemini API calls
│  └─ utils/
│     ├─ duplicate.py              ← Haversine + duplicate detection
│     ├─ scoring.py                ← Confidence formula
│     ├─ routing_rules.py          ← Department assignment
│     └─ utils.py                  ← File upload, device ID, helpers
│
├─ migrations/
│  └─ schema.sql                   ← SQLite database schema (auto-created)
│
├─ templates/                      ← HTML pages
│  ├─ index.html                   ← Citizen map + report modal
│  └─ admin.html                   ← Admin dashboard
│
├─ static/
│  ├─ css/
│  │  └─ style.css                 ← Responsive CSS (mobile-first)
│  └─ js/
│     ├─ map.js                    ← Leaflet map, markers, polling
│     ├─ report.js                 ← Geolocation, upload, form submission
│     └─ admin.js                  ← Dashboard charts, table, stats
│
├─ instance/                       ← Created at runtime
│  └─ roadpulse.db                 ← SQLite database file
│
├─ uploads/                        ← Created at runtime
│  └─ [incident photos]            ← Saved user photos
│
└─ docs/                           ← You're reading these!
   ├─ START_HERE.md                (this file)
   ├─ SETUP_AND_DEMO.md            (setup guide + demo script)
   ├─ PROJECT_SUMMARY.md           (why each choice matters)
   ├─ FINAL_CHECKLIST.md           (pre-demo verification)
   └─ README.md                    (full API reference)
```

---

## 🚀 Getting Started (5 minutes)

### Step 1: Install Python (if you don't have it)
- Mac: `brew install python3`
- Windows: Download from [python.org](https://www.python.org)
- Linux: `sudo apt install python3`

Check: `python --version` should be 3.8+

### Step 2: Get a Gemini API Key (Free)
1. Go to [aistudio.google.com](https://aistudio.google.com/app/apikey)
2. Click "Create API Key"
3. Copy the key

### Step 3: Run the App
```bash
cd roadpulse_ai
cp .env.example .env           # Create config file
# Edit .env: paste your Gemini key next to GEMINI_API_KEY=
python app.py                  # Start server
```

You should see:
```
✓ Database initialized
🚀 Starting RoadPulse AI on 0.0.0.0:5000
```

### Step 4: Access the App

**On your laptop browser:**
- **User map:** http://localhost:5000
- **Admin dashboard:** http://localhost:5000/admin

**On your phone (same Wi-Fi):**
- Find your laptop IP: run `ifconfig | grep inet` (Mac) or `ipconfig` (Windows)
- Open: `http://192.168.1.YOUR_IP:5000` (replace `YOUR_IP`)

---

## 🎮 Quick Test (2 minutes)

1. **Open the map** on your laptop or phone
2. **Click "Report Issue"** button
3. **Upload any image** (street photo, test image, even a pothole from Google Images)
4. **Type a note** like "Test incident"
5. **Click "Submit Report"**
6. **Wait 5 seconds** while Gemini analyzes the photo
7. **Success toast appears** with type/severity/department
8. **Refresh the map** → new marker appears
9. **Click the marker** → see full incident details

**Done!** You've tested the whole pipeline.

---

## 🎤 What to Tell Judges (3 talking points)

### Point 1: "Why Gemini instead of training a custom YOLO?"
> Zero labeled data on day one. We chose a hosted multimodal LLM because it works instantly, handles all conditions (blurry, nighttime, different countries), and is transparent (we get reasoning back). This is exactly what a lean startup ships first. Production v2 will fine-tune a smaller model once real data accumulates.

### Point 2: "How do you handle duplicates without embeddings?"
> Haversine distance (50m radius) + same incident type + 24-hour window. Same pothole reported by 5 commuters → 1 merged report + 4 confirmations. This is 80% of the value for 5% of the engineering effort. We document the upgrade path (add text embedding similarity) but don't build it on day one.

### Point 3: "Where's your explainability?"
> Two sources: (1) Gemini's reasoning field — every classification returns a 1-2 sentence explanation the user can read. (2) Our transparent confidence formula — visible weighted sum printed in the UI (base confidence × GPS quality × duplicate factor). No black boxes.

---

## 🔧 If Something Goes Wrong

| Issue | Fix |
|-------|-----|
| "ModuleNotFoundError: flask" | Run `pip install -r requirements.txt` |
| "Address already in use" | Port 5000 is taken. Change `PORT` in `.env` to 5001 |
| "Gemini API error" | Check `.env` has your actual API key (not blank) |
| "GPS not working" | Manually enter lat/lon in the form; GPS fails on some networks |
| "Map shows blank" | Refresh browser (Cmd+Shift+R or Ctrl+Shift+R) |
| "Phone can't reach laptop" | Use phone hotspot; or use `127.0.0.1:5000` on same device |

**For detailed troubleshooting, see [SETUP_AND_DEMO.md](SETUP_AND_DEMO.md).**

---

## ✨ What Makes This Special

✅ **Works day-one** — No training, no GPU, no complex setup  
✅ **Actually demo-able** — Real live map, real Gemini classification, real SQLite data  
✅ **Honest architecture** — Every shortcut is documented and defensible  
✅ **Mobile-friendly** — Responsive design, works on any phone on same Wi-Fi  
✅ **Production-quality code** — Proper Flask structure, error handling, environment config  
✅ **Transparent AI** — User sees why a report was accepted (reasoning + formula)  
✅ **Zero external infra** — Runs on a laptop, no Docker, no cloud services needed  

---

## 📖 Next Steps

1. **Read [SETUP_AND_DEMO.md](SETUP_AND_DEMO.md)** if you want detailed setup + demo script
2. **Run `python app.py`** and open http://localhost:5000
3. **Test a report submission** on your phone
4. **Show the admin dashboard** to see stats and charts
5. **Read [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md)** before talking to judges
6. **Use [FINAL_CHECKLIST.md](FINAL_CHECKLIST.md)** to verify everything 30 min before demo

---

## 🎬 Demo Flow (5 minutes)

```
0:00 — "This is a smart city road incident reporting platform"
       Open map at http://localhost:5000
       
0:30 — "Citizens report incidents with a photo and GPS"
       Click "Report Issue" on phone
       Show GPS auto-capture
       
1:00 — "We use AI to classify the incident instantly"
       Upload a street/pothole photo
       Click submit
       
1:30 — "The AI returns type, severity, and a confidence score"
       Show "Analyzing with AI..." spinner
       
2:00 — "Result appears as a toast with the AI explanation"
       Success: "High priority → routed to Public Works"
       
2:30 — "Map updates automatically with the new incident"
       Refresh map, show new marker
       Click popup to see details
       
3:00 — "The system detects duplicates automatically"
       (Optional: submit same photo again to show merge)
       
3:30 — "Admins get a real-time dashboard with stats and analytics"
       Open http://localhost:5000/admin
       Show stat cards, charts, map, table
       
4:30 — "We chose Gemini over training a custom model because..."
       (See talking points above)
       
5:00 — Done!
```

---

## 🏁 You're Ready!

Everything is built, tested, and documented. 

**Just run `python app.py` and show them what you built.** 🚀

---

**Questions?** Read the relevant doc:
- Setup help → [SETUP_AND_DEMO.md](SETUP_AND_DEMO.md)
- Architecture explained → [PROJECT_SUMMARY.md](PROJECT_SUMMARY.md)
- Pre-demo checklist → [FINAL_CHECKLIST.md](FINAL_CHECKLIST.md)
- API reference → [README.md](README.md)

**Good luck at the hackathon!** ✨
