"""Processing plan: before any check or calculation, the agent says WHAT it will do and WHY, the accountant approves
or corrects it (request type, treatments, free instructions). The plan depends on the e-mail and on each document type.
"""
from __future__ import annotations

import json
import re

from core import audit, db
from core.db import loads
from privacy import masker

DOC_TYPE_FR = {"devis": "Devis", "facture": "Facture d'achat", "facture_vente": "Facture de vente", "proforma": "Facture pro forma", "releve_bancaire": "Relevé bancaire",
               "bail": "Contrat de bail", "autre": "Autre document", None: "Illisible / inconnu"}

# one specification per request type: goal, treatments (id, label, optional), expected output, e-mail cues
SPECS = {
    "creation_file": {
        "goal": "Préparer l'étude prévisionnelle d'un projet de création",
        "steps": [("check_docs", "Contrôler chaque devis et facture : mentions, calculs, taux de TVA, FODEC, timbre, validité", False),
                  ("request", "Demander au client les pièces manquantes ou à corriger", True),
                  ("forecast", "Calculer le prévisionnel dès que le dossier est complet : financement, BFR, trésorerie, seuil, résultat", True),
                  ("reply", "Préparer l'e-mail au client avec le prévisionnel en PDF (envoyé seulement après votre validation)", False)],
        "output": "Prévisionnel en PDF + e-mail au client",
        "cues": r"prévisionnel|previsionnel|étude|business plan|créer|création|ouvrir|lancer|démarrage|prêt|bfpme|banque",
    },
    "monthly_documents": {
        "goal": "Suivi mensuel d'une startup : réel du mois face au prévisionnel",
        "steps": [("check_docs", "Lire le relevé du mois et les factures reçues", False),
                  ("compare", "Comparer le réel au prévisionnel, projeter la fin d'année, niveau de confiance", True),
                  ("request", "Demander au client les pièces du mois qui manquent", True),
                  ("reply", "Préparer le point mensuel pour le client (après votre validation)", False)],
        "output": "Point mensuel réel vs prévisionnel + alertes",
        "cues": r"relevé|releve|كشف الحساب|mois|mensuel|statement",
    },
    "invoice_batch": {
        "goal": "Saisie comptable du mois : achats, ventes, banque",
        "steps": [("check_docs", "Contrôler chaque facture : mentions, calculs, TVA, timbre", False),
                  ("dedupe", "Écarter les doublons (même fournisseur, même numéro)", False),
                  ("export", "Passer les écritures (achats, ventes, banque), la balance, la pré-déclaration TVA et le "
                             "rapprochement bancaire ; CSV au format de votre logiciel", True),
                  ("request", "Demander au client les factures illisibles ou incohérentes", True),
                  ("reply", "Préparer l'accusé de réception au client (après votre validation)", False)],
        "output": "Journaux, balance, pré-déclaration TVA, rapprochement (PDF + CSV) + e-mail au client",
        "cues": r"factures?|invoices?|فواتير|saisie|achat",
    },
    "document_submission": {
        "goal": "Réception de pièces envoyées par le client",
        "steps": [("check_docs", "Lire et contrôler chaque pièce", False),
                  ("request", "Demander ce qui manque ou est illisible", True),
                  ("reply", "Préparer l'accusé de réception (après votre validation)", False)],
        "output": "Pièces contrôlées et classées au dossier",
        "cues": r"ci-joint|ci joint|voici|مرفق",
    },
    "question": {
        "goal": "Question du client",
        "steps": [("check_docs", "Lire les éventuelles pièces jointes", False),
                  ("review", "Vous signaler la question : la réponse est rédigée par vous", False)],
        "output": "Dossier signalé pour votre réponse",
        "cues": r"\?",
    },
    "other_human_review": {
        "goal": "Demande non reconnue",
        "steps": [("check_docs", "Lire les éventuelles pièces jointes", False),
                  ("review", "Vous signaler le dossier pour décision", False)],
        "output": "Dossier signalé pour votre décision",
        "cues": r"$^",
    },
}
TYPE_LABELS = {"creation_file": "Dossier de création (prévisionnel)", "monthly_documents": "Suivi mensuel startup",
               "invoice_batch": "Factures à saisir", "document_submission": "Envoi de documents",
               "question": "Question", "other_human_review": "À examiner"}

# what each document is used for, depending on the request
ROLES = {
    "creation_file": {"devis": "Investissement à financer : montants HT, TVA avancée, catégorie d'amortissement",
                      "proforma": "Investissement à financer : montants HT, TVA avancée, catégorie d'amortissement",
                      "facture": "Investissement déjà engagé : contrôlé puis repris dans le plan de financement",
                      "releve_bancaire": "Preuve de l'apport du client (solde du compte)",
                      "bail": "Loyer mensuel et dépôt de garantie du local"},
    "monthly_documents": {"releve_bancaire": "Mouvements réels du mois : classés puis comparés au prévisionnel",
                          "facture": "Charge réelle du mois", "devis": "Hors suivi mensuel : à examiner"},
    "invoice_batch": {"facture": "Facture d'achat : journal des achats, TVA déductible",
                      "facture_vente": "Facture de vente émise par le client : journal des ventes, TVA collectée",
                      "proforma": "Pas une facture définitive : non saisie", "devis": "Pas une facture : non saisie",
                      "releve_bancaire": "Journal de banque et rapprochement avec les factures"},
}
DEFAULT_ROLE = "Pièce jointe : contrôlée et classée au dossier"


def _email(file: dict) -> str:
    m = db.q1("SELECT masked_body FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id DESC LIMIT 1", (file["id"],))
    return masker.unmask(m["masked_body"]) if m else ""


def build(file: dict, docs: list[dict], rtype: str | None = None) -> dict:
    """The agent's proposal (or the plan for another request type chosen by the accountant)."""
    suggested = file["request_type"] or "other_human_review"
    rtype = rtype or suggested
    spec = SPECS.get(rtype, SPECS["other_human_review"])
    body = _email(file)
    why = []
    cues = sorted({m.group(0).lower() for m in re.finditer(SPECS.get(suggested, spec)["cues"], body, re.I)})[:6]
    if cues:
        why.append("L'e-mail parle de : " + ", ".join(f"« {c} »" for c in cues))
    counts = {}
    for d in docs:
        counts[DOC_TYPE_FR.get(d["doc_type"], d["doc_type"])] = counts.get(DOC_TYPE_FR.get(d["doc_type"], d["doc_type"]), 0) + 1
    if counts:
        why.append("Pièces jointes : " + ", ".join(f"{n} {k.lower()}" for k, n in counts.items()))
    intake = loads(file["intake_json"], {})
    if intake:
        why.append(f"{len(intake)} information(s) chiffrée(s) comprise(s) dans l'e-mail (budget, prix, volume…)")
    roles = ROLES.get(rtype, {})
    return {
        "suggested_type": suggested, "request_type": rtype, "goal": spec["goal"], "why": why, "output": spec["output"],
        "documents": [{"filename": d["filename"], "doc_type": d["doc_type"],
                       "role": roles.get(d["doc_type"], DEFAULT_ROLE) if d["status"] != "ILLISIBLE"
                       else "Illisible : une copie nette sera demandée"} for d in docs],
        "steps": [{"id": sid, "label": label, "optional": opt, "on": True} for sid, label, opt in spec["steps"]],
        "instructions": "", "status": "proposed",
    }


def get(file: dict) -> dict:
    return loads(file.get("plan_json") or "{}", {})


def is_on(file: dict, step_id: str) -> bool:
    p = get(file)
    s = next((x for x in p.get("steps", []) if x["id"] == step_id), None)
    return True if s is None else bool(s["on"])


def approve(file_id: int, approver: str, rtype: str, steps_on: dict[str, bool], instructions: str = "") -> list[dict]:
    from pipeline import agent
    file = agent.get_file(file_id)
    docs = agent.get_docs(file_id)
    proposed = get(file)
    p = build(file, docs, rtype)
    for s in p["steps"]:
        s["on"] = bool(steps_on.get(s["id"], True)) if s["optional"] else True
    p.update(status="approved", approved_by=approver, instructions=instructions.strip(),
             suggested_type=proposed.get("suggested_type", file["request_type"]))
    changes = []
    if rtype != p["suggested_type"]:
        changes.append(f"type changé : {TYPE_LABELS.get(p['suggested_type'])} → {TYPE_LABELS.get(rtype)}")
    changes += [f"« {s['label'][:60]}… » désactivé" for s in p["steps"] if not s["on"]]
    if p["instructions"]:
        changes.append(f"instructions : {p['instructions']}")
    p["changes"] = changes
    agent.set_file(file_id, plan_json=json.dumps(p, ensure_ascii=False), request_type=rtype, stage="extracted", status="RECU")
    if rtype == "creation_file":
        db.ex("UPDATE clients SET kind = 'startup' WHERE id = ?", (file["client_id"],))
    audit.log("2_comprehension", "plan_approuve",
              "Plan approuvé tel que proposé" if not changes else "Plan corrigé par le comptable : " + " ; ".join(changes),
              file_id=file_id, actor=approver)
    return agent.run(file_id)
