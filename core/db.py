"""SQLite storage. The token map is NOT stored here (see privacy/vault.py)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime

from core.config import DB_PATH, DEFAULT_SETTINGS

SCHEMA = """
CREATE TABLE IF NOT EXISTS clients (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT UNIQUE,
    kind TEXT DEFAULT 'normal',          -- normal | startup
    display_name TEXT,                   -- real name, shown locally to the accountant only
    display_name_ar TEXT,
    company TEXT,                        -- the client's company: invoices it issues are SALES invoices
    email TEXT,
    language TEXT DEFAULT 'fr',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER,
    request_type TEXT,                   -- creation_file | monthly_documents | invoice_batch | document_submission | question | other_human_review
    status TEXT,                         -- RECU | EN_ATTENTE_DOCUMENTS | EN_ATTENTE_VALIDATION | TERMINE | SUIVI_STARTUP | REJETE
    stage TEXT,                          -- internal agent stage
    priority INTEGER DEFAULT 2,
    summary TEXT,
    intake_json TEXT DEFAULT '{}',       -- fields understood from the request (masked)
    checklist_json TEXT DEFAULT '{}',
    plan_json TEXT DEFAULT '{}',          -- processing plan proposed by the agent, approved by the accountant
    reminders INTEGER DEFAULT 0,
    period TEXT,                         -- for monthly files, e.g. 2027-03
    created_at TEXT,
    updated_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER,
    direction TEXT,                      -- in | out
    kind TEXT,                           -- client_email | missing_doc_request | reply | forecast_cover | advice
    subject TEXT,
    masked_body TEXT,
    language TEXT,
    status TEXT,                         -- received | pending_approval | approved | sent | rejected | superseded
    version INTEGER DEFAULT 1,
    attachments_json TEXT DEFAULT '[]',
    meta_json TEXT DEFAULT '{}',
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER,
    client_id INTEGER,
    filename TEXT,
    path TEXT,
    sha256 TEXT,
    doc_type TEXT,
    language TEXT,
    status TEXT,                         -- NOUVEAU | OK | ILLISIBLE | INCOHERENT | DOUBLON | ANOMALIE | EXPIRE
    reasons_json TEXT DEFAULT '[]',
    fields_json TEXT DEFAULT '{}',       -- extracted fields (masked tokens kept)
    checks_json TEXT DEFAULT '[]',
    replaced_by INTEGER,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id INTEGER,
    file_id INTEGER,
    decision TEXT,                       -- approved | rejected | modified | ask_client
    approver TEXT,
    note TEXT,
    draft_hash TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS llm_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id INTEGER,
    task TEXT,
    provider TEXT,
    prompt_version TEXT,
    payload_masked TEXT,                 -- exactly what left (or would leave) the laptop
    response TEXT,
    gate_result TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS forecasts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER,
    file_id INTEGER,
    version INTEGER,
    assumptions_json TEXT,
    results_json TEXT,
    diff_json TEXT DEFAULT '[]',
    approved INTEGER DEFAULT 0,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    client_id INTEGER,
    file_id INTEGER,
    period TEXT,
    actuals_json TEXT,
    confidence TEXT,
    alerts_json TEXT,
    created_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT,
    file_id INTEGER,
    step TEXT,
    action TEXT,
    input_ref TEXT,
    result TEXT,
    model TEXT,
    prompt_version TEXT,
    actor TEXT,
    prev_hash TEXT,
    hash TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def tx():
    conn = connect()
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        cols = {r[1] for r in c.execute("PRAGMA table_info(files)").fetchall()}
        if "plan_json" not in cols:          # database created before the plan step
            c.execute("ALTER TABLE files ADD COLUMN plan_json TEXT DEFAULT '{}'")
        ccols = {r[1] for r in c.execute("PRAGMA table_info(clients)").fetchall()}
        if "company" not in ccols:
            c.execute("ALTER TABLE clients ADD COLUMN company TEXT")
        for k, v in DEFAULT_SETTINGS.items():
            c.execute("INSERT OR IGNORE INTO settings(key, value) VALUES (?, ?)", (k, json.dumps(v)))


def get_settings() -> dict:
    with tx() as c:
        rows = c.execute("SELECT key, value FROM settings").fetchall()
    s = dict(DEFAULT_SETTINGS)
    s.update({r["key"]: json.loads(r["value"]) for r in rows})
    return s


def set_setting(key: str, value) -> None:
    with tx() as c:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?, ?)", (key, json.dumps(value)))


def q(sql: str, params: tuple = ()) -> list[dict]:
    with tx() as c:
        return [dict(r) for r in c.execute(sql, params).fetchall()]


def q1(sql: str, params: tuple = ()) -> dict | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def ex(sql: str, params: tuple = ()) -> int:
    with tx() as c:
        cur = c.execute(sql, params)
        return cur.lastrowid


def loads(s, default=None):
    if s is None or s == "":
        return default
    try:
        return json.loads(s)
    except (TypeError, json.JSONDecodeError):
        return default


def reset_all() -> None:
    """Demo helper: wipe the database (not the demo files)."""
    with tx() as c:
        for t in ("clients", "files", "messages", "documents", "approvals", "llm_calls",
                  "forecasts", "snapshots", "audit_log"):
            c.execute(f"DELETE FROM {t}")
            c.execute("DELETE FROM sqlite_sequence WHERE name = ?", (t,))
