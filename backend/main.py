"""
main.py — FastAPI application and all API route definitions

This is the entry point for the backend server. It defines every URL
("route") the frontend can call, what data it expects, and what it returns.

Key concepts used here:
  - FastAPI: the web framework that handles HTTP requests/responses
  - Pydantic: validates incoming JSON data against a schema (BaseModel classes)
  - CORS: allows the frontend (a different "origin") to talk to this server
  - sqlite3.Row: database rows that behave like dicts
  - python-dotenv: loads STRAVA_CLIENT_ID / STRAVA_CLIENT_SECRET from .env

To run this server:
    uvicorn main:app --reload --port 8000
"""

import os
import time
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

import requests as http
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pathlib import Path
from pydantic import BaseModel, Field
import sqlite3

from database import get_connection, init_db

load_dotenv()

STRAVA_CLIENT_ID = os.getenv("STRAVA_CLIENT_ID")
STRAVA_CLIENT_SECRET = os.getenv("STRAVA_CLIENT_SECRET")
STRAVA_REDIRECT_URI = "http://localhost:8000/auth/strava/callback"
GEOAPIFY_API_KEY = os.getenv("GEOAPIFY_API_KEY")

# Maps Strava's numeric workout_type field to our text labels (runs only).
# Strava: 0 = default run, 1 = race, 2 = long run, 3 = workout
STRAVA_WORKOUT_TYPE_MAP = {0: "easy", 1: "race", 2: "long run", 3: "tempo"}

# Maps Strava sport_type strings to our workout_type labels.
# None = use STRAVA_WORKOUT_TYPE_MAP (runs have a numeric subtype we care about).
STRAVA_SPORT_TYPE_MAP = {
    "Run":         None,
    "Ride":        "bike",
    "VirtualRide": "bike",
    "EBikeRide":   "bike",
    "Elliptical":  "elliptical",
}

# --- App setup ---

app = FastAPI(title="Running Tracker")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.on_event("startup")
def startup():
    init_db()


# ---------------------------------------------------------------------------
# Geoapify reverse geocoding
# ---------------------------------------------------------------------------

def reverse_geocode(lat: float, lng: float) -> Optional[str]:
    """
    Convert GPS coordinates to a human-readable location string.

    Calls the Geoapify Reverse Geocoding API, which returns structured
    address components. We prefer neighborhood + city (e.g. "Upper West Side,
    New York") and fall back to city + state if no neighborhood is available.

    Returns None if the API key is missing, coordinates are invalid, or the
    request fails — so a missing location never breaks an import.
    """
    if not GEOAPIFY_API_KEY or not lat or not lng:
        return None
    try:
        resp = http.get(
            "https://api.geoapify.com/v1/geocode/reverse",
            params={"lat": lat, "lon": lng, "apiKey": GEOAPIFY_API_KEY},
            timeout=5,
        )
        resp.raise_for_status()
        features = resp.json().get("features", [])
        if not features:
            return None
        props = features[0]["properties"]
        suburb = props.get("suburb") or props.get("neighbourhood") or props.get("city_district")
        city = props.get("city") or props.get("town") or props.get("village")
        if suburb and city:
            return f"{suburb}, {city}"
        if city:
            state = props.get("state_code") or props.get("state")
            return f"{city}, {state}" if state else city
        return props.get("formatted")
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------

class ShoeCreate(BaseModel):
    name: str = Field(..., min_length=1)
    brand: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    initial_miles: float = Field(0.0, ge=0)
    color: Optional[str] = None

class ShoeUpdate(BaseModel):
    name: Optional[str] = None
    brand: Optional[str] = None
    model: Optional[str] = None
    color: Optional[str] = None
    total_miles: Optional[float] = Field(None, ge=0)

class WorkoutUpdate(BaseModel):
    workout_type: Optional[str] = None
    notes: Optional[str] = None
    shoe_id: Optional[int] = None       # use -1 to explicitly clear the shoe
    avg_heart_rate: Optional[int] = None  # use 0 to explicitly clear
    duration_seconds: Optional[int] = None  # use 0 to explicitly clear

class WorkoutCreate(BaseModel):
    date: date
    miles: float = Field(..., gt=0)
    workout_type: str = Field(..., min_length=1)
    notes: Optional[str] = None
    shoe_id: Optional[int] = None  # nullable: Strava imports arrive without a shoe
    duration_seconds: Optional[int] = Field(None, ge=1)
    location: Optional[str] = None
    avg_heart_rate: Optional[int] = Field(None, ge=1)


# ---------------------------------------------------------------------------
# SHOE ROUTES
# ---------------------------------------------------------------------------

@app.get("/shoes")
def get_shoes():
    conn = get_connection()
    rows = conn.execute(
        "SELECT * FROM shoes ORDER BY is_active DESC, name ASC"
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.post("/shoes", status_code=201)
def create_shoe(shoe: ShoeCreate):
    conn = get_connection()
    cursor = conn.execute(
        "INSERT INTO shoes (name, brand, model, total_miles, color) VALUES (?, ?, ?, ?, ?)",
        (shoe.name, shoe.brand, shoe.model, shoe.initial_miles, shoe.color),
    )
    conn.commit()
    new_shoe = conn.execute(
        "SELECT * FROM shoes WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    conn.close()
    return dict(new_shoe)


@app.patch("/shoes/{shoe_id}/retire")
def retire_shoe(shoe_id: int):
    conn = get_connection()
    result = conn.execute(
        "UPDATE shoes SET is_active = 0 WHERE id = ?", (shoe_id,)
    )
    conn.commit()
    conn.close()
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="Shoe not found")
    return {"success": True}


@app.patch("/shoes/{shoe_id}")
def update_shoe(shoe_id: int, updates: ShoeUpdate):
    conn = get_connection()
    shoe = conn.execute("SELECT * FROM shoes WHERE id = ?", (shoe_id,)).fetchone()
    if not shoe:
        conn.close()
        raise HTTPException(status_code=404, detail="Shoe not found")

    fields = {k: v for k, v in updates.model_dump().items() if v is not None}
    if not fields:
        conn.close()
        return dict(shoe)

    set_clause = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE shoes SET {set_clause} WHERE id = ?",
        (*fields.values(), shoe_id),
    )
    conn.commit()
    updated = conn.execute("SELECT * FROM shoes WHERE id = ?", (shoe_id,)).fetchone()
    conn.close()
    return dict(updated)


@app.delete("/shoes/{shoe_id}")
def delete_shoe(shoe_id: int):
    conn = get_connection()
    shoe = conn.execute("SELECT * FROM shoes WHERE id = ?", (shoe_id,)).fetchone()
    if not shoe:
        conn.close()
        raise HTTPException(status_code=404, detail="Shoe not found")

    workout_count = conn.execute(
        "SELECT COUNT(*) as n FROM workouts WHERE shoe_id = ?", (shoe_id,)
    ).fetchone()["n"]
    if workout_count > 0:
        conn.close()
        raise HTTPException(
            status_code=409,
            detail=f"Cannot delete — this shoe has {workout_count} workout(s) logged against it. Retire it instead."
        )

    conn.execute("DELETE FROM shoes WHERE id = ?", (shoe_id,))
    conn.commit()
    conn.close()
    return {"success": True}


# ---------------------------------------------------------------------------
# WORKOUT ROUTES
# ---------------------------------------------------------------------------

@app.get("/workouts")
def get_workouts(limit: int = 30, offset: int = 0):
    """
    Return workouts newest first, with pagination via limit/offset.

    Uses LEFT JOIN instead of JOIN so that workouts without a shoe
    (strava imports) still appear — they'll just have null shoe fields.
    """
    conn = get_connection()
    rows = conn.execute("""
        SELECT w.*, s.name as shoe_name, s.brand, s.model
        FROM workouts w
        LEFT JOIN shoes s ON s.id = w.shoe_id
        ORDER BY w.date DESC
        LIMIT ? OFFSET ?
    """, (limit, offset)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.post("/workouts", status_code=201)
def create_workout(workout: WorkoutCreate):
    """
    Log a new workout.

    If shoe_id is provided, we verify the shoe exists and increment its
    total_miles. If shoe_id is null (e.g. a Strava import), we skip both
    steps — the shoe's total stays unchanged until the user assigns one.
    """
    conn = get_connection()

    if workout.shoe_id is not None:
        shoe = conn.execute(
            "SELECT id FROM shoes WHERE id = ?", (workout.shoe_id,)
        ).fetchone()
        if not shoe:
            conn.close()
            raise HTTPException(status_code=404, detail="Shoe not found")

    cursor = conn.execute(
        """INSERT INTO workouts (date, miles, workout_type, notes, shoe_id, duration_seconds, location, avg_heart_rate)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (workout.date, workout.miles, workout.workout_type, workout.notes, workout.shoe_id, workout.duration_seconds, workout.location, workout.avg_heart_rate),
    )

    if workout.shoe_id is not None:
        conn.execute(
            "UPDATE shoes SET total_miles = total_miles + ? WHERE id = ?",
            (workout.miles, workout.shoe_id),
        )

    conn.commit()
    new_workout = conn.execute(
        "SELECT * FROM workouts WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    conn.close()
    return dict(new_workout)


@app.delete("/workouts/{workout_id}")
def delete_workout(workout_id: int):
    """
    Delete a workout. Only subtracts miles from the shoe if one was assigned.
    """
    conn = get_connection()
    workout = conn.execute(
        "SELECT * FROM workouts WHERE id = ?", (workout_id,)
    ).fetchone()
    if not workout:
        conn.close()
        raise HTTPException(status_code=404, detail="Workout not found")

    conn.execute("DELETE FROM workouts WHERE id = ?", (workout_id,))

    if workout["shoe_id"] is not None:
        conn.execute(
            "UPDATE shoes SET total_miles = total_miles - ? WHERE id = ?",
            (workout["miles"], workout["shoe_id"]),
        )

    conn.commit()
    conn.close()
    return {"success": True}


@app.patch("/workouts/{workout_id}")
def update_workout(workout_id: int, update: WorkoutUpdate):
    conn = get_connection()
    workout = conn.execute(
        "SELECT * FROM workouts WHERE id = ?", (workout_id,)
    ).fetchone()
    if not workout:
        conn.close()
        raise HTTPException(status_code=404, detail="Workout not found")

    # Resolve new shoe_id: -1 means explicitly clear it
    new_shoe_id = workout["shoe_id"]
    if update.shoe_id is not None:
        new_shoe_id = None if update.shoe_id == -1 else update.shoe_id

    old_shoe_id = workout["shoe_id"]
    if new_shoe_id != old_shoe_id:
        if old_shoe_id is not None:
            conn.execute(
                "UPDATE shoes SET total_miles = total_miles - ? WHERE id = ?",
                (workout["miles"], old_shoe_id),
            )
        if new_shoe_id is not None:
            conn.execute(
                "UPDATE shoes SET total_miles = total_miles + ? WHERE id = ?",
                (workout["miles"], new_shoe_id),
            )

    fields: dict = {}
    if update.workout_type is not None:
        fields["workout_type"] = update.workout_type
    if update.notes is not None:
        fields["notes"] = update.notes if update.notes != "" else None
    if update.shoe_id is not None:
        fields["shoe_id"] = new_shoe_id
    if update.avg_heart_rate is not None:
        fields["avg_heart_rate"] = update.avg_heart_rate if update.avg_heart_rate > 0 else None
    if update.duration_seconds is not None:
        fields["duration_seconds"] = update.duration_seconds if update.duration_seconds > 0 else None

    if fields:
        set_clause = ", ".join(f"{k} = ?" for k in fields)
        conn.execute(
            f"UPDATE workouts SET {set_clause} WHERE id = ?",
            (*fields.values(), workout_id),
        )

    conn.commit()
    row = conn.execute(
        """SELECT w.*, s.name AS shoe_name FROM workouts w
           LEFT JOIN shoes s ON w.shoe_id = s.id
           WHERE w.id = ?""",
        (workout_id,),
    ).fetchone()
    conn.close()
    return dict(row)


# ---------------------------------------------------------------------------
# STATS ROUTES
# ---------------------------------------------------------------------------

@app.get("/stats/weekly")
def get_weekly_stats():
    today = date.today()
    this_monday = today - timedelta(days=today.weekday())
    last_monday = this_monday - timedelta(weeks=1)
    last_sunday = this_monday - timedelta(days=1)
    this_month_start = today.replace(day=1)
    this_year_start = today.replace(month=1, day=1)

    conn = get_connection()

    this_week = conn.execute("""
        SELECT COALESCE(SUM(miles), 0) as total, COUNT(*) as runs, COALESCE(SUM(duration_seconds), 0) as duration
        FROM workouts WHERE date >= ?
    """, (this_monday,)).fetchone()

    last_week = conn.execute("""
        SELECT COALESCE(SUM(miles), 0) as total, COUNT(*) as runs, COALESCE(SUM(duration_seconds), 0) as duration
        FROM workouts WHERE date >= ? AND date <= ?
    """, (last_monday, last_sunday)).fetchone()

    this_month = conn.execute("""
        SELECT COALESCE(SUM(miles), 0) as total, COUNT(*) as runs, COALESCE(SUM(duration_seconds), 0) as duration
        FROM workouts WHERE date >= ?
    """, (this_month_start,)).fetchone()

    this_year = conn.execute("""
        SELECT COALESCE(SUM(miles), 0) as total, COUNT(*) as runs, COALESCE(SUM(duration_seconds), 0) as duration
        FROM workouts WHERE date >= ?
    """, (this_year_start,)).fetchone()

    conn.close()
    return {
        "this_week":  {"total_miles": this_week["total"],  "runs": this_week["runs"],  "duration_seconds": this_week["duration"],  "start": str(this_monday)},
        "last_week":  {"total_miles": last_week["total"],  "runs": last_week["runs"],  "duration_seconds": last_week["duration"],  "start": str(last_monday)},
        "this_month": {"total_miles": this_month["total"], "runs": this_month["runs"], "duration_seconds": this_month["duration"], "start": str(this_month_start)},
        "this_year":  {"total_miles": this_year["total"],  "runs": this_year["runs"],  "duration_seconds": this_year["duration"],  "start": str(this_year_start)},
    }


@app.get("/stats/weekly-history")
def get_weekly_history():
    """Return miles per week from Jan 1, 2026 through the current week."""
    today = date.today()
    # Monday of the week containing Jan 1, 2026
    jan1 = date(2026, 1, 1)
    start = jan1 - timedelta(days=jan1.weekday())
    current_monday = today - timedelta(days=today.weekday())

    conn = get_connection()
    weeks = []
    week = start
    while week <= current_monday:
        next_week = week + timedelta(weeks=1)
        row = conn.execute("""
            SELECT COALESCE(SUM(miles), 0) as miles
            FROM workouts WHERE date >= ? AND date < ?
        """, (week, next_week)).fetchone()
        weeks.append({"week": str(week), "miles": round(row["miles"], 2)})
        week = next_week

    conn.close()
    return weeks


# ---------------------------------------------------------------------------
# STRAVA — OAuth + import
# ---------------------------------------------------------------------------

def get_valid_strava_token() -> Optional[str]:
    """
    Return a valid Strava access token, refreshing it first if it's expired.

    Strava tokens expire after 6 hours. The refresh_token is long-lived and
    can be exchanged for a new access_token + refresh_token pair at any time.
    We store the new tokens back in the DB so the next call is also fresh.

    Returns None if the user hasn't connected to Strava yet.
    """
    conn = get_connection()
    row = conn.execute("SELECT * FROM strava_tokens LIMIT 1").fetchone()
    conn.close()

    if not row:
        return None

    if row["expires_at"] > time.time():
        return row["access_token"]

    # Token expired — refresh it
    resp = http.post("https://www.strava.com/oauth/token", data={
        "client_id": STRAVA_CLIENT_ID,
        "client_secret": STRAVA_CLIENT_SECRET,
        "refresh_token": row["refresh_token"],
        "grant_type": "refresh_token",
    })
    resp.raise_for_status()
    new = resp.json()

    conn = get_connection()
    conn.execute("""
        UPDATE strava_tokens
        SET access_token = ?, refresh_token = ?, expires_at = ?
        WHERE id = ?
    """, (new["access_token"], new["refresh_token"], new["expires_at"], row["id"]))
    conn.commit()
    conn.close()

    return new["access_token"]


@app.get("/strava/status")
def strava_status():
    """Check whether the user has connected their Strava account."""
    conn = get_connection()
    row = conn.execute("SELECT athlete_name FROM strava_tokens LIMIT 1").fetchone()
    conn.close()
    return {
        "connected": row is not None,
        "athlete_name": row["athlete_name"] if row else None,
    }


@app.get("/auth/strava")
def strava_auth():
    """
    Step 1 of OAuth: redirect the user to Strava's authorization page.

    The user logs in on Strava's site and approves access. Strava then
    redirects them back to STRAVA_REDIRECT_URI with a one-time `code`.
    scope=activity:read_all grants read access to all activities.
    """
    url = (
        f"https://www.strava.com/oauth/authorize"
        f"?client_id={STRAVA_CLIENT_ID}"
        f"&redirect_uri={STRAVA_REDIRECT_URI}"
        f"&response_type=code"
        f"&scope=activity:read_all"
    )
    return RedirectResponse(url)


@app.get("/auth/strava/callback")
def strava_callback(code: str):
    """
    Step 2 of OAuth: Strava redirects here after the user approves access.

    We exchange the one-time `code` for a real access_token + refresh_token,
    store both in the DB, and redirect the user back to the dashboard.
    The `code` is single-use and expires in minutes — this must happen immediately.
    """
    resp = http.post("https://www.strava.com/oauth/token", data={
        "client_id": STRAVA_CLIENT_ID,
        "client_secret": STRAVA_CLIENT_SECRET,
        "code": code,
        "grant_type": "authorization_code",
    })
    resp.raise_for_status()
    data = resp.json()

    athlete = data["athlete"]
    conn = get_connection()
    conn.execute("DELETE FROM strava_tokens")  # only ever store one account
    conn.execute("""
        INSERT INTO strava_tokens (athlete_id, athlete_name, access_token, refresh_token, expires_at)
        VALUES (?, ?, ?, ?, ?)
    """, (
        athlete["id"],
        f"{athlete['firstname']} {athlete['lastname']}",
        data["access_token"],
        data["refresh_token"],
        data["expires_at"],
    ))
    conn.commit()
    conn.close()

    return RedirectResponse("/?strava=connected")


@app.get("/strava/activities")
def get_strava_activities():
    """
    Fetch recent runs from Strava that haven't been imported yet.

    We look back to Jan 1, 2026 and filter to:
      - sport_type == "Run" (excludes bikes, swims, hikes, etc.)
      - strava_activity_id not already in our workouts table

    Returns a preview list — nothing is saved to the DB yet.
    """
    token = get_valid_strava_token()
    if not token:
        raise HTTPException(status_code=401, detail="Not connected to Strava")

    after = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    resp = http.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers={"Authorization": f"Bearer {token}"},
        params={"after": after, "per_page": 100},
    )
    resp.raise_for_status()
    activities = resp.json()

    conn = get_connection()
    already_imported = {
        row["strava_activity_id"]
        for row in conn.execute(
            "SELECT strava_activity_id FROM workouts WHERE strava_activity_id IS NOT NULL"
        ).fetchall()
    }
    conn.close()

    runs = []
    for a in activities:
        sport_type = a.get("sport_type") or a.get("type")
        if sport_type not in STRAVA_SPORT_TYPE_MAP:
            continue
        strava_id = str(a["id"])
        if strava_id in already_imported:
            continue
        if STRAVA_SPORT_TYPE_MAP[sport_type] is None:
            workout_type = STRAVA_WORKOUT_TYPE_MAP.get(a.get("workout_type", 0), "easy")
        else:
            workout_type = STRAVA_SPORT_TYPE_MAP[sport_type]
        runs.append({
            "strava_id": strava_id,
            "name": a["name"],
            "date": a["start_date_local"][:10],
            "miles": round(a["distance"] / 1609.344, 2),
            "workout_type": workout_type,
        })

    return runs


@app.post("/strava/import")
def import_strava_activities():
    """
    Import all not-yet-imported Strava runs from Jan 1, 2026 onward.

    Each activity is inserted with shoe_id = NULL. The user assigns shoes
    manually afterward. We use INSERT OR IGNORE so that if an activity is
    somehow already in the DB, we silently skip it rather than crashing.

    Returns counts of how many were imported vs. skipped.
    """
    token = get_valid_strava_token()
    if not token:
        raise HTTPException(status_code=401, detail="Not connected to Strava")

    after = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    resp = http.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers={"Authorization": f"Bearer {token}"},
        params={"after": after, "per_page": 100},
    )
    resp.raise_for_status()
    activities = resp.json()

    conn = get_connection()
    already_imported = {
        row["strava_activity_id"]
        for row in conn.execute(
            "SELECT strava_activity_id FROM workouts WHERE strava_activity_id IS NOT NULL"
        ).fetchall()
    }

    imported = 0
    for a in activities:
        sport_type = a.get("sport_type") or a.get("type")
        if sport_type not in STRAVA_SPORT_TYPE_MAP:
            continue
        strava_id = str(a["id"])
        if strava_id in already_imported:
            continue

        if STRAVA_SPORT_TYPE_MAP[sport_type] is None:
            workout_type = STRAVA_WORKOUT_TYPE_MAP.get(a.get("workout_type", 0), "easy")
        else:
            workout_type = STRAVA_SPORT_TYPE_MAP[sport_type]

        latlng = a.get("start_latlng") or []
        location = reverse_geocode(latlng[0], latlng[1]) if len(latlng) == 2 else None

        avg_hr = a.get("average_heartrate")
        avg_hr = int(round(avg_hr)) if avg_hr else None
        conn.execute("""
            INSERT OR IGNORE INTO workouts
                (date, miles, workout_type, notes, shoe_id, strava_activity_id, strava_name, duration_seconds, location, avg_heart_rate)
            VALUES (?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?)
        """, (
            a["start_date_local"][:10],
            round(a["distance"] / 1609.344, 2),
            workout_type,
            strava_id,
            a["name"],
            a.get("moving_time"),
            location,
            avg_hr,
        ))
        imported += 1

    # Backfill duration_seconds and avg_heart_rate for any existing rows missing them
    backfilled = 0
    for a in activities:
        strava_id = str(a["id"])
        moving_time = a.get("moving_time")
        if moving_time:
            cursor = conn.execute("""
                UPDATE workouts SET duration_seconds = ?
                WHERE strava_activity_id = ? AND duration_seconds IS NULL
            """, (moving_time, strava_id))
            backfilled += cursor.rowcount
        avg_hr = a.get("average_heartrate")
        if avg_hr:
            conn.execute("""
                UPDATE workouts SET avg_heart_rate = ?
                WHERE strava_activity_id = ? AND avg_heart_rate IS NULL
            """, (int(round(avg_hr)), strava_id))

    conn.commit()
    conn.close()
    return {"imported": imported, "backfilled": backfilled}


# ---------------------------------------------------------------------------
# Serve frontend
# ---------------------------------------------------------------------------

@app.get("/")
def serve_frontend():
    return FileResponse(str(FRONTEND_DIR / "index.html"))
