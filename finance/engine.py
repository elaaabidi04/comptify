"""Prévisionnel engine. Pure Python: the LLM never computes these numbers.

Methods follow the course "Lean Business et Faisabilité Financière": investment cost (HT + accessory costs),
creation fees, BFR, contribution margin, break-even (fixed costs / MCV rate), straight-line depreciation at
Tunisian tax rates, constant-amortization loan, cash-flow = net result + depreciation, VAN, monthly cash plan.
Simplifications are listed in NOTES and shown in the PDF.
"""
from __future__ import annotations

import math
import re
from copy import deepcopy
from datetime import date

CATEGORIES = {
    "materiel_industriel": ("Matériel industriel", 0.15),
    "informatique": ("Équipement et logiciels informatiques", 1 / 3),
    "mobilier": ("Mobilier et matériel de bureau", 0.20),
    "transport": ("Matériel de transport", 0.20),
    "constructions": ("Constructions", 0.05),
    "agencements": ("Agencements et aménagements", 0.10),
    "frais_etablissement": ("Frais d'établissement", 1 / 3),
    "stock": ("Stock de départ (non amortissable)", 0.0),
    "a_classer": ("À classer par le comptable", 0.20),
}
KEYWORDS = [
    ("informatique", r"ordinateur|imprimante|logiciel|licence|serveur|écran|laptop|pc\b|tablette"),
    ("mobilier", r"bureau|chaise|étagère|etagere|armoire|mobilier|table de réunion|fauteuil|terrasse|parasol"),
    ("transport", r"véhicule|camion|voiture|scooter|utilitaire"),
    ("stock", r"huile|flacon|étiquettes?\b|carton|emballage|matière|matiere|savon|essence|lot de"),
    ("materiel_industriel", r"mélangeur|melangeur|cuve|conditionneuse|étiqueteuse|etiqueteuse|machine|four|"
                            r"table de travail|presse|compresseur|inox|moulin|réfrigérateur|refrigerateur|vitrine|lave-vaisselle"),
]
CREATION_FEES = {   # from the course table (configurable)
    "SUARL": [("Enregistrement de l'acte de constitution", 300), ("Immatriculation RNE (société)", 50),
              ("Affiliation CNSS", 10), ("Déclaration APII / APIA", 0), ("Honoraires expert-comptable / avocat", 1200)],
    "SARL": [("Enregistrement de l'acte de constitution", 300), ("Immatriculation RNE (société)", 50),
             ("Affiliation CNSS", 10), ("Déclaration APII / APIA", 0), ("Honoraires expert-comptable / avocat", 1500)],
    "personne physique": [("Immatriculation RNE (personne physique)", 20), ("Affiliation CNSS", 10),
                          ("Déclaration APII / APIA", 0), ("Honoraires expert-comptable", 600)],
}
NOTES = [
    "Plan de trésorerie en TTC ; TVA collectée et déductible reversée le mois suivant, crédit de TVA reporté.",
    "Les encaissements clients et paiements fournisseurs sont décalés selon les délais saisis.",
    "Salaires et charges sociales décaissés le mois même (taux patronal configurable, à confirmer).",
    "Impôt sur les sociétés payé l'année suivante ; exonération si label Startup (à confirmer par le comptable).",
    "VAN calculée sur 3 ans, investissement initial = investissements HT + frais + stock + BFR, BFR récupéré en fin de période.",
]


def classify_line(label: str) -> str:
    low = (label or "").lower()
    for cat, pattern in KEYWORDS:
        if re.search(pattern, low):
            return cat
    return "a_classer"


def default_assumptions(intake: dict, settings: dict) -> dict:
    from ingestion.normalize import parse_amount

    def num(key, default):
        v = parse_amount(intake.get(key)) if intake.get(key) else None
        return float(v) if v is not None else default

    legal = (intake.get("legal_form") or "SUARL").upper() if intake.get("legal_form") else "SUARL"
    legal = "personne physique" if legal.lower() == "personne physique" else legal
    staff_count = int(num("staff_count", 0))
    provided = {k for k, v in intake.items() if v}
    return {
        "start_date": intake.get("start_date") or date.today().replace(day=1).isoformat(),
        "horizon_months": int(settings.get("horizon_months", 24)),
        "legal_form": legal,
        "activity": intake.get("activity") or "",
        "city": intake.get("city") or "",
        "budget": num("budget", 0.0),
        "grants": 0.0,
        "loan_amount": 0.0, "loan_rate": 0.09, "loan_years": 5, "loan_deferral_months": 6,
        "investments": [],
        "starting_stock_ht": 0.0,
        "creation_fees": [{"label": l, "amount": a} for l, a in CREATION_FEES.get(legal, CREATION_FEES["SUARL"])],
        "deposit": 0.0,
        "unit_price_ht": num("unit_price_ht", 0.0),
        "target_monthly_volume": num("monthly_volume", 0.0),
        "ramp_start": 0.4, "ramp_months": 6, "annual_growth": 0.10,
        "variable_cost_rate": num("variable_cost_rate", 35.0) / 100 if num("variable_cost_rate", 0) > 1 else 0.35,
        "sales_vat_rate": 19, "purchase_vat_rate": 19,
        "client_payment_days": num("client_payment_days", 30.0),
        "supplier_payment_days": 30.0,
        "staff": ([{"role": "Employé(e)", "count": staff_count,
                    "gross_monthly": num("salary_gross", 1000.0)}] if staff_count else []),
        "employer_social_rate": float(settings.get("employer_social_rate", 0.1657)),
        "manager_salary": 0.0,
        "monthly_rent_ht": 0.0, "rent_vat_rate": 19,
        "marketing_monthly": 0.0,
        "other_fixed_monthly": 450.0,
        "corporate_tax_rate": float(settings.get("corporate_tax_rate", 0.15)),
        "label_startup": False,
        "discount_rate": float(settings.get("discount_rate", 0.12)),
        "bank_file": "BFPME" in (intake.get("funding_sought") or "") or "banque" in (intake.get("funding_sought") or "").lower(),
        "sources": {k: "e-mail du client" for k in provided},
    }


def _volume(a: dict, m: int) -> float:
    target = a["target_monthly_volume"]
    rm = max(1, int(a["ramp_months"]))
    if m <= rm:
        f = a["ramp_start"] + (1 - a["ramp_start"]) * ((m - 1) / (rm - 1) if rm > 1 else 1)
        return target * f
    return target * (1 + a["annual_growth"]) ** ((m - 1) // 12)


def _shift(values: list[float], delay_days: float, n: int) -> list[float]:
    """Spread each month's amount into a later month according to a payment delay (days)."""
    out = [0.0] * (n + 4)
    dm = max(0.0, delay_days / 30.0)
    lo = int(math.floor(dm))
    frac = dm - lo
    for i, v in enumerate(values):
        if i + lo < len(out):
            out[i + lo] += v * (1 - frac)
        if frac and i + lo + 1 < len(out):
            out[i + lo + 1] += v * frac
    return out[:n]


def loan_schedule(amount: float, annual_rate: float, years: int, deferral: int, n: int) -> list[dict]:
    rows, remaining = [], amount
    total = max(1, int(years * 12))
    amort_months = max(1, total - deferral)
    for m in range(1, n + 1):
        if remaining <= 0.0001 or m > total:
            rows.append({"month": m, "remaining": 0.0, "interest": 0.0, "principal": 0.0, "payment": 0.0})
            continue
        interest = remaining * annual_rate / 12
        principal = 0.0 if m <= deferral else amount / amort_months
        principal = min(principal, remaining)
        rows.append({"month": m, "remaining": remaining, "interest": interest, "principal": principal,
                     "payment": interest + principal})
        remaining -= principal
    return rows


def _irr(flows: list[float]) -> float | None:
    def npv(r):
        return sum(f / (1 + r) ** t for t, f in enumerate(flows))
    lo, hi = -0.99, 5.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def _month_label(start: date, m: int) -> str:
    y = start.year + (start.month - 1 + m - 1) // 12
    mo = (start.month - 1 + m - 1) % 12 + 1
    return f"{mo:02d}/{y}"


def compute(a: dict) -> dict:
    a = deepcopy(a)
    n = 36
    start = date.fromisoformat(a["start_date"])
    price, vcr = a["unit_price_ht"], a["variable_cost_rate"]
    sv, pv = a["sales_vat_rate"] / 100, a["purchase_vat_rate"] / 100

    # --- investments & depreciation -------------------------------------------------------
    inv = [i for i in a["investments"] if i.get("include", True)]
    capex = [i for i in inv if i["category"] != "stock"]
    capex_ht = sum(i["amount_ht"] for i in capex)
    capex_vat = sum(i["amount_ht"] * i.get("vat_rate", 19) / 100 for i in capex)
    stock_ht = a["starting_stock_ht"] + sum(i["amount_ht"] for i in inv if i["category"] == "stock")
    stock_vat = stock_ht * pv
    fees = sum(f["amount"] for f in a["creation_fees"])
    dep_rows = []
    for i in capex:
        label, rate = CATEGORIES.get(i["category"], CATEGORIES["a_classer"])
        annual = i["amount_ht"] * rate
        dep_rows.append({"label": i["label"], "category": label, "value": i["amount_ht"], "rate": rate,
                         "y1": min(annual, i["amount_ht"]), "y2": min(annual, max(0, i["amount_ht"] - annual)),
                         "y3": min(annual, max(0, i["amount_ht"] - 2 * annual)), "source": i.get("source", "")})
    if fees:
        r = CATEGORIES["frais_etablissement"][1]
        dep_rows.append({"label": "Frais de constitution", "category": "Frais d'établissement", "value": fees,
                         "rate": r, "y1": fees * r, "y2": fees * r, "y3": fees * r, "source": "barème du cabinet"})
    dep_month = [sum(d[f"y{(m - 1) // 12 + 1}"] for d in dep_rows) / 12 for m in range(1, n + 1)]

    # --- operations -----------------------------------------------------------------------
    vol = [_volume(a, m) for m in range(1, n + 1)]
    sales = [v * price for v in vol]
    var_cost = [s * vcr for s in sales]
    payroll = sum(s["count"] * s["gross_monthly"] for s in a["staff"]) + a.get("manager_salary", 0.0)
    charges = payroll * a["employer_social_rate"]
    rent = a["monthly_rent_ht"]
    fixed_month = payroll + charges + rent + a["marketing_monthly"] + a["other_fixed_monthly"]
    loan = loan_schedule(a["loan_amount"], a["loan_rate"], int(a["loan_years"]), int(a["loan_deferral_months"]), n)

    # --- P&L -------------------------------------------------------------------------------
    ebt = [sales[i] - var_cost[i] - fixed_month - dep_month[i] - loan[i]["interest"] for i in range(n)]
    pnl = []
    for y in range(3):
        sl = slice(12 * y, 12 * y + 12)
        s_y = sum(sales[sl]); vc_y = sum(var_cost[sl]); dep_y = sum(dep_month[sl]); int_y = sum(r["interest"] for r in loan[sl])
        ebt_y = sum(ebt[sl])
        tax = 0.0 if a["label_startup"] else max(0.0, ebt_y) * a["corporate_tax_rate"]
        pnl.append({"year": y + 1, "sales": s_y, "variable_costs": vc_y, "margin": s_y - vc_y,
                    "payroll": 12 * (payroll + charges), "rent": 12 * rent,
                    "marketing": 12 * a["marketing_monthly"], "other_fixed": 12 * a["other_fixed_monthly"],
                    "ebitda": s_y - vc_y - 12 * fixed_month, "depreciation": dep_y, "interest": int_y,
                    "ebt": ebt_y, "tax": tax, "net": ebt_y - tax, "cash_flow": ebt_y - tax + dep_y})

    # --- break-even ------------------------------------------------------------------------
    mcv_rate = 1 - vcr
    fixed_annual = 12 * fixed_month + pnl[0]["depreciation"] + pnl[0]["interest"]
    sr_annual = fixed_annual / mcv_rate if mcv_rate > 0 else float("inf")
    sr_units_month = sr_annual / 12 / price if price else float("inf")
    be_month = next((m + 1 for m in range(n) if sales[m] >= sr_annual / 12), None)

    # --- BFR (course method) ---------------------------------------------------------------
    bfr_months = max(1, math.ceil(a["client_payment_days"] / 30))
    monthly_cash_costs_target = a["target_monthly_volume"] * price * vcr + fixed_month
    bfr = bfr_months * monthly_cash_costs_target

    # --- monthly cash plan (TTC) -----------------------------------------------------------
    collections = _shift([s * (1 + sv) for s in sales], a["client_payment_days"], n)
    supplier_pay = _shift([c * (1 + pv) for c in var_cost], a["supplier_payment_days"], n)
    vat_collected = [s * sv for s in sales]
    vat_deductible = [c * pv + rent * a["rent_vat_rate"] / 100 for c in var_cost]
    vat_deductible[0] += capex_vat + stock_vat
    vat_paid = [0.0] * n
    credit = 0.0
    for i in range(n - 1):
        net = vat_collected[i] - vat_deductible[i] - credit
        if net > 0:
            vat_paid[i + 1] = net
            credit = 0.0
        else:
            credit = -net
    tax_paid = [0.0] * n
    for y in range(2):
        idx = 12 * (y + 1) + 2   # paid in month 3 of the next year
        if idx < n:
            tax_paid[idx] = pnl[y]["tax"]
    financing = a["budget"] + a["loan_amount"] + a["grants"]
    plan, cash = [], 0.0
    for i in range(n):
        inflow = collections[i] + (financing if i == 0 else 0.0)
        initial = (capex_ht + capex_vat + fees + stock_ht + stock_vat + a["deposit"]) if i == 0 else 0.0
        outflow = (supplier_pay[i] + payroll + charges + rent * (1 + a["rent_vat_rate"] / 100)
                   + a["marketing_monthly"] + a["other_fixed_monthly"] + loan[i]["payment"] + vat_paid[i]
                   + tax_paid[i] + initial)
        opening = cash
        cash = opening + inflow - outflow
        plan.append({"month": i + 1, "label": _month_label(start, i + 1), "opening": opening,
                     "financing": financing if i == 0 else 0.0, "collections": collections[i],
                     "initial_spend": initial, "suppliers": supplier_pay[i], "payroll": payroll + charges,
                     "rent": rent * (1 + a["rent_vat_rate"] / 100), "marketing": a["marketing_monthly"],
                     "other": a["other_fixed_monthly"], "loan": loan[i]["payment"], "vat": vat_paid[i],
                     "tax": tax_paid[i], "inflow": inflow, "outflow": outflow, "closing": cash,
                     "sales_ht": sales[i], "volume": vol[i], "var_cost": var_cost[i], "vat_collected": vat_collected[i],
                     "vat_deductible": vat_deductible[i], "interest": loan[i]["interest"], "principal": loan[i]["principal"],
                     "loan_end": max(0.0, loan[i]["remaining"] - loan[i]["principal"]), "dep": dep_month[i]})
    horizon = int(a.get("horizon_months", 24))
    first_neg = next((p["month"] for p in plan[:horizon] if p["closing"] < 0), None)
    min_row = min(plan[:horizon], key=lambda p: p["closing"])

    # --- needs, gap -------------------------------------------------------------------------
    total_need = capex_ht + capex_vat + fees + stock_ht + stock_vat + a["deposit"] + bfr
    resources = financing
    gap = total_need - resources

    # --- VAN / TRI ----------------------------------------------------------------------------
    i0 = capex_ht + fees + stock_ht + bfr
    cfs = [p["cash_flow"] for p in pnl]
    k = a["discount_rate"]
    van = sum(cf / (1 + k) ** (t + 1) for t, cf in enumerate(cfs)) + (bfr + stock_ht) / (1 + k) ** 3 - i0
    tri = _irr([-i0, cfs[0], cfs[1], cfs[2] + bfr + stock_ht])

    res = {
        "capex_ht": capex_ht, "capex_vat": capex_vat, "fees": fees, "stock_ht": stock_ht, "stock_vat": stock_vat,
        "deposit": a["deposit"], "bfr": bfr, "bfr_months": bfr_months, "total_need": total_need,
        "resources": resources, "budget": a["budget"], "loan": a["loan_amount"], "grants": a["grants"], "gap": gap,
        "mcv_rate": mcv_rate, "fixed_annual": fixed_annual, "breakeven_annual": sr_annual,
        "breakeven_units_month": sr_units_month, "breakeven_month": be_month, "pnl": pnl, "plan": plan,
        "first_negative_month": first_neg, "first_negative_label": plan[first_neg - 1]["label"] if first_neg else None,
        "min_cash": min_row["closing"], "min_cash_label": min_row["label"], "depreciation": dep_rows,
        "loan_schedule": [r for r in loan if r["payment"] or r["remaining"]][:max(12, horizon)],
        "van": van, "tri": tri, "i0": i0, "notes": NOTES, "horizon": horizon,
        "monthly_fixed": fixed_month, "payroll_month": payroll + charges,
    }
    res["flags"] = risk_flags(a, res)
    return res


def risk_flags(a: dict, r: dict) -> list[dict]:
    f = []
    if r["first_negative_month"]:
        f.append({"level": "high", "text": f"Trésorerie négative au mois {r['first_negative_month']} ({r['first_negative_label']}) : "
                                           f"point bas {r['min_cash']:,.0f} TND".replace(",", " ")})
    if r["gap"] > 0:
        f.append({"level": "high", "text": f"Le budget ne couvre pas le besoin : il manque {r['gap']:,.0f} TND".replace(",", " ")})
    if a["marketing_monthly"] <= 0:
        f.append({"level": "medium", "text": "Budget marketing = 0 : à confirmer avec le client"})
    if a.get("manager_salary", 0) <= 0:
        f.append({"level": "medium", "text": "Aucune rémunération prévue pour le gérant"})
    if a["client_payment_days"] >= 60:
        f.append({"level": "medium", "text": f"Clients payés à {int(a['client_payment_days'])} jours : le BFR représente "
                                             f"{r['bfr_months']} mois de charges"})
    if not r["breakeven_month"] or r["breakeven_month"] > r["horizon"]:
        f.append({"level": "high", "text": "Seuil de rentabilité non atteint sur l'horizon"})
    if r["mcv_rate"] > 0.85 or r["mcv_rate"] < 0.1:
        f.append({"level": "medium", "text": f"Taux de marge sur coûts variables inhabituel ({r['mcv_rate']:.0%})"})
    if any(i["category"] == "a_classer" for i in a["investments"]):
        f.append({"level": "low", "text": "Certains investissements sont à classer (taux d'amortissement à confirmer)"})
    if a["unit_price_ht"] <= 0 or a["target_monthly_volume"] <= 0:
        f.append({"level": "high", "text": "Prix ou volume de vente manquant : demander au client"})
    return f


SUMMARY_KEYS = [("total_need", "Besoin total"), ("gap", "Écart à financer"), ("first_negative_month", "1er mois négatif"),
                ("min_cash", "Point bas de trésorerie"), ("breakeven_month", "Mois du seuil de rentabilité")]
ASSUMPTION_LABELS = {
    "budget": "Apport", "loan_amount": "Prêt", "loan_rate": "Taux du prêt", "loan_years": "Durée du prêt (ans)",
    "loan_deferral_months": "Différé (mois)", "grants": "Subventions", "unit_price_ht": "Prix unitaire HT",
    "target_monthly_volume": "Volume mensuel cible", "variable_cost_rate": "Taux de coûts variables",
    "client_payment_days": "Délai clients (jours)", "supplier_payment_days": "Délai fournisseurs (jours)",
    "monthly_rent_ht": "Loyer HT", "marketing_monthly": "Marketing mensuel", "other_fixed_monthly": "Autres charges fixes",
    "manager_salary": "Salaire du gérant", "label_startup": "Label Startup", "ramp_start": "Démarrage (% du volume)",
    "ramp_months": "Durée de montée en charge", "annual_growth": "Croissance annuelle", "bank_file": "Dossier banque",
}


def diff(prev_a: dict, prev_r: dict, a: dict, r: dict) -> list[str]:
    out = []
    for k, lbl in ASSUMPTION_LABELS.items():
        if prev_a.get(k) != a.get(k):
            out.append(f"{lbl} : {prev_a.get(k)} → {a.get(k)}")
    if len(prev_a.get("investments", [])) != len(a.get("investments", [])) or \
            [i.get("category") for i in prev_a.get("investments", [])] != [i.get("category") for i in a.get("investments", [])]:
        out.append("Investissements modifiés")
    for k, lbl in SUMMARY_KEYS:
        pv, nv = prev_r.get(k), r.get(k)
        if pv != nv:
            if isinstance(pv, (int, float)) and isinstance(nv, (int, float)) and k not in ("first_negative_month", "breakeven_month"):
                out.append(f"→ {lbl} : {pv:,.0f} → {nv:,.0f} TND".replace(",", " "))
            else:
                out.append(f"→ {lbl} : {pv if pv is not None else 'aucun'} → {nv if nv is not None else 'aucun'}")
    return out
