"""Monthly follow-up: actual (from whatever documents arrived) vs the approved prévisionnel."""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import date

from finance import engine
from ingestion.normalize import parse_amount

RULES = [
    ("encaissements", r"vir(ement)? re[çc]u|versement client|encaissement|remise ch[eè]que|vente"),
    ("loyer", r"loyer"),
    ("salaires", r"salaire|paie"),
    ("fournisseurs", r"fact|fournisseur|achat"),
    ("marketing", r"publicit|facebook|instagram|google ads|marketing"),
    ("energie_telecom", r"steg|sonede|ooredoo|orange|tunisie telecom|internet|electricit"),
    ("pret", r"[ée]ch[ée]ance|pr[eê]t|emprunt"),
    ("impots_cnss", r"cnss|imp[oô]t|tva|retenue|recette des finances"),
    ("apport", r"apport|versement esp[eè]ces|augmentation de capital"),
]
LABELS = {"encaissements": "Encaissements clients", "loyer": "Loyer", "salaires": "Salaires",
          "fournisseurs": "Fournisseurs", "marketing": "Marketing", "energie_telecom": "Énergie / télécom",
          "pret": "Remboursement de prêt", "impots_cnss": "Impôts / CNSS", "apport": "Apports",
          "a_identifier": "À identifier"}


def categorize(label: str) -> str:
    low = (label or "").lower()
    for cat, pat in RULES:
        if re.search(pat, low):
            return cat
    return "a_identifier"


def month_index(start_date: str, period: str) -> int:
    s = date.fromisoformat(start_date)
    y, m = map(int, period.split("-"))
    return (y - s.year) * 12 + (m - s.month) + 1


def confidence(doc_types: set[str]) -> tuple[str, str]:
    has_bank = "releve_bancaire" in doc_types
    has_inv = "facture" in doc_types
    if has_bank and has_inv:
        return "Élevée", "relevé bancaire et factures du mois reçus"
    if has_bank:
        return "Faible", "basé sur le relevé bancaire uniquement, factures du mois manquantes"
    if has_inv:
        return "Faible", "factures reçues mais relevé bancaire manquant"
    return "Aucune", "aucun document du mois"


def analyse(bank_fields: dict | None, doc_types: set[str], period: str, assumptions: dict, results: dict) -> dict:
    m = month_index(assumptions["start_date"], period)
    plan = results["plan"]
    if m < 1 or m > len(plan):
        return {"error": f"Le mois {period} est hors de l'horizon du prévisionnel."}
    fc = plan[m - 1]
    cats: dict[str, float] = {}
    lines = []
    if bank_fields:
        for op in (bank_fields.get("bank") or {}).get("ops", []):
            cat = categorize(op.get("label"))
            credit = float(parse_amount(op.get("credit")) or 0)
            debit = float(parse_amount(op.get("debit")) or 0)
            cats[cat] = cats.get(cat, 0.0) + credit - debit
            lines.append({"date": op.get("date"), "label": op.get("label"), "category": LABELS[cat],
                          "amount": credit - debit})
        closing = float(parse_amount((bank_fields.get("bank") or {}).get("closing_balance")) or 0)
        opening = float(parse_amount((bank_fields.get("bank") or {}).get("opening_balance")) or 0)
    else:
        closing = opening = None
    actual_coll = cats.get("encaissements", 0.0)
    actual_out = -sum(v for k, v in cats.items() if k not in ("encaissements", "apport"))
    ratio = actual_coll / fc["collections"] if fc["collections"] else None
    conf, conf_reason = confidence(doc_types)

    # projection: replay the plan from next month with actual closing cash and actual collection ratio
    projection = None
    if closing is not None and ratio is not None:
        r_adj = max(0.2, min(1.5, ratio))
        cash = closing
        neg_in = None
        for p in plan[m:results["horizon"]]:
            cash += p["collections"] * r_adj - p["outflow"] + (p["suppliers"] * (1 - r_adj))
            if cash < 0 and neg_in is None:
                neg_in = p["month"] - m
                neg_label = p["label"]
        projection = {"ratio_used": r_adj, "negative_in_months": neg_in,
                      "negative_label": neg_label if neg_in else None, "end_cash": cash}

    alerts = []
    if ratio is not None and ratio < 0.85:
        alerts.append({"level": "high", "text": f"Encaissements à {ratio:.0%} du prévisionnel "
                                                f"({actual_coll:,.0f} TND au lieu de {fc['collections']:,.0f} TND)".replace(",", " ")})
    if closing is not None and closing < fc["closing"] * 0.85:
        alerts.append({"level": "high", "text": f"Trésorerie de fin de mois {closing:,.0f} TND contre {fc['closing']:,.0f} TND "
                                                f"prévus ({closing / fc['closing'] - 1:+.0%})".replace(",", " ")})
    if projection and projection["negative_in_months"]:
        alerts.append({"level": "high", "text": f"À ce rythme, trésorerie négative dans {projection['negative_in_months']} mois "
                                                f"({projection['negative_label']})"})
    if cats.get("a_identifier"):
        alerts.append({"level": "low", "text": "Certaines opérations bancaires sont à identifier"})
    if actual_out > fc["outflow"] * 1.15:
        alerts.append({"level": "medium", "text": "Dépenses du mois supérieures de plus de 15 % au prévisionnel"})
    return {
        "period": period, "month_index": m, "month_label": fc["label"], "confidence": conf,
        "confidence_reason": conf_reason, "actual": {"collections": actual_coll, "outflows": actual_out,
                                                     "opening": opening, "closing": closing,
                                                     "by_category": {LABELS[k]: v for k, v in cats.items()}},
        "forecast": {"collections": fc["collections"], "outflows": fc["outflow"], "closing": fc["closing"],
                     "opening": fc["opening"]},
        "ratio": ratio, "projection": projection, "alerts": alerts, "lines": lines,
        "breakeven_progress": (sum(p["sales_ht"] for p in plan[:m]) / (results["breakeven_annual"] / 12 * m))
        if results["breakeven_annual"] else None,
    }


def projection_series(plan: list[dict], m: int, closing: float, ratio: float, horizon: int) -> list[dict]:
    """Même calcul que la projection de analyse(), mais mois par mois (pour la courbe du suivi)."""
    r_adj = max(0.2, min(1.5, ratio))
    cash = closing
    out = []
    for p in plan[m:horizon]:
        cash += p["collections"] * r_adj - p["outflow"] + (p["suppliers"] * (1 - r_adj))
        out.append({"month": p["month"], "label": p["label"], "cash": cash})
    return out


def with_real_loan(assumptions: dict, amount: float, rate: float, years: int, deferral: int) -> dict:
    a = deepcopy(assumptions)
    a.update({"loan_amount": amount, "loan_rate": rate, "loan_years": years, "loan_deferral_months": deferral})
    return a


__all__ = ["analyse", "categorize", "confidence", "month_index", "with_real_loan", "engine"]
