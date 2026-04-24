# Jarvis — Running Tracker

A personal running dashboard that tracks workouts, shoe mileage, and weekly stats. Imports runs directly from Strava.

---

## Features

- **Dashboard** — weekly/monthly/yearly mileage totals, a bar chart of weekly history, and shoe mileage cards
- **Workout log** — paginated table with inline editing for workout type, shoe, and notes
- **Shoe tracker** — tracks mileage per shoe pair, progress toward a 400-mile retirement threshold
- **Strava import** — OAuth connection pulls all runs from Jan 1, 2026 onward; reverse geocodes start location via Geoapify
- **Manual logging** — add workouts with distance, duration, type, shoe, notes, and location

---

## Tech Stack

| Layer    | Technology |
|----------|-----------|
| Backend  | Python 3.11 + FastAPI |
| Database | SQLite (single file, zero setup) |
| Frontend | Vanilla HTML / CSS / JS — no framework, no build step |
| Secrets  | `python-dotenv` → `.env` |

---

## Setup

### 1. Clone and activate the environment
```bash
git clone <repo-url>
cd running-tracker
conda activate running-tracker
```

### 2. Install dependencies
```bash
pip install -r requirements.txt
```

### 3. Create your `.env` file
```
STRAVA_CLIENT_ID=your_id
STRAVA_CLIENT_SECRET=your_secret
GEOAPIFY_API_KEY=your_key
```

### 4. Run the server
```bash
cd backend
uvicorn main:app --reload --port 8000
```

### 5. Open in browser
```
http://localhost:8000
```

The database (`running_tracker.db`) is created automatically on first run.
API docs are available at `http://localhost:8000/docs`.

---

## Project Structure

```
running-tracker/
├── backend/
│   ├── main.py         # All FastAPI routes
│   └── database.py     # SQLite connection, schema, migrations
├── frontend/
│   ├── index.html      # Single page — Dashboard / Log Workout / Shoes tabs
│   ├── style.css       # Old-internet aesthetic (white, Georgia serif, forest green)
│   └── app.js          # All browser logic
├── .env                # API secrets — never committed
├── requirements.txt    # Python dependencies
├── ARCHITECTURE.md     # Design decisions and tradeoffs
└── BACKLOG.md          # Feature backlog
```

---

## Planned

- Garmin API integration — write workouts directly to a connected watch
