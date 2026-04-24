# Jarvis — Running Tracker

## Browser testing
Use the **Claude in Chrome MCP** (`mcp__Claude_in_Chrome__*`) or **computer-use** for UI verification. Do NOT use the Playwright MCP — it consumes too many tokens.

## How to run
```bash
cd /Users/luispereda/Documents/claude_projects/running-tracker
conda activate running-tracker
cd backend
uvicorn main:app --reload --port 8000
```
`http://localhost:8000` · API docs at `/docs`

## Stack
- **Backend:** Python 3.11, FastAPI, raw sqlite3 (no ORM)
- **Frontend:** Vanilla HTML/CSS/JS — no framework, no build step
- **Secrets:** `python-dotenv` → `.env` — never commit (`STRAVA_CLIENT_ID`, `STRAVA_CLIENT_SECRET`, `GEOAPIFY_API_KEY`)

## Project structure
```
running-tracker/
├── backend/
│   ├── main.py         # All FastAPI routes
│   └── database.py     # SQLite connection, schema, init
├── frontend/
│   ├── index.html      # Single page — Dashboard / Log Workout / Shoes tabs
│   ├── style.css       # Old-internet aesthetic
│   └── app.js          # All browser logic
├── running_tracker.db  # Auto-created on first run
├── .env                # STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET
├── BACKLOG.md          # Feature backlog — update at the end of every session
└── ARCHITECTURE.md     # Design decisions and tradeoffs (verbose)
```

## Database schema
**shoes:** id, name, brand, model, color, total_miles, is_active, added_date

**workouts:** id, date, miles, workout_type, notes, shoe_id (nullable FK → shoes), strava_activity_id, strava_name, duration_seconds (nullable), location (nullable — auto-populated from Geoapify on Strava import, or entered manually), avg_heart_rate (nullable INTEGER — populated from Strava `average_heartrate` on import, or via backfill script)

**workout_type values:** easy, long run, marathon pace, tempo, interval, repetition, strides, cutdown, race, bike, elliptical

**strava_tokens:** id, athlete_id, athlete_name, access_token, refresh_token, expires_at

## API routes
| Method | Path | What it does |
|--------|------|-------------|
| GET | `/shoes` | List all shoes |
| POST | `/shoes` | Add shoe (name, brand, model, color, initial_miles) |
| PATCH | `/shoes/{id}` | Update shoe fields |
| PATCH | `/shoes/{id}/retire` | Retire a shoe |
| DELETE | `/shoes/{id}` | Delete shoe (blocked if workouts exist) |
| GET | `/workouts` | Paginated workouts + shoe name joined. Params: `limit` (default 30), `offset` (default 0) |
| POST | `/workouts` | Log workout (shoe_id, duration_seconds optional) |
| PATCH | `/workouts/{id}` | Update workout fields (workout_type, notes, shoe_id, avg_heart_rate, duration_seconds). shoe_id=-1 clears the shoe; avg_heart_rate=0 or duration_seconds=0 clears those fields. Adjusts shoe total_miles automatically |
| DELETE | `/workouts/{id}` | Delete workout |
| GET | `/stats/weekly` | This week / last week / this month / this year — miles, runs, duration |
| GET | `/stats/weekly-history` | Miles per week from Jan 1, 2026 (for chart) |
| GET | `/strava/status` | Connection status + athlete name |
| GET | `/auth/strava` | Redirect to Strava OAuth |
| GET | `/auth/strava/callback` | OAuth callback — stores tokens, redirects to `/` |
| GET | `/strava/activities` | Preview importable runs (nothing saved) |
| POST | `/strava/import` | Import unimported runs; backfills duration on existing rows |

## Conventions
- Forms use `FormData` — never `e.target.fieldname`
- All API calls go through the `api()` helper in `app.js`
- Schema defined in `init_db()` in `database.py` — base columns in `CREATE TABLE`, new columns added via `PRAGMA table_info()` + `ALTER TABLE` migrations
- Frontend served by FastAPI via `StaticFiles` — one server, one port
- Strava tokens auto-refresh in `get_valid_strava_token()` before any API call
- Duration entered as `MM:SS` / `H:MM:SS` in the form, parsed to seconds in the browser before POST

## Visual design tokens
- Background: white · Text: black · Accent: `#2d5a27` (forest green)
- Headings/numbers: Georgia serif · UI text: Arial
- Flat borders, no shadows or rounded corners
- Shoe mileage bar scales to 400-mile retirement threshold
- Workout type badges: pastel pill badges (`.badge`, `.badge-{type}`), dark text on pale background. Custom JS dropdown replaces native `<select>` for pill appearance
- Inline editing: workout table cells for type (custom pill dropdown), shoe (native select), and notes (expanding textarea) are directly editable — save on change/blur via `PATCH /workouts/{id}`

## Planned features
- Garmin API integration (write workouts to watch — needs API key)
