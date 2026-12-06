"""Human validation (rule 02). Nothing leaves the firm without an approval tied to the exact draft version."""
from __future__ import annotations

import hashlib
import json
import shutil

from core import audit, config, db
from core.db import loads
from pipeline import agent
from privacy import masker


class ApprovalRequired(Exception):
    pass


def draft_hash(msg: dict) -> str:
    return hashlib.sha256((msg["subject"] + "\n" + msg["masked_body"] + "\n" + msg["attachments_json"]).encode()).hexdigest()


def pending(file_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM messages WHERE status = 'pending_approval'" + (" AND file_id = ?" if file_id else "") + " ORDER BY id"
    return db.q(sql, (file_id,) if file_id else ())


def approve(message_id: int, approver: str, edited_subject: str | None = None, edited_body: str | None = None,
            note: str = "") -> dict:
    msg = db.q1("SELECT * FROM messages WHERE id = ?", (message_id,))
    if not msg or msg["status"] != "pending_approval":
        raise ValueError("Ce brouillon n'est plus en attente de validation")
    if edited_body is not None and (edited_body != masker.unmask(msg["masked_body"]) or
                                    (edited_subject or msg["subject"]) != masker.unmask(msg["subject"])):
        # the accountant edited the text: re-mask locally, store a new version
        new_body, _ = masker.mask(edited_body)
        new_subject, _ = masker.mask(edited_subject or masker.unmask(msg["subject"]))
        db.ex("UPDATE messages SET status = 'superseded' WHERE id = ?", (message_id,))
        message_id = db.ex(
            "INSERT INTO messages(file_id, direction, kind, subject, masked_body, language, status, version, attachments_json, meta_json, created_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (msg["file_id"], "out", msg["kind"], new_subject, new_body, msg["language"], "pending_approval",
             msg["version"] + 1, msg["attachments_json"], msg["meta_json"], db.now()))
        db.ex("INSERT INTO approvals(message_id, file_id, decision, approver, note, draft_hash, created_at) VALUES (?,?,?,?,?,?,?)",
              (msg["id"], msg["file_id"], "modified", approver, note, draft_hash(msg), db.now()))
        audit.log("5_validation", "modification", f"Brouillon #{msg['id']} modifié par le comptable → version #{message_id}",
                  file_id=msg["file_id"], actor=approver)
        msg = db.q1("SELECT * FROM messages WHERE id = ?", (message_id,))
    db.ex("INSERT INTO approvals(message_id, file_id, decision, approver, note, draft_hash, created_at) VALUES (?,?,?,?,?,?,?)",
          (message_id, msg["file_id"], "approved", approver, note, draft_hash(msg), db.now()))
    db.ex("UPDATE messages SET status = 'approved' WHERE id = ?", (message_id,))
    audit.log("5_validation", "approbation", f"Brouillon #{message_id} approuvé", file_id=msg["file_id"], actor=approver)
    return execute_send(message_id, actor=approver)


def execute_send(message_id: int, actor: str = "agent") -> dict:
    """The only function that sends. It re-verifies the approval itself."""
    msg = db.q1("SELECT * FROM messages WHERE id = ?", (message_id,))
    if msg is None:
        raise ValueError("Message introuvable")
    if msg["status"] == "sent":
        audit.log("6_envoi", "envoi_refuse", f"Message #{message_id} déjà envoyé (anti-doublon)", file_id=msg["file_id"], actor=actor)
        raise ApprovalRequired("Déjà envoyé : envoi en double bloqué")
    appr = db.q1("SELECT * FROM approvals WHERE message_id = ? AND decision = 'approved' ORDER BY id DESC LIMIT 1", (message_id,))
    if not appr or appr["draft_hash"] != draft_hash(msg):
        audit.log("6_envoi", "envoi_refuse", f"Tentative d'envoi du message #{message_id} sans validation : REFUSÉ",
                  file_id=msg["file_id"], actor=actor)
        raise ApprovalRequired("Aucune validation du comptable pour cette version exacte du brouillon")

    settings = db.get_settings()
    file = agent.get_file(msg["file_id"])
    client = agent.client_of(file)
    subject = masker.unmask(msg["subject"])
    body = masker.unmask(msg["masked_body"]) + "\n" + settings["firm_signature"]
    out_dir = config.OUTBOX_DIR / f"{message_id:04d}"
    out_dir.mkdir(parents=True, exist_ok=True)
    attachments = loads(msg["attachments_json"], [])
    for a in attachments:
        try:
            shutil.copy(a, out_dir)
        except OSError:
            pass
    (out_dir / "email.txt").write_text(
        f"À : {client['email']}\nObjet : {subject}\nPièces jointes : {', '.join(a.split('/')[-1].split(chr(92))[-1] for a in attachments) or '—'}\n\n{body}\n",
        encoding="utf-8")
    db.ex("UPDATE messages SET status = 'sent' WHERE id = ?", (message_id,))
    audit.log("6_envoi", "envoi", f"Message #{message_id} envoyé à {client['token']} (noms réels restaurés localement)",
              file_id=msg["file_id"], actor=actor)

    kind = msg["kind"]
    if kind in ("missing_doc_request",):
        agent.set_file(file["id"], status="EN_ATTENTE_DOCUMENTS", stage="waiting_documents",
                       reminders=(file["reminders"] or 0) + 1)
    elif kind == "monthly_request":
        snap_needed = "aucun document" not in msg["masked_body"]
        agent.set_file(file["id"], status="EN_ATTENTE_DOCUMENTS" if snap_needed else "TERMINE",
                       stage="waiting_documents" if snap_needed else "done")
    elif kind == "forecast_cover":
        version = loads(msg["meta_json"], {}).get("forecast_version")
        db.ex("UPDATE forecasts SET approved = 1 WHERE client_id = ? AND version = ?", (file["client_id"], version))
        agent.set_file(file["id"], status="SUIVI_STARTUP", stage="done")
        audit.log("6_envoi", "suivi_active", f"Prévisionnel v{version} approuvé : le client passe en suivi mensuel",
                  file_id=file["id"], actor=actor)
    elif kind == "reply":
        agent.set_file(file["id"], status="TERMINE", stage="done")
    elif kind == "advice":
        pass
    return {"sent": True, "message_id": message_id, "outbox": str(out_dir)}


def reject(message_id: int, approver: str, reason: str, note: str = "") -> None:
    msg = db.q1("SELECT * FROM messages WHERE id = ?", (message_id,))
    db.ex("UPDATE messages SET status = 'rejected' WHERE id = ?", (message_id,))
    db.ex("INSERT INTO approvals(message_id, file_id, decision, approver, note, draft_hash, created_at) VALUES (?,?,?,?,?,?,?)",
          (message_id, msg["file_id"], "rejected", approver, f"{reason} — {note}", draft_hash(msg), db.now()))
    agent.set_file(msg["file_id"], stage="needs_review", status="EN_ATTENTE_VALIDATION")
    audit.log("5_validation", "rejet", f"Brouillon #{message_id} rejeté : {reason}", file_id=msg["file_id"], actor=approver)


def ask_client(file_id: int, approver: str, items: list[str], note: str = "") -> int:
    file = agent.get_file(file_id)
    all_items = list(items) + ([note] if note else [])
    mid = agent._draft(file, "missing_doc_request", "missing_documents", all_items, {"nb_items": len(all_items)},
                       meta={"items": all_items, "requested_by": approver})
    agent.set_file(file_id, stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
    audit.log("5_validation", "demande_au_client", f"Le comptable demande {len(all_items)} élément(s) au client",
              file_id=file_id, actor=approver)
    return mid


def draft_advice(file_id: int, approver: str, points: list[str]) -> int:
    file = agent.get_file(file_id)
    mid = agent._draft(file, "advice", "advice", points, {"nb": len(points)}, meta={"requested_by": approver})
    audit.log("5_validation", "conseil_redige", "Brouillon de conseil préparé à la demande du comptable",
              file_id=file_id, actor=approver)
    return mid


def outgoing_payloads(file_id: int | None = None) -> list[dict]:
    sql = "SELECT * FROM llm_calls" + (" WHERE file_id = ?" if file_id else "") + " ORDER BY id DESC"
    rows = db.q(sql, (file_id,) if file_id else ())
    for r in rows:
        r["payload"] = json.loads(r["payload_masked"]) if r["payload_masked"] else {}
    return rows
