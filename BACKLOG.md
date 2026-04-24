# Running Tracker — Backlog

Items that came up in conversation but weren't built yet. Pick these up in future sessions.

---

## In progress / next up

### 1. Editable workout type inline

**What:** Click the type badge in the workout table → it becomes a dropdown → auto-saves on change.
**Why:** Strava imports all come in as "easy" — need a quick way to fix them.
**What's needed:**
- Backend: `PATCH /workouts/{id}` endpoint (partial update, similar to shoe editing)
- Frontend: in `app.js`, render the badge as a clickable element; on click swap it for a `<select>`; on change call the API and swap back to a badge

---

### 2. Inline editing for workout rows

**What:** Make type, shoe, notes, and miles editable directly in the workout table. Date stays read-only.
**Why:** Strava imports come in with incomplete data — wrong type, no shoe, no notes. Editing should be fast and in-place without a separate form.
**What's needed:**
- Backend: `PATCH /workouts/{id}` endpoint (partial update — only update fields that are sent)
- Frontend: clicking a cell swaps it for an input/select; saving on blur or Enter; shoe field needs the active shoes list loaded
- Miles edit must also update the shoe's `total_miles` if a shoe is assigned (same logic as delete/re-add)

---

### 3. Assign shoe to a workout

**What:** No way to tag a shoe after import. Add inline shoe selector to workout rows (similar to workout type editing above).
**Why:** Strava imports arrive with `shoe_id = NULL` — user needs a way to assign them.
**Note:** This overlaps heavily with #2 — tackle together.

---

## Future ideas (not yet scoped)

- **Garmin integration** — write workouts directly to Garmin watch via Connect API (needs API key)
- **Don't re-import deleted workouts** — currently deleting a workout means it'll be re-pulled on next Strava import. Need an "ignored" flag or a separate `ignored_strava_ids` table to permanently exclude specific activities
- **Non-run Strava activities** — currently only imports `sport_type == "Run"`. Could expand to all activity types with a mapping for workout_type.

---

## Completed

- ~~**Decorative border images**~~ — Fixed side panels with personal logos (Venezuela flag, Reds, Aves, Duke, SF, NYC). Bounce animation on scroll. Hidden below 1140px viewport width.
- ~~**Expanded Strava import window**~~ — Changed from rolling 90 days to Jan 1, 2026 onward.
- ~~**Duration tracking**~~ — Added `duration_seconds` to workouts schema. Strava imports pull `moving_time`. Stats endpoint returns total duration per period. Displayed on stat cards as `Xh Ym`.
- ~~**Pace per run**~~ — Pace column added to workout table (`MM:SS /mi`). Duration input added to Log Workout form (`MM:SS` / `H:MM:SS`, parsed to seconds before POST). Workout table paginated (30 rows/page, Prev/Next controls).
- ~~**This Month / This Year stat cards**~~ — Added alongside This Week / Last Week.
- ~~**Weekly mileage chart**~~ — SVG bar chart on dashboard showing miles per week since Jan 1. Hover tooltip shows date + mileage.
- ~~**Shoe mileage progress bar**~~ — Green → yellow → red gradient bar at the bottom of each shoe card, scaled to 400-mile retirement threshold.
- ~~**Location backfill**~~ — Extended `backfill_strava.py` to also populate `location` for existing Strava-imported workouts. Calls Geoapify reverse geocoding from `start_latlng`; skips rows already populated; rate-limited to 5 req/sec.
