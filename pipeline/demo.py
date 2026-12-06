"""Demo helpers: (re)load the fictitious data and process inbox emails."""
from __future__ import annotations

import json
import shutil
from pathlib import Path
import subprocess
import sys

from core import audit, config, db
from pipeline import agent
from privacy import vault


def ensure_demo_data():
    if not (config.DEMO_DIR / "clients.json").exists():
        subprocess.run([sys.executable, str(config.ROOT / "scripts" / "generate_demo_data.py")], check=True)


def reset_demo():
    db.init_db()
    db.reset_all()
    vault.reset()
    db.set_setting("simulated_today", "")
    for d in (config.STORAGE_DIR, config.OUTBOX_DIR):
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True, exist_ok=True)
    ensure_demo_data()
    records = json.loads((config.DEMO_DIR / "clients.json").read_text(encoding="utf-8"))
    agent.register_clients(records)
    audit.log("demo", "initialisation", f"{len(records)} clients fictifs chargés", actor="démo")


def inbox() -> list[dict]:
    ensure_demo_data()
    out = []
    processed = {json.loads(m["meta_json"] or "{}").get("email_id")
                 for m in db.q("SELECT meta_json FROM messages WHERE direction = 'in'")}
    for p in sorted(config.INBOX_DIR.glob("*.json")):
        e = json.loads(p.read_text(encoding="utf-8"))
        e["processed"] = e["id"] in processed
        out.append(e)
    return out


def process(email_id: str, approve_plan: bool = False) -> tuple[int, list[dict]]:
    """approve_plan=True accepts the agent's plan as proposed (tests and evaluation only)."""
    e = next(x for x in inbox() if x["id"] == email_id)
    file_id = agent.receive_email(e, config.DEMO_DIR / "documents")
    trace = agent.run(file_id)
    if approve_plan and agent.get_file(file_id)["stage"] == "awaiting_plan":
        from pipeline import plan
        f = agent.get_file(file_id)
        trace += plan.approve(file_id, "test", f["request_type"], {})
    return file_id, trace


def process_manual(client: dict, subject: str, body: str, files: list[tuple[str, bytes]]) -> tuple[int, list[dict]]:
    """A file uploaded by the accountant from the dashboard (to try your own fictitious PDFs)."""
    import re
    import time
    agent.register_clients([client])
    db.set_setting("simulated_today", "")   # a file you upload yourself arrives today, not in the demo's "month 3"
    stamp = time.strftime("%Y%m%d%H%M%S")
    folder = config.DATA_DIR / "manual" / stamp
    folder.mkdir(parents=True, exist_ok=True)
    names = []
    for name, content in sorted(files, key=lambda f: f[0].lower()):   # keeps x.pdf before x_copie.pdf
        safe = re.sub(r"[^\w.\- ]", "_", Path(name).name) or "document.pdf"
        (folder / safe).write_bytes(content)
        names.append(safe)
    email = {"id": f"M{stamp}", "from": client["email"], "subject": subject or "Envoi de documents",
             "received_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "body": body, "attachments": names}
    file_id = agent.receive_email(email, folder)
    trace = agent.run(file_id)
    return file_id, trace
