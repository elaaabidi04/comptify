"""Applicable incentives and funding options: a rule base with sources, validated by the accountant.

Rules here are simplified from the course "Lean Business et Faisabilité Financière" (A. Soussi, nov. 2026)
and public program pages. Programs change every year: every item says "à vérifier".
"""
from __future__ import annotations

SOURCE_COURSE = "Cours « Lean Business et Faisabilité Financière », module Financement (nov. 2026)"
SOURCE_STARTUP = "Startup Act (loi 2018-20) — startup.gov.tn"
SOURCE_INVEST = "Loi de l'investissement 2016-71 — Fonds Tunisien d'Investissement"


def check(assumptions: dict, results: dict) -> list[dict]:
    a, r = assumptions, results
    gap = max(0.0, r["gap"])
    total_cost = r["total_need"]
    items = [
        {"name": "Déclaration d'investissement APII / APIA", "type": "obligation", "applies": True,
         "detail": "Déclaration gratuite à effectuer avant le démarrage.", "source": SOURCE_COURSE},
        {"name": "Primes de la loi de l'investissement (FTI)", "type": "incitation", "applies": total_cost < 15_000_000,
         "detail": "Primes possibles (développement régional, compétitivité, développement durable) et prise en charge "
                   "de la part patronale CNSS des nouveaux recrutements, sous conditions.", "source": SOURCE_INVEST},
        {"name": "Label Startup Act", "type": "incitation", "applies": bool(a.get("label_startup")),
         "detail": "Si le projet est innovant et obtient le label : avantages fiscaux et sociaux, accès au Flywheel, "
                   "garantie SOTUGAR, compte en devises. Le prévisionnel peut comparer « avec / sans label ».",
         "source": SOURCE_STARTUP},
        {"name": "Prêt BFPME", "type": "financement", "applies": gap > 0,
         "detail": "Lignes de financement PME, y compris crédits participatifs selon la loi de finances en vigueur.",
         "source": SOURCE_COURSE},
        {"name": "Prêt d'honneur à taux 0 (Réseau Entreprendre, Initiative Tunisie)", "type": "financement",
         "applies": gap > 0, "detail": "10 000 à 30 000 TND, renforce les fonds propres avant un prêt bancaire.",
         "source": SOURCE_COURSE},
        {"name": "AIR — Flywheel (Smart Capital)", "type": "financement", "applies": bool(a.get("label_startup")),
         "detail": "30 000 TND pour un prototype ou une preuve de concept (60 % subvention, 40 % avance remboursable).",
         "source": SOURCE_COURSE},
        {"name": "SICAR régionales", "type": "financement", "applies": gap > 20_000,
         "detail": "Prise de participation dans des projets innovants ou régionaux.", "source": SOURCE_COURSE},
    ]
    for it in items:
        it["status"] = "à vérifier par le comptable"
    return items


FORMALITIES = [
    {"step": "Déclaration d'investissement APII / APIA", "who": "cabinet"},
    {"step": "Rédaction des statuts", "who": "avocat"},
    {"step": "Enregistrement de l'acte de constitution", "who": "cabinet"},
    {"step": "Immatriculation au RNE", "who": "cabinet"},
    {"step": "Identification fiscale (matricule fiscal)", "who": "cabinet"},
    {"step": "Affiliation CNSS (employeur)", "who": "cabinet"},
    {"step": "Enregistrement du bail (1 % du loyer annuel)", "who": "cabinet"},
]


# ---- statut du label Startup Act et tâches propres aux startups -------------------------------
import re as _re

_EN_COURS = _re.compile(r"(?i)(candidature|demande|dossier) (au|du|de|pour le) label|en cours de labell?isation|"
                        r"label (est )?en cours|nous avons postulé|بصدد الحصول على (علامة|لابل)")
_NON = _re.compile(r"(?i)\b(pas|non) (encore )?labell?is|sans label|pas de label|غير حاصلة")
_OUI = _re.compile(r"(?i)labell?is[ée]e?s?\b|label (startup )?(act )?(obtenu|accordé)|obtenu le label|titulaire du label|"
                   r"حاصلة على (علامة|لابل)|متحصلة على (علامة|لابل)")
_INNOV = _re.compile(r"(?i)innovan|innovation|brevet|intelligence artificielle|\bIA\b|\bIoT\b|capteurs?|application mobile|"
                     r"plateforme|SaaS|logiciel|algorithme|startup|ابتكار|منصة|تطبيق|ناشئة")
STATUS_LABELS = {"labellisee": "Labellisée Startup Act", "en_cours": "Candidature au label en cours",
                 "non": "Non labellisée"}


def detect_label(text: str) -> dict:
    """Lit dans l'e-mail du client si la startup est labellisée. Règles locales, sans IA."""
    t = text or ""
    if _EN_COURS.search(t):
        status = "en_cours"
    elif _NON.search(t):
        status = "non"
    elif _OUI.search(t):
        status = "labellisee"
    else:
        status = "non"
    return {"label_status": status, "innovative": bool(_INNOV.search(t)), "said_in_email": bool(
        _EN_COURS.search(t) or _NON.search(t) or _OUI.search(t))}


def label_comparison(a: dict) -> dict:
    """Mêmes hypothèses, avec et sans label : ce que le label change (calcul Python)."""
    from copy import deepcopy
    from finance import engine
    out = {}
    for key, flag in (("sans", False), ("avec", True)):
        na = deepcopy(a)
        na["label_startup"] = flag
        r = engine.compute(na)
        years = min(3, len(r["pnl"]))
        out[key] = {"is_3ans": sum(r["pnl"][y]["tax"] for y in range(years)),
                    "net_3ans": sum(r["pnl"][y]["net"] for y in range(years)),
                    "tresorerie_fin": r["plan"][r["horizon"] - 1]["closing"],
                    "first_negative": r["first_negative_label"] if r["first_negative_month"] else "aucun"}
    return out


def startup_tasks(a: dict, r: dict) -> list[dict]:
    """Ce que le cabinet doit faire pour CETTE startup, selon son statut de label."""
    status = a.get("label_status") or ("labellisee" if a.get("label_startup") else "non")
    innov = a.get("innovative", False)
    tasks = []
    if status == "labellisee":
        tasks += [
            {"task": "Appliquer l'exonération d'impôt sur les sociétés dans le prévisionnel", "who": "agent", "done": True},
            {"task": "Demander la prise en charge par l'État des cotisations sociales (patronales et salariales)",
             "who": "cabinet", "done": False},
            {"task": "Préparer le dossier AIR – Flywheel (prototype / preuve de concept, 30 000 TND)", "who": "cabinet", "done": False},
            {"task": "Ouvrir le compte spécial en devises prévu par le Startup Act", "who": "client + banque", "done": False},
            {"task": "Suivre la date de fin du label et ses conditions de maintien (rapport annuel)", "who": "cabinet", "done": False},
            {"task": "Bourse Startup / congé pour création des fondateurs : vérifier l'éligibilité", "who": "cabinet", "done": False},
        ]
    elif status == "en_cours":
        tasks += [
            {"task": "Présenter le prévisionnel AVEC et SANS label (l'exonération n'est pas acquise)", "who": "agent", "done": True},
            {"task": "Version banque : retenir le scénario SANS label tant que la décision n'est pas rendue", "who": "comptable",
             "done": False},
            {"task": "Suivre la candidature et mettre à jour le prévisionnel dès la décision", "who": "cabinet", "done": False},
        ]
    elif innov:
        tasks += [
            {"task": "Projet innovant non labellisé : proposer la candidature au label Startup Act", "who": "comptable",
             "done": False},
            {"task": "Pièces à réunir : pitch du projet, preuve du caractère innovant, CV des fondateurs, prévisionnel",
             "who": "client", "done": False},
            {"task": "Comparer le prévisionnel avec et sans label (tableau ci-dessous)", "who": "agent", "done": True},
        ]
    else:
        tasks += [{"task": "Projet classique : orienter vers les primes de la loi 2016-71 et le BFPME", "who": "cabinet",
                   "done": False}]
    tasks.append({"task": "Déclaration d'investissement APII avant le démarrage", "who": "cabinet", "done": False})
    for t in tasks:
        t["source"] = SOURCE_STARTUP if "label" in t["task"].lower() or "startup" in t["task"].lower() else SOURCE_COURSE
    return tasks
