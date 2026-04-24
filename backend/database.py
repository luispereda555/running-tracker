"""
database.py — SQLite connection and schema setup

This module is the single place responsible for:
  1. Creating a connection to the SQLite database file
  2. Defining the schema (tables and columns)
  3. Initializing the database on first run
  4. Running idempotent migrations when the schema evolves

We use Python's built-in `sqlite3` module directly (no ORM) so the SQL
is visible and learnable. Every table definition here maps 1:1 to an
actual table in running_tracker.db.
"""

import sqlite3
from pathlib import Path

# The database file lives one level up from this file (project root).
# Path(__file__) is the absolute path to database.py itself.
# .parent gives the backend/ directory, .parent again gives the project root.
DB_PATH = Path(__file__).parent.parent / "running_tracker.db"


def get_connection() -> sqlite3.Connection:
    """
    Open and return a connection to the SQLite database.

    detect_types enables Python to convert SQLite DATE columns back into
    Python date objects automatically (instead of returning raw strings).

    row_factory makes rows behave like dictionaries (row["column_name"])
    instead of plain tuples (row[0]), which is much easier to work with.
    """
    conn = sqlite3.connect(DB_PATH, detect_types=sqlite3.PARSE_DECLTYPES)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")  # enforce FK constraints
    return conn


def init_db():
    """
    Create all tables if they don't already exist, and run any pending migrations.

    'CREATE TABLE IF NOT EXISTS' is idempotent — safe to run every time
    the app starts without wiping existing data.

    Migrations use PRAGMA table_info() to inspect the current schema before
    making changes, so they're also safe to run repeatedly.
    """
    conn = get_connection()
    cursor = conn.cursor()

    # --- shoes table ---
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS shoes (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            name        TEXT    NOT NULL,
            brand       TEXT    NOT NULL,
            model       TEXT    NOT NULL,
            color       TEXT,
            total_miles REAL    NOT NULL DEFAULT 0.0,
            is_active   INTEGER NOT NULL DEFAULT 1,
            added_date  DATE    NOT NULL DEFAULT (date('now'))
        )
    """)

    # --- workouts table ---
    # shoe_id is nullable: Strava imports arrive without a shoe assignment.
    # ON DELETE RESTRICT prevents deleting a shoe that still has workouts.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS workouts (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            date               DATE    NOT NULL,
            miles              REAL    NOT NULL,
            workout_type       TEXT    NOT NULL,
            notes              TEXT,
            shoe_id            INTEGER REFERENCES shoes(id) ON DELETE RESTRICT,
            strava_activity_id TEXT,
            strava_name        TEXT,
            duration_seconds   INTEGER
        )
    """)

    # Unique index prevents importing the same Strava activity twice.
    # WHERE clause limits uniqueness to non-NULL values so multiple
    # manually-logged workouts can coexist with strava_activity_id = NULL.
    cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_workouts_strava_id
        ON workouts(strava_activity_id)
        WHERE strava_activity_id IS NOT NULL
    """)

    # --- strava_tokens table ---
    # expires_at is a Unix timestamp compared against time.time() to decide when to refresh.
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS strava_tokens (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            athlete_id    INTEGER NOT NULL,
            athlete_name  TEXT,
            access_token  TEXT    NOT NULL,
            refresh_token TEXT    NOT NULL,
            expires_at    INTEGER NOT NULL
        )
    """)

    # Migrations: add columns to existing databases
    columns = [row[1] for row in cursor.execute("PRAGMA table_info(workouts)").fetchall()]
    if "location" not in columns:
        cursor.execute("ALTER TABLE workouts ADD COLUMN location TEXT")
    if "avg_heart_rate" not in columns:
        cursor.execute("ALTER TABLE workouts ADD COLUMN avg_heart_rate INTEGER")

    conn.commit()
    conn.close()
