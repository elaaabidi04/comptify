"""Hash-chained audit log: every agent or accountant action, with time, input reference and result.

Each row stores the hash of the previous row, so any later edit breaks the chain.
Never log document contents, raw OCR text, unmasked prompts or the token map.
"""
from __future__ import annotations

import hashlib
import json

from core import db

GENESIS = "0" * 64


def _row_hash(prev_hash: str, row: dict) -> str:
    payload = json.dumps({k: row.get(k) for k in (
        "ts", "file_id", "step", "action", "input_ref", "result", "model", "prompt_version", "actor")},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256((prev_hash + payload).encode("utf-8")).hexdigest()


def log(step: str, action: str, result: str = "", file_id: int | None = None, input_ref: str = "",
        actor: str = "agent", model: str = "", prompt_version: str = "") -> None:
    with db.tx() as c:
        last = c.execute("SELECT hash FROM audit_log ORDER BY id DESC LIMIT 1").fetchone()
        prev = last["hash"] if last else GENESIS
        row = {"ts": db.now(), "file_id": file_id, "step": step, "action": action,
               "input_ref": input_ref, "result": str(result)[:500], "model": model,
               "prompt_version": prompt_version, "actor": actor}
        h = _row_hash(prev, row)
        c.execute(
            "INSERT INTO audit_log(ts, file_id, step, action, input_ref, result, model, prompt_version, actor, prev_hash, hash)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (row["ts"], file_id, step, action, input_ref, row["result"], model, prompt_version, actor, prev, h))


def verify_chain() -> tuple[bool, int | None]:
    """Returns (ok, first_broken_row_id)."""
    prev = GENESIS
    for r in db.q("SELECT * FROM audit_log ORDER BY id"):
        if r["prev_hash"] != prev or _row_hash(prev, r) != r["hash"]:
            return False, r["id"]
        prev = r["hash"]
    return True, None


def entries(file_id: int | None = None) -> list[dict]:
    if file_id is None:
        return db.q("SELECT * FROM audit_log ORDER BY id")
    return db.q("SELECT * FROM audit_log WHERE file_id = ? ORDER BY id", (file_id,))
