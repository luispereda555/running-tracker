"""
backfill_strava.py — One-off script to populate duration_seconds, avg_heart_rate,
and location for workouts already imported from Strava.

Run from the backend/ directory with the conda env active:
    python backfill_strava.py

Only fills in NULL values — never overwrites data you've already set.
"""

import time
from datetime import datetime, timezone

import requests as http
from dotenv import load_dotenv
from database import get_connection

load_dotenv()

import os
STRAVA_CLIENT_ID     = os.getenv("STRAVA_CLIENT_ID")
STRAVA_CLIENT_SECRET = os.getenv("STRAVA_CLIENT_SECRET")
GEOAPIFY_API_KEY     = os.getenv("GEOAPIFY_API_KEY")


def reverse_geocode(lat: float, lng: float):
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
        city   = props.get("city") or props.get("town") or props.get("village")
        if suburb and city:
            return f"{suburb}, {city}"
        if city:
            state = props.get("state_code") or props.get("state")
            return f"{city}, {state}" if state else city
        return props.get("formatted")
    except Exception:
        return None


def get_valid_token(conn):
    row = conn.execute("SELECT * FROM strava_tokens LIMIT 1").fetchone()
    if not row:
        raise SystemExit("No Strava account connected. Connect via the app first.")

    if row["expires_at"] > time.time():
        return row["access_token"]

    print("Token expired — refreshing…")
    resp = http.post("https://www.strava.com/oauth/token", data={
        "client_id":     STRAVA_CLIENT_ID,
        "client_secret": STRAVA_CLIENT_SECRET,
        "refresh_token": row["refresh_token"],
        "grant_type":    "refresh_token",
    })
    resp.raise_for_status()
    new = resp.json()
    conn.execute("""
        UPDATE strava_tokens
        SET access_token = ?, refresh_token = ?, expires_at = ?
        WHERE id = ?
    """, (new["access_token"], new["refresh_token"], new["expires_at"], row["id"]))
    conn.commit()
    return new["access_token"]


def main():
    conn = get_connection()
    token = get_valid_token(conn)

    after = int(datetime(2026, 1, 1, tzinfo=timezone.utc).timestamp())
    print("Fetching activities from Strava…")
    resp = http.get(
        "https://www.strava.com/api/v3/athlete/activities",
        headers={"Authorization": f"Bearer {token}"},
        params={"after": after, "per_page": 100},
    )
    resp.raise_for_status()
    activities = resp.json()
    print(f"  {len(activities)} activities returned")

    updated = 0
    locations_added = 0
    for a in activities:
        strava_id    = str(a["id"])
        moving_time  = a.get("moving_time")
        avg_hr_raw   = a.get("average_heartrate")
        avg_hr       = int(round(avg_hr_raw)) if avg_hr_raw else None

        # Resolve location only when the workout is missing it and has GPS coords.
        location = None
        needs_location = conn.execute(
            "SELECT 1 FROM workouts WHERE strava_activity_id = ? AND location IS NULL",
            (strava_id,)
        ).fetchone()
        if needs_location:
            latlng = a.get("start_latlng") or []
            if len(latlng) == 2:
                location = reverse_geocode(latlng[0], latlng[1])
                time.sleep(0.2)  # stay within Geoapify's 5 req/sec limit

        cursor = conn.execute("""
            UPDATE workouts
            SET duration_seconds = COALESCE(duration_seconds, ?),
                avg_heart_rate   = COALESCE(avg_heart_rate, ?),
                location         = COALESCE(location, ?)
            WHERE strava_activity_id = ?
        """, (moving_time, avg_hr, location, strava_id))

        if cursor.rowcount:
            updated += 1
            if location:
                locations_added += 1

    conn.commit()
    conn.close()
    print(f"Done — {updated} workout(s) updated, {locations_added} location(s) added.")


if __name__ == "__main__":
    main()
