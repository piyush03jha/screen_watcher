"""Private SQLite store; only derived activity labels are retained."""
from datetime import datetime, timedelta
from pathlib import Path
import os
import sqlite3
import time


def data_dir():
    root = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "daylens"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    root.chmod(0o700)
    return root


def connect(path=None):
    os.umask(0o077)
    db = sqlite3.connect(path or data_dir() / "activity.sqlite3", timeout=10)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("""CREATE TABLE IF NOT EXISTS observations (
        id INTEGER PRIMARY KEY, started REAL NOT NULL, ended REAL NOT NULL,
        category TEXT NOT NULL, topic TEXT NOT NULL, confidence TEXT NOT NULL,
        inactive INTEGER NOT NULL CHECK(inactive IN (0,1)),
        CHECK(ended > started))""")
    db.execute("CREATE INDEX IF NOT EXISTS observations_start ON observations(started)")
    db.commit()
    return db


def add(db, start, end, activity, inactive=False):
    if end <= start:
        return
    db.execute("INSERT INTO observations(started,ended,category,topic,confidence,inactive) VALUES (?,?,?,?,?,?)",
               (start, end, activity.category, activity.topic, activity.confidence, int(inactive)))
    db.commit()


def bounds(day):
    start = time.mktime(datetime.combine(day, datetime.min.time()).timetuple())
    end = time.mktime(datetime.combine(day + timedelta(days=1), datetime.min.time()).timetuple())
    return start, end


def rows_for_day(db, day):
    start, end = bounds(day)
    return db.execute("""SELECT category, topic, MAX(started,?), MIN(ended,?), inactive
        FROM observations WHERE started < ? AND ended > ? ORDER BY started""",
        (start, end, end, start)).fetchall()
