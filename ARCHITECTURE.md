# Jarvis — Running Tracker Architecture Documentation

## What this app does
Tracks running shoe mileage, daily workouts, and weekly mileage totals. Imports runs directly from Strava via OAuth. Future: Garmin watch integration.

---

## Tech Stack

| Layer    | Technology | Why we chose it |
|----------|-----------|-----------------|
| Backend  | Python 3.11 + FastAPI | Modern, fast, excellent auto-generated docs at `/docs` |
| Database | SQLite | Zero setup, single file, perfect for a single-user app |
| Frontend | Vanilla HTML/CSS/JS | No framework overhead — keeps the concepts visible while learning |
| HTTP client | `requests` | Makes server-side HTTP calls to the Strava and Geoapify APIs |
| Secrets | `python-dotenv` | Loads `.env` into the process environment at startup |
| Environment | conda (`running-tracker` env) | Isolates Python 3.11 and dependencies from system Python |

---

## Directory Structure

```
running-tracker/
├── backend/
│   ├── main.py              # FastAPI app: all routes (URLs the frontend calls)
│   ├── database.py          # SQLite connection, schema definition, DB init
│   └── backfill_strava.py   # One-off script: populates duration_seconds, avg_heart_rate, and location for existing Strava rows
├── frontend/
│   ├── index.html      # Page structure and tab layout
│   ├── style.css       # Old-internet aesthetic (white bg, Georgia serif, forest green #2d5a27)
│   ├── app.js          # Browser logic: fetch data, handle forms, update DOM
│   ├── images/         # Decorative side panel images (vzla, reds, aves, duke, sf, nyc)
│   ├── favicon.svg     # Running figure icon (SVG)
│   └── favicon.png     # Running figure icon (PNG, for uploads)
├── running_tracker.db  # SQLite database file (auto-created on first run)
├── .env                # STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET, GEOAPIFY_API_KEY — never commit
├── requirements.txt    # Python dependencies
├── CLAUDE.md           # Briefing file for Claude — auto-loaded each conversation
└── ARCHITECTURE.md     # This file
```

---

## Database Schema

### `shoes`
Stores each pair of running shoes.

| Column       | Type    | Notes |
|-------------|---------|-------|
| id           | INTEGER | Auto-incrementing primary key |
| name         | TEXT    | User's nickname (e.g. "Race day Alphaflys") |
| brand        | TEXT    | e.g. "Nike" |
| model        | TEXT    | e.g. "Alphafly 3" |
| color        | TEXT    | Optional color description |
| total_miles  | REAL    | Running total — updated on every workout log/delete (only when shoe is assigned) |
| is_active    | INTEGER | 1 = active, 0 = retired |
| added_date   | DATE    | Defaults to today |

### `workouts`
One row per run/workout session.

| Column              | Type    | Notes |
|--------------------|---------|-------|
| id                  | INTEGER | Auto-incrementing primary key |
| date                | DATE    | Date of the workout |
| miles               | REAL    | Distance covered |
| workout_type        | TEXT    | "easy", "long run", "marathon pace", "tempo", "interval", "repetition", "strides", "cutdown", "race", "bike", "elliptical" |
| notes               | TEXT    | Optional free-text |
| shoe_id             | INTEGER | Nullable FK → shoes.id. NULL for Strava imports until user tags manually |
| strava_activity_id  | TEXT    | Unique — prevents importing the same activity twice |
| strava_name         | TEXT    | Activity name from Strava (e.g. "Morning Run") |
| duration_seconds    | INTEGER | Nullable. Populated from Strava's `moving_time` on import, or entered manually on the Log Workout form |
| location            | TEXT    | Nullable. Auto-populated via Geoapify reverse geocoding on Strava import (using `start_latlng`); or entered manually. Format: "Neighborhood, City" |
| avg_heart_rate      | INTEGER | Nullable. Populated from Strava's `average_heartrate` on import, or via `backfill_strava.py`. Displayed in the workout table but not inline-editable. |

### `strava_tokens`
Stores the OAuth credentials for the connected Strava account. Only ever one row.

| Column        | Type    | Notes |
|--------------|---------|-------|
| id            | INTEGER | Primary key |
| athlete_id    | INTEGER | Strava's internal athlete ID |
| athlete_name  | TEXT    | e.g. "Luis Pereda" |
| access_token  | TEXT    | Short-lived (6 hours). Auto-refreshed before use |
| refresh_token | TEXT    | Long-lived. Used to get a new access_token |
| expires_at    | INTEGER | Unix timestamp — compared against `time.time()` to detect expiry |

---

## API Routes

All routes are documented interactively at `http://localhost:8000/docs`.

| Method | Path | What it does |
|--------|------|-------------|
| GET    | `/shoes` | List all shoes |
| POST   | `/shoes` | Add a new shoe |
| PATCH  | `/shoes/{id}` | Update shoe fields |
| PATCH  | `/shoes/{id}/retire` | Mark shoe as retired |
| DELETE | `/shoes/{id}` | Delete shoe — blocked if workouts exist against it |
| GET    | `/workouts` | Paginated workouts (LEFT JOIN — null shoe rows still appear). Params: `limit` (default 30), `offset` (default 0) |
| POST   | `/workouts` | Log a new workout (shoe and duration optional) |
| PATCH  | `/workouts/{id}` | Update workout_type, notes, shoe_id, avg_heart_rate, or duration_seconds. shoe_id=-1 clears the shoe; avg_heart_rate=0 or duration_seconds=0 clears those fields. Adjusts shoe total_miles automatically |
| DELETE | `/workouts/{id}` | Delete a workout (subtracts miles from shoe only if shoe assigned) |
| GET    | `/stats/weekly` | This week, last week, this month, this year — miles, runs, duration |
| GET    | `/stats/weekly-history` | Miles per week from Jan 1, 2026 to current week (used by dashboard chart) |
| GET    | `/strava/status` | Whether Strava is connected + athlete name |
| GET    | `/auth/strava` | Redirects user to Strava's OAuth authorization page |
| GET    | `/auth/strava/callback` | Receives OAuth code, exchanges for tokens, stores in DB |
| GET    | `/strava/activities` | Fetches importable runs from Jan 1, 2026 (preview only, nothing saved) |
| POST   | `/strava/import` | Imports all unimported runs from Jan 1, 2026; also backfills duration on existing rows |

---

## Key Design Decisions

### 1. Denormalized `total_miles` on the `shoes` table
**Decision:** Store a running total on the shoe row, updated on every insert/delete.

**Alternative:** Calculate it fresh every time with `SELECT SUM(miles) FROM workouts WHERE shoe_id = ?`.

**Why we chose denormalization:** For a shoe list with many pairs and hundreds of workouts, summing every time is wasteful. The tradeoff is we must remember to update `total_miles` in two places (insert and delete), and only when shoe_id is not null.

### 2. Nullable `shoe_id` on workouts
**Decision:** `shoe_id` is optional — workouts can exist without a shoe assigned.

**Why:** Strava imports don't know about our local shoes. Rather than forcing a pre-import assignment step, we import everything with `shoe_id = NULL` and let the user tag them manually. This also makes manual workout logging more flexible.

**Consequence:** `GET /workouts` uses `LEFT JOIN` instead of `JOIN` so shoeless workouts still appear. Miles are only added/subtracted from a shoe when `shoe_id` is not null.

### 3. Strava OAuth flow
**Decision:** Standard OAuth 2.0 authorization code flow.

**How it works:**
1. User clicks "Connect to Strava" → browser hits `GET /auth/strava`
2. Server redirects to Strava's auth page with our `client_id` and `redirect_uri`
3. User approves → Strava sends a one-time `code` to `GET /auth/strava/callback`
4. Server exchanges the code for `access_token` + `refresh_token` via POST to Strava
5. Tokens stored in `strava_tokens` table, user redirected to dashboard

**Token refresh:** Access tokens expire after 6 hours. `get_valid_strava_token()` checks `expires_at` before every Strava API call and refreshes automatically if needed. The new tokens are written back to the DB.

### 4. Import strategy: bulk import from Jan 1, 2026
**Decision:** `POST /strava/import` fetches all runs from Jan 1, 2026 onward and imports everything not already in the DB. On the same call, it backfills `duration_seconds` on any existing rows that are missing it.

**Why Jan 1, 2026:** Luis wants a full year of data. The timestamp is computed as `datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp()` — readable and not a magic number.

**Idempotency:** The unique index on `strava_activity_id` guarantees running import twice doesn't create duplicates. The backfill UPDATE only touches rows where `duration_seconds IS NULL`.

**Backfill script:** `backend/backfill_strava.py` is a standalone one-off script that populates `duration_seconds`, `avg_heart_rate`, and `location` for existing Strava rows using `COALESCE` — safe to run multiple times without overwriting already-populated values. Location geocoding uses the same Geoapify reverse geocoding logic as the import flow, with a 0.2s sleep between calls to stay within the 5 req/sec rate limit. Kept separate from `main.py` to avoid cluttering the API with one-time utility logic.

### 5. Schema migrations via `PRAGMA table_info()` + `ALTER TABLE`
**Decision:** New columns added after initial schema creation use a migration pattern: check if the column exists via `PRAGMA table_info(workouts)`, and only run `ALTER TABLE ... ADD COLUMN` if it's missing.

**Why:** `CREATE TABLE IF NOT EXISTS` only runs on first creation — it won't add new columns to an existing database. The `PRAGMA` check makes the migration idempotent, so it's safe to run on every app startup without risk of errors on a fresh or already-migrated database.

### 6. SQLite over PostgreSQL
**Decision:** Use SQLite (a single file) instead of a full Postgres server.

**Why:** Single-user app. No concurrent writes, zero setup. Migrating to Postgres later requires only changing the connection string in `database.py`.

### 7. No ORM (SQLAlchemy, etc.)
**Decision:** Write raw SQL strings instead of using an Object-Relational Mapper.

**Why:** ORMs hide the SQL. Writing `SELECT * FROM workouts WHERE shoe_id = ?` is more instructive than `session.query(Workout).filter_by(shoe_id=id)`.

### 8. Vanilla JS over React/Vue
**Decision:** Plain JavaScript in one file instead of a frontend framework.

**Why:** Frameworks solve problems we don't have yet. A single `app.js` that fetches data and updates the DOM is readable and learnable at this stage.

### 9. Frontend served by the backend
**Decision:** FastAPI serves the HTML/CSS/JS files directly via `StaticFiles`.

**Why:** One server process, one port, no CORS issues. A more production-grade setup would separate them, but that adds complexity we don't need yet.

### 10. `FormData` for reading form inputs
**Decision:** Use `new FormData(e.target)` instead of `e.target.fieldname`.

**Why:** `e.target.fieldname` can silently return the wrong value when a field name clashes with a built-in HTML element property (e.g. `color`). `FormData.get("fieldname")` reads by `name` attribute with no ambiguity.

### 11. Workout table pagination via limit/offset

**Decision:** `GET /workouts` accepts `limit` and `offset` query params. The frontend tracks `currentPage` and fetches `limit=30&offset=page*30`. Prev/Next buttons are rendered below the table; Next is disabled when the response returns fewer than 30 rows (i.e. the last page).

**Why not a total count:** Returning a count alongside the rows would require an extra `SELECT COUNT(*)` query. Instead, we infer "last page" from the response length — if fewer than `PAGE_SIZE` rows come back, there's nothing more to fetch. Simpler, one query.

### 13. Geoapify for reverse geocoding
**Decision:** Use the Geoapify Reverse Geocoding API to convert Strava's `start_latlng` coordinates into a human-readable location string (e.g. "Upper West Side, New York").

**Why Geoapify over alternatives:**
- Nominatim (OpenStreetMap): neighborhood-level detail but rate-limited to 1 req/sec — awkward for batch imports
- `reverse_geocoder` library: offline and fast but city-level only, no neighborhood detail
- Geoapify: 5 req/sec, 3k/day free tier, neighborhood-level detail — best fit for a personal tracker

**Format:** We prefer `suburb + city`. If no suburb is available, we fall back to `city + state`. The function returns `None` on any failure so a bad geocode never blocks an import.

**Manual entry:** The Log Workout form also accepts a free-text location field, giving full control when logging manually.

### 12. SVG chart rendered in JS, no charting library
**Decision:** The weekly mileage chart is built as an inline SVG string in `app.js`, no Chart.js or D3.

**Why:** Fits the no-dependency, no-build-step philosophy of the project. The chart is simple enough (one series of bars) that a library would be overkill. The SVG is generated from the `/stats/weekly-history` endpoint data and injected into a `#weekly-chart` div.

---

## How to Run

```bash
# 1. Activate the conda environment
conda activate running-tracker

# 2. Install dependencies (first time or after requirements.txt changes)
pip install -r requirements.txt

# 3. Make sure .env has your credentials
# STRAVA_CLIENT_ID=your_id
# STRAVA_CLIENT_SECRET=your_secret
# GEOAPIFY_API_KEY=your_key

# 4. Start the server
cd /Users/luispereda/Documents/claude_projects/running-tracker/backend
uvicorn main:app --reload --port 8000

# 5. Open in browser
# http://localhost:8000
```

The database file (`running_tracker.db`) is created automatically on first run.

---

### 14. Inline workout editing directly in the table

**Decision:** Workout type, shoe, and notes are editable directly in the table row — no separate edit form or modal.

**workout_type:** Rendered as a custom pill dropdown (a styled `<span>` that opens a `<div>` list) rather than a native `<select>`. This allows full CSS control for the colored badge appearance. A document-level click listener closes any open dropdown; `stopPropagation()` prevents the pill's own click from immediately triggering that listener.

**shoe:** Native `<select>` — no special appearance needed here.

**notes:** `<textarea>` that collapses to a single line by default (overriding the global `min-height: 60px` with `min-height: unset`) and expands on focus. Saves on blur or Enter. Shift+Enter inserts a newline.

**Save mechanism:** All three fire `updateWorkout(id, field, value)` which sends a `PATCH /workouts/{id}` with only the changed field. Shoe changes also re-fetch `/shoes` and re-render the dashboard shoe mileage cards in real time via `renderShoeCards()`.

**shoe_id sentinel:** `-1` is used to signal "clear the shoe" because `null`/`None` in the JSON payload is indistinguishable from "field not provided."

### 15. `renderShoeCards()` extracted as a standalone helper

**Decision:** The dashboard shoe card rendering logic lives in `renderShoeCards(shoes)` rather than inline in `loadDashboard()`.

**Why:** Allows `updateWorkout()` to refresh just the shoe mileage cards after a shoe reassignment, without reloading the full dashboard (stats, chart, workout table). Avoids duplicating the rendering logic.

---

## Future: Garmin Integration
Write workouts directly to a Garmin watch via the Connect API.
- Needs a Garmin API key
- Add a "Send to Garmin" button on the Log Workout form
- Garmin is write-only from our perspective — not a source of truth, no schema changes needed
