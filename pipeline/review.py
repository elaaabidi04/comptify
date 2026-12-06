"""The accountant reviews the agent's proposals item by item, then the dossier and the draft e-mail are rebuilt.

Each proposal (missing document, document to replace, anomaly, duplicate) gets a list of choices; the agent's
suggestion is the default. Nothing changes until the accountant applies; every decision is logged.
"""
from __future__ import annotations

import json

from ai import offline
from checks import checklist as clm
from core import audit, db
from core.db import loads
from pipeline import agent

ASK, ACCEPT, EXCLUDE, SKIP, CONFIRM, KEEP, FIX = "ask", "accept", "exclude", "skip", "confirm", "keep", "fix"
LABELS = {ASK: "📨 Demander au client", ACCEPT: "✅ Accepter tel quel", EXCLUDE: "🚫 Ne pas utiliser",
          SKIP: "🚫 Ne pas demander", CONFIRM: "✅ Confirmer l'écart", KEEP: "↩️ Pas un doublon : garder",
          FIX: "✏️ Corriger moi-même"}


def _anomaly_request(d: dict) -> str:
    reason = "; ".join(d.get("reasons") or []) or "document à corriger"
    return f"une version corrigée de « {d['filename']} » ({reason})"


def proposals(file: dict) -> list[dict]:
    """One entry per thing the accountant can decide, with the agent's suggestion first."""
    cl = loads(file["checklist_json"], {})
    docs = {d["id"]: d for d in agent.get_docs(file["id"])}
    items = []
    for key, label in zip(cl.get("missing", []), cl.get("missing_labels", [])):
        items.append({"id": f"miss:{key}", "group": "Pièce manquante", "title": label.capitalize(),
                      "why": "Exigée pour ce type de dossier et absente des pièces reçues.", "doc_id": None,
                      "choices": [ASK, SKIP], "suggested": ASK,
                      "request": clm.request_items({"missing_labels": [label], "to_replace": []})[0]})
    for t in cl.get("to_replace", []):
        d = docs.get(t["id"])
        if not d:
            continue
        choices = {"ILLISIBLE": [ASK, EXCLUDE], "INCOHERENT": [ASK, FIX, ACCEPT, EXCLUDE]}.get(t["status"], [ASK, ACCEPT, EXCLUDE])
        items.append({"id": f"doc:{d['id']}", "group": "Pièce à remplacer", "title": d["filename"],
                      "why": t["reason"] or t["status"], "doc_id": d["id"], "choices": choices, "suggested": ASK,
                      "request": clm.REQUEST_TEXT[t["status"]].format(name=d["filename"],
                                                                     reason=(t["reason"] or "").split(";")[-1].strip())})
    for f in cl.get("flagged", []):
        d = next((x for x in docs.values() if x["filename"] == f["filename"] and not x["replaced_by"]), None)
        if not d:
            continue
        injected = any("instructions" in r.lower() for r in f["reasons"])
        items.append({"id": f"anom:{d['id']}", "group": "Anomalie", "title": d["filename"],
                      "why": "; ".join(f["reasons"]), "doc_id": d["id"],
                      "choices": [EXCLUDE, ACCEPT, ASK] if injected else [ASK, FIX, ACCEPT, EXCLUDE],
                      "suggested": EXCLUDE if injected else ASK, "request": _anomaly_request(d)})
    for name in cl.get("ignored_duplicates", []):
        d = next((x for x in docs.values() if x["filename"] == name and x["status"] == "DOUBLON"), None)
        if not d:
            continue
        items.append({"id": f"dup:{d['id']}", "group": "Doublon", "title": d["filename"],
                      "why": "; ".join(d["reasons"]), "doc_id": d["id"], "choices": [CONFIRM, KEEP], "suggested": CONFIRM})
    return items


def plan(file: dict, items: list[dict], choices: dict[str, str]) -> dict:
    """What would change if the accountant applied these choices (nothing is written)."""
    requests, doc_changes, waived, waived_labels = [], [], [], []
    for it in items:
        c = choices.get(it["id"], it["suggested"])
        if c == ASK:
            requests.append(it["request"])
        elif c == SKIP:
            waived.append(it["id"].split(":", 1)[1])
            waived_labels.append(it["title"])
        elif c == ACCEPT:
            doc_changes.append((it["doc_id"], it["title"], "OK", "accepté par vous"))
        elif c == EXCLUDE:
            doc_changes.append((it["doc_id"], it["title"], "ECARTE", "écarté par vous, non utilisé"))
        elif c == KEEP:
            doc_changes.append((it["doc_id"], it["title"], "OK", "gardé : ce n'est pas un doublon"))
    current = db.q1("SELECT * FROM messages WHERE file_id = ? AND kind = 'missing_doc_request' AND status = 'pending_approval' "
                    "ORDER BY id DESC LIMIT 1", (file["id"],))
    old_items = loads(current["meta_json"], {}).get("items", []) if current else []
    client = agent.client_of(file)
    preview = offline.draft_email("missing_documents", requests, "fr", client["display_name"]) if requests else None
    return {"requests": requests, "old_requests": old_items, "doc_changes": doc_changes, "waived": waived,
            "waived_labels": waived_labels,
            "preview": preview, "next": "request" if requests else "continue"}


def apply(file_id: int, items: list[dict], choices: dict[str, str], approver: str) -> dict:
    file = agent.get_file(file_id)
    p = plan(file, items, choices)
    log = []
    for it in items:
        c = choices.get(it["id"], it["suggested"])
        audit.log("5_validation", "decision_comptable", f"{it['group']} · {it['title']} → {LABELS[c]}"
                  + (" (suggestion de l'agent)" if c == it["suggested"] else " (différent de la suggestion)"),
                  file_id=file_id, actor=approver)
        log.append(f"{it['title']} → {LABELS[c]}")
    for doc_id, name, status, note in p["doc_changes"]:
        d = db.q1("SELECT reasons_json FROM documents WHERE id = ?", (doc_id,))
        reasons = loads(d["reasons_json"], [])
        reasons = [f"{note.capitalize()} malgré : {r}" for r in reasons] or [note.capitalize()]
        db.ex("UPDATE documents SET status = ?, reasons_json = ? WHERE id = ?",
              (status, json.dumps(reasons, ensure_ascii=False), doc_id))
    cl = loads(file["checklist_json"], {})
    cl["waived"] = sorted(set(cl.get("waived", [])) | set(p["waived"]))
    agent.set_file(file_id, checklist_json=json.dumps(cl, ensure_ascii=False))
    agent._act_build_checklist(agent.get_file(file_id))
    file = agent.get_file(file_id)
    if p["requests"]:
        mid = agent._draft(file, "missing_doc_request", "missing_documents", p["requests"],
                           {"nb_items": len(p["requests"])}, meta={"items": p["requests"], "requested_by": approver})
        agent.set_file(file_id, stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
        outcome = f"Nouveau brouillon #{mid} : {len(p['requests'])} élément(s) demandé(s) au client"
        trace = []
    else:
        db.ex("UPDATE messages SET status = 'superseded' WHERE file_id = ? AND kind = 'missing_doc_request' "
              "AND status = 'pending_approval'", (file_id,))
        agent.set_file(file_id, stage="checklist_ready", status="RECU")
        trace = agent.run(file_id)
        outcome = "Rien à demander au client : l'agent a repris le dossier (" + \
                  ", ".join(t["action"] for t in trace) + ")"
    audit.log("5_validation", "choix_appliques", outcome, file_id=file_id, actor=approver)
    return {"log": log, "outcome": outcome, "trace": trace, "plan": p}


def correct_document(doc_id: int, new_fields: dict, approver: str) -> dict:
    """The accountant fixes what the agent read (a wrong total, a missing mention…): the checks are run again."""
    from checks.documents import check_document, status_from
    from core import config
    from privacy import masker
    d = db.q1("SELECT * FROM documents WHERE id = ?", (doc_id,))
    fields = loads(d["fields_json"], {})
    before_status = d["status"]
    changes = []
    for k, v in new_fields.items():
        if k == "lines":
            if v != fields.get("lines"):
                changes.append("lignes du document")
                fields["lines"] = v
            continue
        old = masker.unmask(str(fields.get(k) or ""))
        if str(v or "") != old:
            names = {"supplier": "Fournisseur", "supplier_tax_id": "Matricule fiscal", "doc_number": "Numéro", "date": "Date",
                     "validity_date": "Validité", "fodec": "FODEC", "timbre": "Timbre", "total_ttc": "Total TTC"}
            changes.append(f"{names.get(k, k)} : {old or '(vide)'} → {v}")
            fields[k] = masker.mask(str(v), save=True)[0] if k in ("supplier", "supplier_tax_id", "client") else v
    settings = db.get_settings()
    checks = check_document(fields, settings, config.today_from(settings))
    status, reasons = status_from(checks, True, False)
    if changes:
        reasons = [f"Corrigé par vous : {'; '.join(changes)}"] + reasons
    db.ex("UPDATE documents SET fields_json = ?, status = ?, reasons_json = ?, checks_json = ? WHERE id = ?",
          (json.dumps(fields, ensure_ascii=False), status, json.dumps(reasons, ensure_ascii=False),
           json.dumps(checks, ensure_ascii=False), doc_id))
    audit.log("3_verification", "correction_comptable",
              f"{d['filename']} corrigé ({'; '.join(changes) or 'aucun changement'}) → contrôles relancés : {before_status} → {status}",
              file_id=d["file_id"], actor=approver)
    file = agent.get_file(d["file_id"])
    stage = file["stage"]
    agent._act_build_checklist(file)
    agent.set_file(d["file_id"], stage=stage)
    return {"status": status, "changes": changes, "reasons": reasons}


def agent_fix(d: dict) -> dict:
    """Values the agent itself computed for the failed checks (one-click correction)."""
    import re
    from decimal import Decimal
    from ingestion.normalize import parse_amount
    fix = {}
    for c in d["checks"]:
        if c["passed"]:
            continue
        if c["check"] == "total_ttc":
            m = re.search(r"=\s*([\d\s\u202f]+,\d{3})\s*;\s*TTC lu", c["detail"] or "")
            if m:
                fix["total_ttc"] = m.group(1).strip()
        if c["check"] == "calcul_lignes":
            lines = []
            for ln in d["fields"].get("lines") or []:
                q, u = parse_amount(ln.get("qty")), parse_amount(ln.get("unit_price"))
                ln = dict(ln)
                if q is not None and u is not None and abs(q * u - (parse_amount(ln.get("amount_ht")) or 0)) > Decimal("0.01"):
                    ln["amount_ht"] = f"{q * u:,.3f}".replace(",", " ").replace(".", ",")
                lines.append(ln)
            fix["lines"] = lines
    return fix
