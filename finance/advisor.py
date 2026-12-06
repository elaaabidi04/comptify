"""Guided study for the accountant.

1. QUESTIONS   : the questionnaire, pre-filled from the e-mail and the documents, with the source of each answer.
2. explain()   : the analysis, step by step, in plain words. Every number comes from engine.compute().
3. suggestions(): for each problem, 2-3 options with their effect already computed. The accountant chooses.
"""
from __future__ import annotations

import math
import re
from copy import deepcopy

from finance import engine

# ---- 1. questionnaire ----------------------------------------------------------------------
# key, question, type, section, why we ask, source keys (from the e-mail / documents)
QUESTIONS = [
    ("activity", "Quelle est l'activité ?", "text", "Le projet", "Sert à choisir les catégories et les ratios.", ["activity"]),
    ("city", "Dans quelle ville ?", "text", "Le projet", "Loyers et salaires varient selon la région.", ["city"]),
    ("legal_form", "Quelle forme juridique ?", "legal", "Le projet", "Change les frais de constitution.", ["legal_form"]),
    ("start_date", "Date de démarrage prévue ?", "date", "Le projet", "Point de départ du plan de trésorerie.", ["start_date"]),
    ("budget", "Apport personnel du client (TND) ?", "money", "Le financement", "Première ressource du plan de financement.",
     ["budget"]),
    ("loan_amount", "Montant du prêt demandé (TND) ?", "money", "Le financement",
     "Sans montant, l'agent compte 0 et l'écart reste à financer.", ["loan_amount"]),
    ("grants", "Subventions ou primes attendues (TND) ?", "money", "Le financement", "Ressource sans remboursement.", ["grants"]),
    ("unit_price_ht", "Prix de vente moyen HT (TND) ?", "money", "Les ventes", "Base du chiffre d'affaires.", ["unit_price_ht"]),
    ("target_monthly_volume", "Ventes par mois une fois lancé ?", "number", "Les ventes", "Volume cible après la montée en charge.",
     ["monthly_volume"]),
    ("ramp_start", "Au 1er mois, quel % de ce volume ?", "percent", "Les ventes",
     "Un commerce ne démarre jamais à 100 % : hypothèse par défaut 40 %.", ["ramp_start"]),
    ("client_payment_days", "Les clients paient en combien de jours ?", "days", "Les ventes",
     "Fixe le besoin en fonds de roulement (BFR).", ["client_payment_days"]),
    ("variable_cost_rate", "Coût des matières (% du prix) ?", "percent", "Les charges", "Donne la marge sur chaque vente.",
     ["variable_cost_rate"]),
    ("supplier_payment_days", "Les fournisseurs sont payés en combien de jours ?", "days", "Les charges",
     "Réduit le BFR s'il est long.", ["supplier_payment_days"]),
    ("monthly_rent_ht", "Loyer mensuel HT (TND) ?", "money", "Les charges", "Charge fixe principale ; lu dans le bail.", ["rent"]),
    ("staff_count", "Combien d'employés ?", "int", "Les charges", "Masse salariale.", ["staff_count"]),
    ("staff_gross", "Salaire brut mensuel par employé (TND) ?", "money", "Les charges",
     "Plus 16,57 % de charges patronales CNSS.", ["salary_gross"]),
    ("manager_salary", "Salaire brut du gérant (TND) ?", "money", "Les charges",
     "Souvent oublié par les créateurs ; la banque le demande.", ["manager_salary"]),
    ("marketing_monthly", "Budget marketing mensuel (TND) ?", "money", "Les charges", "Ouverture, réseaux sociaux, enseigne.",
     ["marketing_monthly"]),
    ("other_fixed_monthly", "Autres charges fixes par mois (TND) ?", "money", "Les charges",
     "Électricité, eau, internet, assurance, honoraires : 450 TND par défaut.", ["other_fixed_monthly"]),
]
SECTIONS = ["Le projet", "Le financement", "Les ventes", "Les charges"]
LEGAL_FORMS = ["SUARL", "SARL", "personne physique"]


def get_answer(a: dict, key: str):
    if key == "staff_count":
        return int(sum(s.get("count", 0) for s in a.get("staff", [])))
    if key == "staff_gross":
        return float(a["staff"][0]["gross_monthly"]) if a.get("staff") else 0.0
    return a.get(key)


def set_answer(a: dict, key: str, value) -> None:
    if key in ("staff_count", "staff_gross"):
        if not a.get("staff"):
            a["staff"] = [{"role": "Employé(e)", "count": 0, "gross_monthly": 1000.0}]
        a["staff"][0]["count" if key == "staff_count" else "gross_monthly"] = int(value) if key == "staff_count" else float(value)
        return
    if key == "legal_form" and value != a.get("legal_form"):
        a["creation_fees"] = [{"label": l, "amount": x} for l, x in engine.CREATION_FEES.get(value, engine.CREATION_FEES["SUARL"])]
    a[key] = value


def source_of(a: dict, key: str, src_keys: list[str]) -> tuple[str, str]:
    """(kind, text). kind: client | document | accountant | default | missing"""
    src = a.get("sources", {})
    for k in [key] + src_keys:
        v = src.get(k)
        if v:
            if v == "comptable":
                return "accountant", "réponse du comptable"
            if v.endswith((".pdf", ".txt")):
                return "document", f"lu dans {v}"
            return "client", "écrit par le client"
    val = get_answer(a, key)
    if key in ("loan_amount", "grants", "manager_salary", "marketing_monthly") and not val:
        return "missing", "non communiqué : 0 par défaut"
    return "default", "valeur par défaut du cabinet"


def missing_questions(a: dict) -> list[tuple]:
    return [q for q in QUESTIONS if source_of(a, q[0], q[5])[0] in ("missing", "default")]


# ---- 2. step-by-step explanation -----------------------------------------------------------
def _t(x) -> str:
    return f"{x:,.0f} TND".replace(",", " ")


def explain(a: dict, r: dict) -> list[dict]:
    steps = []
    inv = [i for i in a["investments"] if i.get("include", True)]
    by_doc = {}
    for i in inv:
        by_doc.setdefault(i.get("source", "?"), 0.0)
        by_doc[i.get("source", "?")] += i["amount_ht"]
    to_class = [i["label"] for i in inv if i["category"] == "a_classer"]
    steps.append({
        "title": "Les investissements",
        "text": (f"J'ai repris **{len(inv)} lignes** dans **{len(by_doc)} devis et factures** vérifiés (les versions remplacées "
                 f"et les doublons sont exclus). Total **{_t(r['capex_ht'] + r['stock_ht'])} HT**, plus "
                 f"**{_t(r['capex_vat'] + r['stock_vat'])}** de TVA à avancer au démarrage (récupérée ensuite)."
                 + (f" ⚠️ {len(to_class)} bien(s) restent « à classer » : taux d'amortissement provisoire de 20 %." if to_class else "")),
        "table": [{"Document": k, "Montant HT": _t(v)} for k, v in by_doc.items()],
    })
    steps.append({
        "title": "Les frais de démarrage",
        "text": (f"Frais de constitution **{a['legal_form']}** : **{_t(r['fees'])}** (barème du cabinet). "
                 f"Stock de départ : **{_t(r['stock_ht'])} HT**. Dépôt de garantie du local : **{_t(r['deposit'])}**."),
    })
    steps.append({
        "title": "Le besoin en fonds de roulement (BFR)",
        "text": ((f"Les clients paient à **{int(a['client_payment_days'])} jours**" if a["client_payment_days"] else
                  "Les clients paient **comptant**")
                 + f", et le cours retient au minimum **{r['bfr_months']} mois** "
                 f"de dépenses à avancer (méthode du cours). Dépenses d'un mois à plein régime : matières "
                 f"{_t(a['target_monthly_volume'] * a['unit_price_ht'] * a['variable_cost_rate'])} + charges fixes "
                 f"{_t(r['monthly_fixed'])} → **BFR = {_t(r['bfr'])}**. Méthode prudente : c'est un coussin de sécurité."),
    })
    gap_txt = (f"il manque **{_t(r['gap'])}**." if r["gap"] > 0 else f"le besoin est couvert (excédent {_t(-r['gap'])}).")
    steps.append({
        "title": "Le plan de financement",
        "text": (f"Besoin total = investissements TTC + frais + stock + dépôt + BFR = **{_t(r['total_need'])}**. "
                 f"Ressources = apport {_t(r['budget'])} + prêt {_t(r['loan'])} + subventions {_t(r['grants'])} = "
                 f"**{_t(r['resources'])}**. Donc {gap_txt}"),
        "level": "high" if r["gap"] > 0 else "ok",
    })
    y1 = r["pnl"][0]
    steps.append({
        "title": "L'activité",
        "text": (f"{int(a['target_monthly_volume'])} ventes/mois × {a['unit_price_ht']:.3f} TND HT à plein régime, en partant de "
                 f"**{a['ramp_start']:.0%}** au mois 1 et en montant sur {int(a['ramp_months'])} mois. "
                 f"Chiffre d'affaires année 1 : **{_t(y1['sales'])}**. Chaque vente laisse **{r['mcv_rate']:.0%}** de marge "
                 f"après matières ({a['variable_cost_rate']:.0%})."),
    })
    staff_txt = ", ".join(f"{s['count']} × {s['gross_monthly']:,.0f}".replace(",", " ") for s in a.get("staff", [])) or "aucun salarié"
    steps.append({
        "title": "Les charges fixes du mois",
        "text": (f"Salaires ({staff_txt} brut"
                 + (f" + gérant {_t(a['manager_salary'])}" if a.get("manager_salary") else ", gérant non rémunéré")
                 + f") + {a['employer_social_rate']:.2%} de charges patronales = **{_t(r['payroll_month'])}** ; "
                   f"loyer **{_t(a['monthly_rent_ht'])}** ; marketing **{_t(a['marketing_monthly'])}** ; autres "
                   f"**{_t(a['other_fixed_monthly'])}**. Total **{_t(r['monthly_fixed'])} par mois**."),
    })
    be = r["breakeven_month"]
    steps.append({
        "title": "Le seuil de rentabilité",
        "text": (f"Charges fixes de l'année (avec amortissements et intérêts) {_t(r['fixed_annual'])} ÷ marge {r['mcv_rate']:.0%} = "
                 f"**{_t(r['breakeven_annual'])} HT par an**, soit **{_t(r['breakeven_units_month'])[:-4]} ventes par mois**. "
                 + (f"Atteint au **mois {be}**." if be else "**Jamais atteint** sur l'horizon : le projet perd de l'argent.")),
        "level": "ok" if be else "high",
    })
    if r["first_negative_month"]:
        cash_txt = (f"La trésorerie devient **négative au mois {r['first_negative_month']}** ({r['first_negative_label']}), "
                    f"point bas **{_t(r['min_cash'])}** en {r['min_cash_label']}. Au mois 1, on paie tous les investissements "
                    "TTC alors que les ventes ne font que commencer.")
    else:
        cash_txt = f"La trésorerie reste **positive** sur {r['horizon']} mois (point bas {_t(r['min_cash'])} en {r['min_cash_label']})."
    steps.append({"title": "La trésorerie mois par mois", "text": cash_txt,
                  "level": "high" if r["first_negative_month"] else "ok"})
    steps.append({
        "title": "Le résultat",
        "text": (f"Résultat net année 1 : **{_t(y1['net'])}**, année 2 : **{_t(r['pnl'][1]['net'])}**, année 3 : "
                 f"**{_t(r['pnl'][2]['net'])}** (impôt sur les sociétés {a['corporate_tax_rate']:.0%}"
                 + (", exonéré avec le label Startup" if a.get("label_startup") else "") + ")."),
    })
    return steps


# ---- 3. suggestions --------------------------------------------------------------------------
CLASS_RULES = [
    (r"aménagement|amenagement|peinture|travaux|installation|comptoir|agencement|enseigne|climatis", "agencements"),
    (r"plateau|tasse|verre|vaisselle|couvert|assiette", "stock"),
]


def suggest_category(label: str) -> str:
    low = label.lower()
    for pat, cat in CLASS_RULES:
        if re.search(pat, low):
            return cat
    return "materiel_industriel"


def _k(x: float) -> float:
    return float(math.ceil(max(x, 0) / 1000.0) * 1000)


def _apply(a: dict, patch: dict) -> dict:
    na = deepcopy(a)
    for k, v in patch.items():
        if k == "_categories":
            for i in na["investments"]:
                if i["label"] in v:
                    i["category"] = v[i["label"]]
        else:
            set_answer(na, k, v)
    return na


def bilan_y1(a: dict) -> dict:
    """Chiffres clés du bilan prévisionnel à 12 mois (même moteur que le PDF)."""
    from finance import statements
    b = statements.bilan(a, (12,))[0]
    p = dict(b["passif"])
    ac = dict(b["actif"])
    return {"equity": p["Capital (apport)"] + p["Subventions d'investissement"] + p["Résultats antérieurs reportés"]
            + p["Résultat de l'exercice"],
            "debt": p["Emprunts"] + p["Concours bancaires (découvert)"],
            "cash": ac["Disponibilités"] - p["Concours bancaires (découvert)"],
            "total": b["total_actif"], "balanced": b["balanced"]}


def _effect(a: dict, patch: dict) -> dict:
    na = _apply(a, patch)
    r = engine.compute(na)
    b = bilan_y1(na)
    return {"gap": r["gap"], "first_negative_month": r["first_negative_month"], "min_cash": r["min_cash"],
            "net_y1": r["pnl"][0]["net"], "breakeven_month": r["breakeven_month"],
            "equity_y1": b["equity"], "debt_y1": b["debt"], "cash_y1": b["cash"], "total_y1": b["total"]}


def suggestions(a: dict, r: dict) -> list[dict]:
    decided = {d["id"] for d in a.get("decisions", [])}
    out = []

    def add(issue_id, title, why, options, recommended=0, recheck=False):
        if issue_id in decided and not recheck:
            return
        for o in options:
            o["effect"] = _effect(a, o["patch"])
        out.append({"id": issue_id, "title": title, "why": why, "options": options, "recommended": recommended})

    if r["gap"] > 0:
        cushion = 3 * r["monthly_fixed"]
        add("gap", f"Il manque {_t(r['gap'])} pour démarrer",
            "Les ressources (apport + prêt + subventions) ne couvrent pas le besoin total. Sans solution, la banque refusera le dossier.",
            [{"label": f"Prêt de {_t(_k(r['gap']))}", "detail": f"Couvre juste l'écart. {int(a['loan_years'])} ans à "
                                                              f"{a['loan_rate']:.0%}, différé {int(a['loan_deferral_months'])} mois.",
              "patch": {"loan_amount": a["loan_amount"] + _k(r["gap"])}},
             {"label": f"Prêt de {_t(_k(r['gap'] + cushion))}", "detail": "Écart + 3 mois de charges fixes de sécurité "
                                                                          "(recommandé pour un commerce qui démarre).",
              "patch": {"loan_amount": a["loan_amount"] + _k(r["gap"] + cushion)}},
             {"label": f"Apport porté à {_t(a['budget'] + _k(r['gap']))}", "detail": "Le client apporte plus de fonds propres "
                                                                                   "(à confirmer avec lui).",
              "patch": {"budget": a["budget"] + _k(r["gap"])}}],
            recommended=1, recheck=True)
    elif r["first_negative_month"]:
        need = _k(-r["min_cash"])
        add("cash", f"Trésorerie négative au mois {r['first_negative_month']}",
            f"Le besoin est couvert sur le papier, mais le compte passe à {_t(r['min_cash'])} en {r['min_cash_label']}.",
            [{"label": f"Prêt augmenté de {_t(need)}", "detail": "Couvre le point bas.",
              "patch": {"loan_amount": a["loan_amount"] + need}},
             {"label": "Différé de remboursement de 12 mois", "detail": "Négocier avec la banque : pas d'échéance la 1re année.",
              "patch": {"loan_deferral_months": 12}},
             {"label": f"Apport augmenté de {_t(need)}", "detail": "À confirmer avec le client.",
              "patch": {"budget": a["budget"] + need}}],
            recommended=0, recheck=True)

    to_class = [i for i in a["investments"] if i.get("include", True) and i["category"] == "a_classer"]
    if to_class:
        prop = {i["label"]: suggest_category(i["label"]) for i in to_class}
        listing = " ; ".join(f"{k} → {engine.CATEGORIES[v][0]} ({engine.CATEGORIES[v][1]:.0%})" for k, v in prop.items())
        add("classify", f"{len(to_class)} bien(s) à classer pour l'amortissement",
            "L'agent n'a pas reconnu la catégorie de ces biens : ils sont amortis à 20 % par défaut.",
            [{"label": "Appliquer la classification proposée", "detail": listing, "patch": {"_categories": prop}},
             {"label": "Tout en matériel (15 %)", "detail": "Classement simple, à affiner plus tard.",
              "patch": {"_categories": {i["label"]: "materiel_industriel" for i in to_class}}},
             {"label": "Laisser à classer (20 %)", "detail": "Je classerai moi-même dans « Tableaux détaillés ».",
              "patch": {}}])

    if not a.get("manager_salary"):
        add("manager", "Le gérant ne se verse aucun salaire",
            "La banque vérifie que le gérant peut vivre de son projet. Un prévisionnel sans rémunération paraît trop optimiste.",
            [{"label": "1 000 TND brut / mois", "detail": "Rémunération modeste au démarrage.", "patch": {"manager_salary": 1000.0}},
             {"label": "1 500 TND brut / mois", "detail": "Niveau d'un salarié qualifié.", "patch": {"manager_salary": 1500.0}},
             {"label": "Garder 0", "detail": "Le gérant a d'autres revenus (à noter dans le dossier).", "patch": {}}])

    if a["marketing_monthly"] <= 0:
        pct = round(a["target_monthly_volume"] * a["unit_price_ht"] * 0.02 / 50) * 50
        add("marketing", "Aucun budget marketing",
            "Une ouverture sans communication démarre plus lentement que prévu.",
            [{"label": f"{_t(pct)} / mois (2 % du CA cible)", "detail": "Règle courante pour un commerce de proximité.",
              "patch": {"marketing_monthly": float(pct)}},
             {"label": "300 TND / mois", "detail": "Réseaux sociaux et flyers.", "patch": {"marketing_monthly": 300.0}},
             {"label": "Garder 0", "detail": "Le bouche-à-oreille suffit (à justifier).", "patch": {}}])

    srcs = a.get("sources", {})
    if "ramp_start" not in srcs:
        add("ramp", f"Démarrage à {a['ramp_start']:.0%} du volume : hypothèse par défaut",
            "Le client n'a rien dit sur ses premiers mois. Ce choix change fortement la trésorerie.",
            [{"label": "Prudent : 25 %", "detail": "Quartier peu connu, clientèle à construire.", "patch": {"ramp_start": 0.25}},
             {"label": "Standard : 40 %", "detail": "Hypothèse actuelle.", "patch": {"ramp_start": 0.40}},
             {"label": "Optimiste : 60 %", "detail": "Emplacement passant, clientèle déjà acquise.", "patch": {"ramp_start": 0.60}}],
            recommended=1)
    if "other_fixed_monthly" not in srcs:
        add("fixed", f"Autres charges fixes à {_t(a['other_fixed_monthly'])} / mois : valeur par défaut",
            "Électricité, eau, internet, assurance, honoraires du comptable : un café consomme plus qu'un bureau.",
            [{"label": "450 TND (bureau)", "detail": "Valeur par défaut.", "patch": {"other_fixed_monthly": 450.0}},
             {"label": "800 TND (commerce)", "detail": "Machines, froid, éclairage.", "patch": {"other_fixed_monthly": 800.0}},
             {"label": "1 200 TND (restauration)", "detail": "Cuisine, gaz, hotte.", "patch": {"other_fixed_monthly": 1200.0}}],
            recommended=1)
    # Startup innovante sans label (ou candidature en cours) : l'agent propose de simuler le label
    status = a.get("label_status")
    if a.get("innovative") and status in ("non", "en_cours") and not a.get("label_startup"):
        add("label", "Projet innovant : " + ("candidature au label en cours" if status == "en_cours" else "pas encore labellisé"),
            "Avec le label Startup Act, la société est exonérée d'impôt sur les sociétés et peut accéder au Flywheel. "
            "Le label n'est jamais garanti : la version bancaire doit rester prudente.",
            [{"label": "Garder le scénario SANS label", "detail": "Prudent : c'est la version à montrer à la banque.", "patch": {}},
             {"label": "Simuler AVEC le label", "detail": "Pour montrer au client ce que le label lui apporterait "
                                                       "(candidature à préparer).", "patch": {"label_startup": True}}],
            recommended=0)
    return out


def apply_choice(a: dict, issue: dict, option_index: int, who: str) -> dict:
    opt = issue["options"][option_index]
    na = _apply(a, opt["patch"])
    for k in opt["patch"]:
        if k != "_categories":
            na.setdefault("sources", {})[k] = "comptable"
    na.setdefault("decisions", [])
    na["decisions"] = [d for d in na["decisions"] if d["id"] != issue["id"]] + [
        {"id": issue["id"], "issue": issue["title"], "choice": opt["label"], "by": who}]
    return na
