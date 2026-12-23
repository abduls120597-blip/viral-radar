"""SQLite storage: videos, channels, one row per video per scan, scans, report history."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS scans (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  started_at TEXT NOT NULL,
  finished_at TEXT,
  status TEXT,
  units_used INTEGER,
  videos_checked INTEGER,
  notes TEXT
);
CREATE TABLE IF NOT EXISTS channels (
  id TEXT PRIMARY KEY,
  title TEXT,
  subscribers INTEGER,          -- NULL when the channel hides it
  uploads_playlist TEXT,
  country TEXT,
  median_views REAL,            -- median views of its recent uploads (baseline)
  baseline_n INTEGER,
  baseline_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS videos (
  id TEXT PRIMARY KEY,
  title TEXT,
  channel_id TEXT,
  published_at TEXT,
  duration_s INTEGER,
  is_short INTEGER,             -- 1 = 3 minutes or under (YouTube's Shorts limit)
  grp TEXT,                     -- gta6 | gaming | general
  source TEXT,                  -- which search / chart found it
  description TEXT,
  tags TEXT,
  first_seen TEXT,
  last_seen TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
  video_id TEXT NOT NULL,
  scan_id INTEGER NOT NULL,
  taken_at TEXT NOT NULL,
  views INTEGER, likes INTEGER, comments INTEGER,
  score REAL, class TEXT, reason TEXT,
  vph_lifetime REAL, vph_recent REAL, accel REAL,
  PRIMARY KEY (video_id, scan_id)
);
CREATE TABLE IF NOT EXISTS reported (
  video_id TEXT PRIMARY KEY,
  first_reported TEXT,
  last_reported TEXT,
  last_class TEXT,
  last_score REAL,
  last_vph REAL,
  times INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS ideas (
  video_id TEXT,
  scan_id INTEGER,
  json TEXT,
  PRIMARY KEY (video_id, scan_id)
);
CREATE INDEX IF NOT EXISTS snap_scan ON snapshots(scan_id);
"""


def connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    cols = {r["name"] for r in con.execute("PRAGMA table_info(channels)")}
    if "country" not in cols:  # upgrade older databases
        con.execute("ALTER TABLE channels ADD COLUMN country TEXT")
    return con
