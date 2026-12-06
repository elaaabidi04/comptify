"""The agent: Python owns the workflow and the checks; the LLM chooses the next action from a closed list.

AI proposes. Python verifies. The accountant decides. The system records.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from ai import llm
from checks import checklist as checklist_mod
from checks.documents import check_document, duplicate_of, status_from
from core import audit, config, db
from core.db import loads
from finance import engine, incentives
from followup import monthly
from ingestion.normalize import parse_amount, parse_date
from ingestion.reader import detect_language, read_text, sha256
from privacy import masker
from pipeline import plan as plan_mod
from workflow import deliverables, report

# ---- file statuses shown to the accountant (F8) -----------------------------------------
STATUS_LABELS = {"RECU": "Reçu", "EN_ATTENTE_DOCUMENTS": "En attente de documents",
                 "EN_ATTENTE_VALIDATION": "En attente de validation", "TERMINE": "Terminé",
                 "SUIVI_STARTUP": "Suivi startup", "REJETE": "Rejeté"}
REQUEST_LABELS = {"creation_file": "Dossier de création (prévisionnel)", "monthly_documents": "Suivi mensuel startup",
                  "invoice_batch": "Factures à saisir", "document_submission": "Envoi de documents",
                  "question": "Question", "other_human_review": "À examiner"}

# ---- the closed list of actions the LLM may choose from, per stage -----------------------
ALLOWED_ACTIONS = {"classify_request", "extract_documents", "propose_plan", "run_checks", "build_checklist",
                   "request_missing_documents", "compute_forecast", "compare_actual_vs_forecast", "export_csv",
                   "draft_client_reply", "submit_for_approval", "flag_for_review"}


def allowed_for(file: dict) -> list[str]:
    stage = file["stage"]
    rtype = file["request_type"]
    cl = loads(file["checklist_json"], {})
    if stage == "received":
        return ["classify_request"]
    if stage == "classified":
        return ["extract_documents"]
    if stage == "extracted":
        if loads(file.get("plan_json") or "{}", {}).get("status") != "approved":
            return ["propose_plan"]          # the accountant approves the plan before any processing
        return ["run_checks"]
    if stage == "checked":
        return ["build_checklist"]
    if stage == "checklist_ready":
        if rtype == "monthly_documents":
            return ["compare_actual_vs_forecast", "flag_for_review"] if plan_mod.is_on(file, "compare") else ["flag_for_review"]
        if rtype in ("question", "other_human_review"):
            return ["flag_for_review"]
        if not cl.get("complete"):
            return ["request_missing_documents", "flag_for_review"] if plan_mod.is_on(file, "request") else ["flag_for_review"]
        if rtype == "creation_file":
            return ["compute_forecast", "flag_for_review"] if plan_mod.is_on(file, "forecast") else ["flag_for_review"]
        if rtype == "invoice_batch":
            return ["export_csv", "flag_for_review"] if plan_mod.is_on(file, "export") else ["flag_for_review"]
        return ["flag_for_review"]
    if stage in ("forecast_ready", "followup_ready", "export_ready"):
        return ["draft_client_reply"]
    if stage == "reply_drafted":
        return ["submit_for_approval"]
    return []   # awaiting_approval, waiting_documents, done, needs_review: the agent stops


# ---- helpers ----------------------------------------------------------------------------

def get_file(file_id: int) -> dict:
    return db.q1("SELECT * FROM files WHERE id = ?", (file_id,))


def get_docs(file_id: int | None = None, client_id: int | None = None) -> list[dict]:
    if file_id is not None:
        rows = db.q("SELECT * FROM documents WHERE file_id = ? ORDER BY id", (file_id,))
    else:
        rows = db.q("SELECT * FROM documents WHERE client_id = ? ORDER BY id", (client_id,))
    for r in rows:
        r["fields"] = loads(r["fields_json"], {})
        r["reasons"] = loads(r["reasons_json"], [])
        r["checks"] = loads(r["checks_json"], [])
    return rows


def set_file(file_id: int, **kw):
    kw["updated_at"] = db.now()
    sets = ", ".join(f"{k} = ?" for k in kw)
    db.ex(f"UPDATE files SET {sets} WHERE id = ?", (*kw.values(), file_id))


def client_of(file: dict) -> dict:
    return db.q1("SELECT * FROM clients WHERE id = ?", (file["client_id"],))


def latest_forecast(client_id: int, approved_only: bool = False) -> dict | None:
    sql = "SELECT * FROM forecasts WHERE client_id = ?" + (" AND approved = 1" if approved_only else "") + " ORDER BY version DESC LIMIT 1"
    f = db.q1(sql, (client_id,))
    if f:
        f["assumptions"] = loads(f["assumptions_json"], {})
        f["results"] = loads(f["results_json"], {})
        f["diff"] = loads(f["diff_json"], [])
    return f


# ---- clients (the firm's records) --------------------------------------------------------

def register_clients(records: list[dict]) -> None:
    for c in records:
        masker.register_client_identity(c)
        token, _ = masker.mask(c["name"])
        if not db.q1("SELECT id FROM clients WHERE email = ?", (c["email"],)):
            db.ex("INSERT INTO clients(token, kind, display_name, display_name_ar, company, email, language, created_at) "
                  "VALUES (?,?,?,?,?,?,?,?)", (token, c.get("kind", "normal"), c["name"], c.get("name_ar"), c.get("company"),
                                               c["email"], c.get("language", "fr"), db.now()))
        elif c.get("company"):
            db.ex("UPDATE clients SET company = ? WHERE email = ? AND (company IS NULL OR company = '')", (c["company"], c["email"]))


# ---- step 1: receive ---------------------------------------------------------------------

def receive_email(email: dict, attachments_dir: Path) -> int:
    client = db.q1("SELECT * FROM clients WHERE email = ?", (email["from"],))
    if not client:
        raise ValueError("Expéditeur inconnu : à rattacher manuellement à un client du cabinet")
    if email.get("simulated_today"):
        settings = db.get_settings()
        settings_val = email["simulated_today"]
        db.set_setting("simulated_today", settings_val)
        audit.log("demo", "date_simulee", f"Date simulée : {settings_val}", actor="démo")
    masked_body, dets = masker.mask(email["body"])
    masked_subject, _ = masker.mask(email.get("subject", ""))
    language = detect_language(email["body"])

    open_file = db.q1("SELECT * FROM files WHERE client_id = ? AND status = 'EN_ATTENTE_DOCUMENTS' ORDER BY id DESC LIMIT 1",
                      (client["id"],))
    if open_file:
        file_id = open_file["id"]
        set_file(file_id, status="RECU", stage="classified")
        audit.log("1_demande", "reception_reponse_client",
                  f"Réponse du client rattachée au dossier #{file_id} ({len(email.get('attachments', []))} pièce(s))",
                  file_id=file_id, input_ref=email.get("id", ""))
    else:
        from pipeline import priority
        pr = priority.score(email)
        file_id = db.ex("INSERT INTO files(client_id, status, stage, priority, created_at, updated_at, period) "
                        "VALUES (?,?,?,?,?,?,?)", (client["id"], "RECU", "received", pr["rank"], db.now(), db.now(), email.get("period")))
        audit.log("1_demande", "priorite", f"Priorité {pr['level']} ({pr['score']} pts) : " + " ; ".join(pr["reasons"]),
                  file_id=file_id)
        audit.log("1_demande", "reception_email", f"Nouveau dossier #{file_id} ({len(email.get('attachments', []))} pièce(s))",
                  file_id=file_id, input_ref=email.get("id", ""))
    db.ex("INSERT INTO messages(file_id, direction, kind, subject, masked_body, language, status, attachments_json, meta_json, created_at)"
          " VALUES (?,?,?,?,?,?,?,?,?,?)",
          (file_id, "in", "client_email", masked_subject, masked_body, language, "received",
           json.dumps(email.get("attachments", [])), json.dumps({"email_id": email.get("id"), "received_at": email.get("received_at")}),
           db.now()))
    audit.log("2_protection", "masquage", f"{len(dets)} donnée(s) sensible(s) masquée(s) : "
              + ", ".join(sorted({d['kind'] for d in dets})), file_id=file_id)

    dest = config.STORAGE_DIR / str(file_id)
    dest.mkdir(parents=True, exist_ok=True)
    for name in email.get("attachments", []):
        src = attachments_dir / name
        target = dest / name
        if src.exists():
            shutil.copy(src, target)
            digest = sha256(target)
        else:
            digest = ""
        db.ex("INSERT INTO documents(file_id, client_id, filename, path, sha256, status, created_at) VALUES (?,?,?,?,?,?,?)",
              (file_id, client["id"], name, str(target), digest, "NOUVEAU", db.now()))
    return file_id


# ---- actions ------------------------------------------------------------------------------

def _act_classify_request(file: dict) -> str:
    msg = db.q1("SELECT * FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1", (file["id"],))
    docs = get_docs(file["id"])
    att_masked = [masker.mask(d["filename"], save=False)[0] for d in docs]
    result, used = llm.classify_request(file["id"], msg["masked_body"], att_masked, msg["language"])
    rtype = result["request_type"]
    if rtype == "document_submission" and file["request_type"]:
        rtype = file["request_type"]
    intake = {k: v for k, v in (result.get("intake") or {}).items() if v}
    period = intake.get("period") or file.get("period")
    set_file(file["id"], request_type=rtype, intake_json=json.dumps(intake, ensure_ascii=False),
             summary=result.get("need_summary", ""), stage="classified", period=period)
    if rtype == "creation_file":
        db.ex("UPDATE clients SET kind = 'startup' WHERE id = ?", (file["client_id"],))
    return f"Type : {REQUEST_LABELS.get(rtype, rtype)} ({used}) ; {len(intake)} information(s) comprise(s)"


def _act_extract_documents(file: dict) -> str:
    settings = db.get_settings()
    n_ok, n_bad = 0, 0
    for d in get_docs(file["id"]):
        if d["status"] != "NOUVEAU":
            continue
        rd = read_text(Path(d["path"]), int(settings.get("min_text_chars", 40)))
        if not rd["readable"]:
            db.ex("UPDATE documents SET status = 'ILLISIBLE', doc_type = 'autre', reasons_json = ? WHERE id = ?",
                  (json.dumps([rd["reason"]], ensure_ascii=False), d["id"]))
            audit.log("3_verification", "lecture_document", f"{d['filename']} : illisible ({rd['chars']} caractères)",
                      file_id=file["id"], input_ref=f"doc#{d['id']}")
            n_bad += 1
            continue
        masked, _ = masker.mask(rd["text"])
        lang = detect_language(rd["text"])
        fields, used = llm.extract_document(file["id"], masked, lang, None)
        company = (client_of(file).get("company") or "").strip().lower()
        if fields.get("doc_type") == "facture" and company and company in masker.unmask(fields.get("supplier") or "").lower():
            fields["doc_type"] = "facture_vente"          # issued BY the client: a sales invoice
        db.ex("UPDATE documents SET fields_json = ?, doc_type = ?, language = ?, status = 'EXTRAIT' WHERE id = ?",
              (json.dumps(fields, ensure_ascii=False), fields["doc_type"], lang, d["id"]))
        audit.log("3_verification", "extraction", f"{d['filename']} : {fields['doc_type']} ({lang}, {rd['method']}, {used})",
                  file_id=file["id"], input_ref=f"doc#{d['id']}",
                  model=config.LLM_MODEL if used == "openai" else "règles locales",
                  prompt_version=config.PROMPT_VERSIONS["extract_document"])
        n_ok += 1
    set_file(file["id"], stage="extracted")
    return f"{n_ok} document(s) extrait(s), {n_bad} illisible(s)"


def _act_propose_plan(file: dict) -> str:
    p = plan_mod.build(file, get_docs(file["id"]))
    set_file(file["id"], plan_json=json.dumps(p, ensure_ascii=False), stage="awaiting_plan", status="EN_ATTENTE_VALIDATION")
    return (f"Plan proposé : {plan_mod.TYPE_LABELS.get(p['request_type'])} · {len(p['steps'])} traitement(s) · "
            f"{len(p['documents'])} pièce(s). En attente de votre accord avant tout traitement.")


def _act_run_checks(file: dict) -> str:
    settings = db.get_settings()
    today = config.today_from(settings)
    all_client_docs = get_docs(client_id=file["client_id"])
    new_docs = [d for d in all_client_docs if d["file_id"] == file["id"] and d["status"] == "EXTRAIT"]
    summary = {}
    for d in new_docs:
        checks = check_document(d["fields"], settings, today)
        others = [o for o in all_client_docs if o["id"] < d["id"] and o["status"] not in ("ILLISIBLE", "NOUVEAU")
                  and not o.get("replaced_by")]
        dup = duplicate_of(d["fields"], d["sha256"], others)
        if dup:
            checks.append({"check": "doublon", "passed": False, "status_if_fail": "DOUBLON",
                           "detail": f"Doublon de « {dup['filename']} » (même fournisseur, même numéro)"})
        status, reasons = status_from(checks, True, bool(dup))
        db.ex("UPDATE documents SET status = ?, reasons_json = ?, checks_json = ? WHERE id = ?",
              (status, json.dumps(reasons, ensure_ascii=False), json.dumps(checks, ensure_ascii=False), d["id"]))
        d["status"] = status
        summary[status] = summary.get(status, 0) + 1
        audit.log("3_verification", "controles", f"{d['filename']} : {status}" + (f" — {reasons[0]}" if reasons else ""),
                  file_id=file["id"], input_ref=f"doc#{d['id']}")
    _link_replacements(file)
    set_file(file["id"], stage="checked")
    return ", ".join(f"{v} {k}" for k, v in summary.items()) or "aucun nouveau document"


def _link_replacements(file: dict):
    """When the client sends a corrected / updated / clean document, mark the old one as replaced."""
    docs = get_docs(file["id"])
    bad = [d for d in docs if d["status"] in ("INCOHERENT", "EXPIRE", "ANOMALIE", "ILLISIBLE") and not d["replaced_by"]]
    used = set()
    for b in bad:
        for n in docs:
            if n["id"] <= b["id"] or n["status"] != "OK" or n["id"] in used:
                continue
            same_supplier = b["fields"].get("supplier") and b["fields"].get("supplier") == n["fields"].get("supplier")
            same_kind = b["doc_type"] == n["doc_type"]
            if b["status"] in ("INCOHERENT", "EXPIRE", "ANOMALIE") and same_supplier and same_kind:
                db.ex("UPDATE documents SET replaced_by = ? WHERE id = ?", (n["id"], b["id"]))
                used.add(n["id"])
                audit.log("3_verification", "remplacement", f"{b['filename']} remplacé par {n['filename']}", file_id=file["id"])
                break
    for b in [d for d in bad if d["status"] == "ILLISIBLE"]:
        cands = [n for n in docs if n["id"] > b["id"] and n["status"] == "OK" and n["id"] not in used
                 and n["doc_type"] in ("devis", "proforma", "facture")
                 and not any(o["id"] < n["id"] and o["fields"].get("supplier") == n["fields"].get("supplier")
                             and o["fields"].get("doc_number") == n["fields"].get("doc_number") for o in docs)]
        if cands and any(c["filename"].lower().find("net") >= 0 or c["filename"].lower().find("copie") >= 0 for c in cands):
            n = next(c for c in cands if "net" in c["filename"].lower() or "copie" in c["filename"].lower())
            db.ex("UPDATE documents SET replaced_by = ? WHERE id = ?", (n["id"], b["id"]))
            used.add(n["id"])
            audit.log("3_verification", "remplacement", f"{b['filename']} remplacé par la copie nette {n['filename']}",
                      file_id=file["id"])


def _act_build_checklist(file: dict) -> str:
    settings = db.get_settings()
    docs = get_docs(file["id"])
    cl = checklist_mod.build(file["request_type"], docs, settings)
    waived = loads(file["checklist_json"], {}).get("waived", [])      # missing items the accountant chose not to ask for
    if waived:
        keep = [(m, lbl) for m, lbl in zip(cl["missing"], cl["missing_labels"]) if m not in waived]
        cl["missing"], cl["missing_labels"] = [m for m, _ in keep], [lbl for _, lbl in keep]
        cl["waived"] = waived
        cl["complete"] = not cl["missing"] and not cl["to_replace"]
    set_file(file["id"], checklist_json=json.dumps(cl, ensure_ascii=False), stage="checklist_ready")
    if cl["flagged"]:
        for f in cl["flagged"]:
            audit.log("3_verification", "anomalie_signalee", f"{f['filename']} : {f['reasons'][0] if f['reasons'] else ''}",
                      file_id=file["id"])
    return ("Dossier complet" if cl["complete"] else
            f"Manquant : {', '.join(cl['missing_labels']) or '—'} ; à remplacer : {len(cl['to_replace'])}")


def _draft(file: dict, kind: str, purpose: str, items: list[str], facts: dict, attachments: list[str] | None = None,
           meta: dict | None = None) -> int:
    client = client_of(file)
    lang = db.q1("SELECT language FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1",
                 (file["id"],))
    lang = (lang or {}).get("language") or client.get("language") or "fr"
    lang = lang if lang in ("fr", "ar", "en") else "fr"
    if lang == "ar":
        items = [checklist_mod.to_arabic(i) for i in items]
    masked_items = [masker.mask(i, save=False)[0] for i in items]
    client_token = client["token"]
    if lang == "ar" and client.get("display_name_ar"):
        client_token = masker.mask(client["display_name_ar"])[0]
    draft, used = llm.draft_email(file["id"], purpose, masked_items, lang, client_token, facts)
    # supersede older pending drafts of the same kind
    db.ex("UPDATE messages SET status = 'superseded' WHERE file_id = ? AND kind = ? AND status = 'pending_approval'",
          (file["id"], kind))
    mid = db.ex("INSERT INTO messages(file_id, direction, kind, subject, masked_body, language, status, attachments_json, meta_json, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?)",
                (file["id"], "out", kind, draft["subject"], draft["body"], lang, "pending_approval",
                 json.dumps(attachments or []), json.dumps(meta or {}, ensure_ascii=False), db.now()))
    audit.log("4_preparation", f"brouillon_{kind}", f"Brouillon #{mid} ({lang}, {used}) en attente de validation",
              file_id=file["id"], model=config.LLM_MODEL if used == "openai" else "règles locales",
              prompt_version=config.PROMPT_VERSIONS["draft_email"])
    return mid


def _act_request_missing_documents(file: dict) -> str:
    cl = loads(file["checklist_json"], {})
    items = checklist_mod.request_items(cl)
    if not items:
        set_file(file["id"], stage="needs_review")
        return "Rien à demander"
    mid = _draft(file, "missing_doc_request", "missing_documents", items, {"nb_items": len(items)},
                 meta={"items": items})
    set_file(file["id"], stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
    return f"Demande de {len(items)} pièce(s) préparée (brouillon #{mid})"


def build_assumptions(file: dict) -> dict:
    settings = db.get_settings()
    intake = loads(file["intake_json"], {})
    a = engine.default_assumptions(intake, settings)
    docs = [d for d in get_docs(file["id"]) if d["status"] in ("OK", "ANOMALIE") and not d["replaced_by"]]
    invs = []
    for d in docs:
        f = d["fields"]
        if f.get("doc_type") in ("devis", "proforma", "facture"):
            for ln in f.get("lines", []):
                amt = parse_amount(ln.get("amount_ht"))
                if amt is None:
                    continue
                cat = engine.classify_line(ln.get("label", ""))
                invs.append({"label": ln.get("label", ""), "amount_ht": float(amt),
                             "vat_rate": int(parse_amount(ln.get("vat_rate")) or 19), "category": cat,
                             "source": d["filename"], "include": True})
        elif f.get("doc_type") == "bail":
            lease = f.get("lease") or {}
            rent = parse_amount(lease.get("monthly_rent_ht"))
            dep = parse_amount(lease.get("deposit"))
            if rent is not None:
                a["monthly_rent_ht"] = float(rent)
                a["sources"]["rent"] = d["filename"]
            if dep is not None:
                a["deposit"] = float(dep)
                a["sources"]["deposit"] = d["filename"]
            sd = parse_date(lease.get("start_date"))
            if sd and not intake.get("start_date"):
                a["start_date"] = sd.replace(day=1).isoformat()
        elif f.get("doc_type") == "releve_bancaire" and not a["budget"]:
            cl = parse_amount((f.get("bank") or {}).get("closing_balance"))
            if cl:
                a["budget"] = float(cl)
                a["sources"]["budget"] = d["filename"]
    a["investments"] = invs
    a["sources"].setdefault("staff", "e-mail du client")
    # Startup : le client dit-il qu'il est labellisé Startup Act ? (texte masqué, règles locales)
    emails = " ".join(m["masked_body"] or "" for m in db.q(
        "SELECT masked_body FROM messages WHERE file_id = ? AND direction = 'in'", (file["id"],)))
    lab = incentives.detect_label(emails)
    a["label_status"], a["innovative"] = lab["label_status"], lab["innovative"]
    a["label_startup"] = lab["label_status"] == "labellisee"
    if lab["said_in_email"]:
        a["sources"]["label_startup"] = "e-mail du client"
    return a


def save_forecast(file: dict, a: dict, actor: str = "agent") -> dict:
    r = engine.compute(a)
    prev = latest_forecast(file["client_id"])
    version = (prev["version"] + 1) if prev else 1
    d = engine.diff(prev["assumptions"], prev["results"], a, r) if prev else []
    db.ex("INSERT INTO forecasts(client_id, file_id, version, assumptions_json, results_json, diff_json, created_at) VALUES (?,?,?,?,?,?,?)",
          (file["client_id"], file["id"], version, json.dumps(a, ensure_ascii=False), json.dumps(r, ensure_ascii=False, default=float),
           json.dumps(d, ensure_ascii=False), db.now()))
    audit.log("4_preparation", "calcul_previsionnel",
              f"Version {version} : besoin {r['total_need']:,.0f} TND, écart {r['gap']:,.0f} TND, ".replace(",", " ")
              + (f"trésorerie négative au mois {r['first_negative_month']}" if r["first_negative_month"] else "trésorerie positive"),
              file_id=file["id"], actor=actor, model="moteur Python")
    return {"version": version, "results": r, "diff": d}


def _act_compute_forecast(file: dict) -> str:
    a = build_assumptions(file)
    out = save_forecast(file, a)
    set_file(file["id"], stage="forecast_ready")
    return f"Prévisionnel v{out['version']} calculé ({len(out['results']['flags'])} point(s) d'attention)"


def _act_compare_actual_vs_forecast(file: dict) -> str:
    fc = latest_forecast(file["client_id"], approved_only=True) or latest_forecast(file["client_id"])
    if not fc:
        set_file(file["id"], stage="needs_review")
        return "Aucun prévisionnel pour ce client : à examiner"
    docs = [d for d in get_docs(file["id"]) if d["status"] in ("OK", "ANOMALIE")]
    bank = next((d["fields"] for d in docs if d["doc_type"] == "releve_bancaire"), None)
    types = {d["doc_type"] for d in docs}
    period = file.get("period") or ""
    if not period and bank:
        dt = parse_date(((bank.get("bank") or {}).get("ops") or [{}])[0].get("date"))
        period = f"{dt.year}-{dt.month:02d}" if dt else ""
    an = monthly.analyse(bank, types, period, fc["assumptions"], fc["results"])
    if "error" in an:
        set_file(file["id"], stage="needs_review")
        return an["error"]
    db.ex("INSERT INTO snapshots(client_id, file_id, period, actuals_json, confidence, alerts_json, created_at) VALUES (?,?,?,?,?,?,?)",
          (file["client_id"], file["id"], period, json.dumps(an, ensure_ascii=False, default=float), an["confidence"],
           json.dumps(an["alerts"], ensure_ascii=False), db.now()))
    for al in an["alerts"]:
        audit.log("5_suivi", "alerte", al["text"], file_id=file["id"], model="moteur Python")
    set_file(file["id"], stage="followup_ready", period=period)
    return f"Réel vs prévisionnel {an['month_label']} : {len(an['alerts'])} alerte(s), confiance {an['confidence']}"


def _act_export_csv(file: dict) -> str:
    settings = db.get_settings()
    docs = [d for d in get_docs(file["id"]) if d["doc_type"] in ("facture", "facture_vente") and d["status"] != "ILLISIBLE"]
    path = config.STORAGE_DIR / str(file["id"]) / "export_saisie.csv"
    report.csv_export(path, [d for d in docs if d["status"] != "DOUBLON"], settings["csv_columns"], masker.unmask)
    delivs = deliverables.build_bookkeeping(config.STORAGE_DIR / str(file["id"]) / "documents", client_of(file)["display_name"],
                                            settings["firm_name"], get_docs(file["id"]), settings["journal_accounts"], masker.unmask)
    set_file(file["id"], stage="export_ready", checklist_json=json.dumps(
        {**loads(file["checklist_json"], {}), "deliverables": delivs}, ensure_ascii=False))
    return f"Export CSV prêt ({len([d for d in docs if d['status'] != 'DOUBLON'])} facture(s), doublons exclus)"


def generate_forecast_draft(file: dict) -> int:
    fc = latest_forecast(file["client_id"])
    a, r = fc["assumptions"], fc["results"]
    client = client_of(file)
    settings = db.get_settings()
    pdf = config.STORAGE_DIR / str(file["id"]) / f"previsionnel_v{fc['version']}.pdf"
    inc = incentives.check(a, r)
    unconfirmed = [x["Règle"] for x in settings.get("rules_meta", []) if x.get("Statut") != "Confirmé"
                   and x.get("Utilisée pour") == "Prévisionnel"]
    report.forecast_pdf(pdf, client["display_name"], settings["firm_name"], fc["version"], a, r, inc, unconfirmed)
    items = [f"Besoin total de démarrage : {r['total_need']:,.0f} TND".replace(",", " "),
             f"Ressources prévues : {r['resources']:,.0f} TND".replace(",", " ")]
    if r["gap"] > 0:
        items.append(f"Montant restant à financer : {r['gap']:,.0f} TND".replace(",", " "))
    items.append(f"Seuil de rentabilité : environ {r['breakeven_units_month']:,.0f} produits par mois".replace(",", " "))
    if r["first_negative_month"]:
        items.append(f"Attention : trésorerie négative à partir de {r['first_negative_label']}")
    else:
        items.append("Trésorerie positive sur toute la période")
    items.append("Le détail (plan de financement, amortissements, plan de trésorerie) figure dans le PDF joint")
    audit.log("4_preparation", "pdf_previsionnel", f"{pdf.name} généré localement", file_id=file["id"])
    csv_path = report.forecast_csv(pdf.with_name(f"previsionnel_v{fc['version']}_comptable.csv"), client["display_name"],
                                   fc["version"], a, r)
    emails = " ".join(m["masked_body"] or "" for m in db.q("SELECT masked_body FROM messages WHERE file_id = ? AND direction = 'in'",
                                                            (file["id"],)))
    wants_bilan = "bilan" in emails.lower() or "bilan" in (plan_mod.get(file).get("instructions") or "").lower()
    delivs = deliverables.build_forecast(config.STORAGE_DIR / str(file["id"]) / "documents", client["display_name"],
                                         settings["firm_name"], fc["version"], a, r, str(pdf), str(csv_path), wants_bilan)
    audit.log("4_preparation", "documents", f"{len(delivs)} documents préparés (PDF pour le client, CSV pour le cabinet)"
              + (" ; bilan prévisionnel demandé par le client" if wants_bilan else ""), file_id=file["id"])
    return _draft(file, "forecast_cover", "forecast_cover", items, {"version": fc["version"]},
                  attachments=[d["pdf"] for d in delivs if d["send"]],
                  meta={"forecast_version": fc["version"], "csv": str(csv_path), "deliverables": delivs})


def _act_draft_client_reply(file: dict) -> str:
    rtype = file["request_type"]
    if rtype == "creation_file":
        mid = generate_forecast_draft(file)
    elif rtype == "invoice_batch":
        docs = get_docs(file["id"])
        lang = (db.q1("SELECT language FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1",
                      (file["id"],)) or {}).get("language", "fr")
        ar = lang == "ar"
        kinds = ({"facture": "فاتورة شراء", "facture_vente": "فاتورة بيع", "releve_bancaire": "كشف الحساب"} if ar else
                 {"facture": "facture", "facture_vente": "facture de vente", "releve_bancaire": "relevé bancaire"})
        states = ({"OK": "سُجّلت", "DOUBLON": "مكرّرة، لم تُسجَّل", "INCOHERENT": "المجاميع غير متطابقة، نرجو إرسال نسخة مصحّحة",
                   "ILLISIBLE": "غير مقروءة، نرجو إرسال نسخة واضحة", "ANOMALIE": "سُجّلت، مع ملاحظة للتثبّت",
                   "ECARTE": "لم تُعتمد"} if ar else
                  {"OK": "enregistrée", "DOUBLON": "doublon, non enregistrée",
                   "INCOHERENT": "totaux incohérents, merci d'envoyer une facture corrigée",
                   "ILLISIBLE": "illisible, merci d'envoyer une copie nette", "ANOMALIE": "enregistrée, une mention est à vérifier",
                   "ECARTE": "écartée"})
        items = []
        for d in docs:
            f = d["fields"]
            name = f"{kinds.get(d['doc_type'], d['doc_type'] or 'document')} {f.get('doc_number') or d['filename']}" + \
                   (f" ({f.get('supplier')})" if f.get("supplier") else "")
            items.append(f"{name} : " + states.get(d["status"], d["status"]))
        delivs = loads(file["checklist_json"], {}).get("deliverables", [])
        mid = _draft(file, "reply", "invoices_received", items, {"nb": len(items)},
                     attachments=[d["pdf"] for d in delivs if d["send"]],
                     meta={"csv": next((d["csv"] for d in delivs if d["key"] == "journal"),
                                       str(config.STORAGE_DIR / str(file['id']) / 'export_saisie.csv')), "deliverables": delivs})
    elif rtype == "monthly_documents":
        snap = db.q1("SELECT * FROM snapshots WHERE file_id = ? ORDER BY id DESC LIMIT 1", (file["id"],))
        an = loads(snap["actuals_json"], {}) if snap else {}
        items = []
        lang = (db.q1("SELECT language FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1",
                      (file["id"],)) or {}).get("language", "fr")
        if an.get("confidence") != "Élevée":
            items.append({"ar": f"فواتير الشراء والبيع لشهر {an.get('month_label', '')}",
                          "en": f"your purchase and sales invoices for {an.get('month_label', '')}"}.get(
                lang, f"les factures d'achat et de vente du mois {an.get('month_label', '')}"))
        mid = _draft(file, "monthly_request", "monthly_request", items or ["aucun document supplémentaire"],
                     {"period": an.get("month_label")})
    else:
        set_file(file["id"], stage="needs_review")
        return "Réponse à rédiger par le comptable"
    set_file(file["id"], stage="reply_drafted")
    return f"Brouillon #{mid} préparé"


def _act_submit_for_approval(file: dict) -> str:
    set_file(file["id"], stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
    return "Soumis au comptable : rien ne part sans sa validation"


def _act_flag_for_review(file: dict) -> str:
    set_file(file["id"], stage="needs_review", status="EN_ATTENTE_VALIDATION")
    return "Signalé au comptable pour examen"


ACTIONS = {
    "classify_request": ("2_comprehension", _act_classify_request),
    "extract_documents": ("3_verification", _act_extract_documents),
    "propose_plan": ("2_comprehension", _act_propose_plan),
    "run_checks": ("3_verification", _act_run_checks),
    "build_checklist": ("3_verification", _act_build_checklist),
    "request_missing_documents": ("3_verification", _act_request_missing_documents),
    "compute_forecast": ("4_preparation", _act_compute_forecast),
    "compare_actual_vs_forecast": ("4_preparation", _act_compare_actual_vs_forecast),
    "export_csv": ("4_preparation", _act_export_csv),
    "draft_client_reply": ("4_preparation", _act_draft_client_reply),
    "submit_for_approval": ("5_validation", _act_submit_for_approval),
    "flag_for_review": ("5_validation", _act_flag_for_review),
}


def _state_summary(file: dict) -> dict:
    docs = get_docs(file["id"])
    counts: dict[str, int] = {}
    for d in docs:
        counts[d["status"]] = counts.get(d["status"], 0) + 1
    cl = loads(file["checklist_json"], {})
    return {"stage": file["stage"], "request_type": file["request_type"], "documents_by_status": counts,
            "missing": cl.get("missing", []), "to_replace": len(cl.get("to_replace", [])),
            "complete": cl.get("complete"), "has_forecast": bool(latest_forecast(file["client_id"]))}


def run(file_id: int, max_steps: int = 15) -> list[dict]:
    """Run the agent until it needs a human (approval) or the client (documents)."""
    trace = []
    for _ in range(max_steps):
        file = get_file(file_id)
        allowed = allowed_for(file)
        if not allowed:
            break
        choice, used = llm.choose_next_action(file_id, _state_summary(file), allowed)
        action = choice.get("action")
        if action not in ALLOWED_ACTIONS or action not in allowed:
            audit.log("agent", "action_refusee", f"Action proposée « {action} » non autorisée à l'étape {file['stage']} ; "
                      f"remplacée par « {allowed[0]} »", file_id=file_id)
            action, choice["reason"] = allowed[0], "Action par défaut (proposition refusée)"
        step, fn = ACTIONS[action]
        try:
            result = fn(file)
        except Exception as e:  # never break the agent: flag it
            set_file(file_id, stage="needs_review", status="EN_ATTENTE_VALIDATION")
            audit.log(step, action, f"ERREUR : {type(e).__name__}: {e} — dossier signalé au comptable", file_id=file_id)
            trace.append({"action": action, "reason": choice.get("reason"), "result": f"Erreur : {e}"})
            break
        audit.log(step, action, result, file_id=file_id, actor="agent",
                  model=config.LLM_MODEL if used == "openai" else "règles locales",
                  prompt_version=config.PROMPT_VERSIONS["choose_next_action"])
        trace.append({"action": action, "reason": choice.get("reason"), "result": result})
    return trace


def steps_status(file: dict) -> list[dict]:
    """The 6 steps of the brief + loop, for the file stepper."""
    logs = audit.entries(file["id"])

    def ts(prefix):
        rows = [r for r in logs if r["step"].startswith(prefix)]
        return rows[-1]["ts"][11:16] if rows else ""

    stage, status = file["stage"], file["status"]
    sent = db.q1("SELECT COUNT(*) AS n FROM messages WHERE file_id = ? AND status = 'sent'", (file["id"],))["n"]
    waiting_docs = status == "EN_ATTENTE_DOCUMENTS"
    return [
        {"n": 1, "name": "Demande reçue", "done": True, "time": ts("1_")},
        {"n": 2, "name": "Compréhension", "done": bool(file["request_type"]), "time": ts("2_")},
        {"n": 3, "name": "Vérification des pièces" + (" (boucle : pièces demandées)" if waiting_docs else ""),
         "done": stage not in ("received", "classified", "extracted", "checked"), "time": ts("3_")},
        {"n": 4, "name": "Préparation de la réponse", "done": stage in ("reply_drafted", "awaiting_approval", "done")
         or status in ("TERMINE", "SUIVI_STARTUP"), "time": ts("4_")},
        {"n": 5, "name": "Validation du comptable", "done": sent > 0 and not waiting_docs or status in ("TERMINE", "SUIVI_STARTUP"),
         "current": status == "EN_ATTENTE_VALIDATION", "time": ts("5_valid")},
        {"n": 6, "name": "Envoi et suivi du dossier", "done": status in ("TERMINE", "SUIVI_STARTUP"), "time": ts("6_")},
    ]
