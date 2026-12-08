from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS heads (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  media TEXT NOT NULL,
  state TEXT NOT NULL,
  pages_done INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  head_id TEXT NOT NULL,
  pages INTEGER NOT NULL,
  status TEXT NOT NULL,
  queue_pos INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT '',
  hang_cleared INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS locks (
  head_id TEXT PRIMARY KEY,
  job_id INTEGER,
  held INTEGER NOT NULL DEFAULT 0,
  since TEXT
);
CREATE TABLE IF NOT EXISTS paper_path (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  jammed INTEGER NOT NULL DEFAULT 0,
  sheet_in_path INTEGER NOT NULL DEFAULT 0,
  note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS policy (
  id INTEGER PRIMARY KEY CHECK (id = 1),
  exclusive_mode TEXT NOT NULL,
  jam_fate TEXT NOT NULL,
  cancel_releases INTEGER NOT NULL,
  requeue_front INTEGER NOT NULL,
  clear_mode TEXT NOT NULL DEFAULT '自动回开打'
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  at TEXT NOT NULL DEFAULT (datetime('now')),
  kind TEXT NOT NULL,
  detail TEXT NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout=5000")
    con.executescript(SCHEMA)
    # 轻量迁移：旧库补新列，新库已是完整结构
    cols = {r["name"] for r in con.execute("PRAGMA table_info(jobs)").fetchall()}
    if "hang_cleared" not in cols:
        con.execute("ALTER TABLE jobs ADD COLUMN hang_cleared INTEGER NOT NULL DEFAULT 0")
    pcols = {r["name"] for r in con.execute("PRAGMA table_info(policy)").fetchall()}
    if "clear_mode" not in pcols:
        con.execute(
            "ALTER TABLE policy ADD COLUMN clear_mode TEXT NOT NULL DEFAULT '自动回开打'"
        )
    con.commit()
    return con


@contextmanager
def db():
    con = connect()
    try:
        # 立即拿写锁：清障放行与飞行中的回列互斥，避免两档对打
        con.execute("BEGIN IMMEDIATE")
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def rows(con, sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def one(con, sql, args=()):
    r = con.execute(sql, args).fetchone()
    return dict(r) if r else None


def log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))
