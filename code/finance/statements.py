"""Projected balance sheet (bilan prévisionnel) built from the same monthly flows as the cash plan.

Every flow of the cash plan is either in the P&L or in the balance sheet, so assets = liabilities + equity by
construction; the check line proves it.
"""
from __future__ import annotations

from finance import engine


def bilan(a: dict, months: tuple[int, ...] = (12, 24)) -> list[dict]:
    r = engine.compute(a)
    plan = r["plan"]
    sv, pv = a["sales_vat_rate"] / 100, a["purchase_vat_rate"] / 100
    fixed_assets = r["capex_ht"] + r["fees"]
    out = []
    for m in months:
        rows = plan[:m]
        cum_dep = sum(x["dep"] for x in rows)
        receivables = sum(x["sales_ht"] * (1 + sv) for x in rows) - sum(x["collections"] for x in rows)
        payables = sum(x["var_cost"] * (1 + pv) for x in rows) - sum(x["suppliers"] for x in rows)
        # VAT on start-up purchases is already in vat_deductible of month 1 (engine.compute)
        vat_net = sum(x["vat_collected"] for x in rows) - sum(x["vat_deductible"] for x in rows) - sum(x["vat"] for x in rows)
        years = m // 12                       # complete financial years at this date
        tax_accrued = sum(r["pnl"][y]["tax"] for y in range(years))
        tax_payable = tax_accrued - sum(x["tax"] for x in rows)

        def ebt(x):
            return x["sales_ht"] - x["var_cost"] - r["monthly_fixed"] - x["dep"] - x["interest"]
        start = ((m - 1) // 12) * 12          # first month of the current financial year
        prior = sum(ebt(x) for x in rows[:start]) - sum(r["pnl"][y]["tax"] for y in range(start // 12))
        current = sum(ebt(x) for x in rows[start:]) - (r["pnl"][years - 1]["tax"] if m % 12 == 0 else 0.0)
        cash = rows[-1]["closing"]
        actif = [("Immobilisations brutes (y compris frais d'établissement)", fixed_assets),
                 ("Amortissements cumulés", -cum_dep),
                 ("Immobilisations financières (dépôt de garantie)", r["deposit"]),
                 ("Stocks", r["stock_ht"]),
                 ("Clients", receivables),
                 ("État, TVA à récupérer", max(0.0, -vat_net)),
                 ("Disponibilités", max(0.0, cash))]
        passif = [("Capital (apport)", a["budget"]),
                  ("Subventions d'investissement", a["grants"]),
                  ("Résultats antérieurs reportés", prior),
                  ("Résultat de l'exercice", current),
                  ("Emprunts", rows[-1]["loan_end"]),
                  ("Fournisseurs", payables),
                  ("État, impôt sur les sociétés à payer", tax_payable),
                  ("État, TVA à payer", max(0.0, vat_net)),
                  ("Concours bancaires (découvert)", max(0.0, -cash))]
        ta, tp = sum(v for _, v in actif), sum(v for _, v in passif)
        out.append({"month": m, "label": rows[-1]["label"], "actif": actif, "passif": passif,
                    "total_actif": ta, "total_passif": tp, "balanced": abs(ta - tp) < 0.5})
    return out


def _t(x: float) -> str:
    return f"{x:,.0f} TND".replace(",", " ")


def bilan_detail(a: dict, m: int) -> dict[str, dict]:
    """For each line of the balance sheet at month m: a plain explanation, the calculation with the real figures,
    and where the figures come from (documents, assumptions, other statements)."""
    r = engine.compute(a)
    rows = r["plan"][:m]
    sv, pv = a["sales_vat_rate"] / 100, a["purchase_vat_rate"] / 100
    label = rows[-1]["label"]
    sales_ttc = sum(x["sales_ht"] * (1 + sv) for x in rows)
    coll = sum(x["collections"] for x in rows)
    buys_ttc = sum(x["var_cost"] * (1 + pv) for x in rows)
    paid = sum(x["suppliers"] for x in rows)
    vat_c, vat_d, vat_p = (sum(x["vat_collected"] for x in rows), sum(x["vat_deductible"] for x in rows),
                           sum(x["vat"] for x in rows))
    inv = [i for i in a["investments"] if i.get("include", True)]
    capex = [i for i in inv if i["category"] != "stock"]
    principal = sum(x["principal"] for x in rows)
    years = m // 12
    y = r["pnl"][years - 1] if years else None
    dep_rows = [(d["label"], d["value"], d["rate"], sum(d[f"y{k}"] for k in range(1, years + 1))) for d in r["depreciation"]]
    src = a.get("sources", {})

    def origin(k, default="questionnaire"):
        v = src.get(k)
        return f"lu dans {v}" if v and v.endswith((".pdf", ".txt")) else ("écrit par le client" if v and v != "comptable"
                                                                         else "votre réponse" if v == "comptable" else default)
    return {
        "Immobilisations brutes (y compris frais d'établissement)": {
            "text": "Tout ce qui a été acheté pour durer (machines, mobilier, informatique, aménagements), au prix HT, "
                    "plus les frais de constitution de la société.",
            "calc": f"{len(capex)} biens = {_t(r['capex_ht'])} HT + frais de constitution {_t(r['fees'])} = {_t(r['capex_ht'] + r['fees'])}",
            "table": [{"Bien": i["label"], "Montant HT": _t(i["amount_ht"]), "Pièce source": i.get("source", "")} for i in capex],
            "goto": "docs"},
        "Amortissements cumulés": {
            "text": "La perte de valeur des biens avec le temps : chaque année, une partie du prix devient une charge.",
            "calc": f"Somme des dotations sur {years} an(s) = {_t(sum(d[3] for d in dep_rows))}",
            "table": [{"Bien": d[0], "Valeur HT": _t(d[1]), "Taux": f"{d[2]:.0%}", f"Cumul {years} an(s)": _t(d[3])} for d in dep_rows],
            "goto": "analysis"},
        "Immobilisations financières (dépôt de garantie)": {
            "text": "L'argent bloqué chez le bailleur : il sera rendu à la fin du bail, ce n'est pas une charge.",
            "calc": f"Dépôt de garantie = {_t(r['deposit'])} ({origin('deposit')})", "goto": "docs"},
        "Stocks": {
            "text": "Le stock de départ (matières, emballages…) acheté avant l'ouverture, au prix HT.",
            "calc": f"Stock de départ = {_t(r['stock_ht'])}",
            "table": [{"Article": i["label"], "Montant HT": _t(i["amount_ht"]), "Pièce source": i.get("source", "")}
                      for i in inv if i["category"] == "stock"], "goto": "docs"},
        "Clients": {
            "text": "Ce que les clients doivent encore : ventes déjà faites mais pas encore encaissées.",
            "calc": f"Ventes TTC jusqu'à {label} {_t(sales_ttc)} − encaissements reçus {_t(coll)} = {_t(sales_ttc - coll)} "
                    f"(délai clients : {int(a['client_payment_days'])} jours, {origin('client_payment_days')})",
            "goto": "quest"},
        "État, TVA à récupérer": {
            "text": "TVA payée sur les achats et pas encore récupérée sur la TVA des ventes.",
            "calc": f"TVA collectée {_t(vat_c)} − TVA déductible {_t(vat_d)} − TVA déjà reversée {_t(vat_p)} = {_t(vat_c - vat_d - vat_p)} "
                    "(négatif = à récupérer, positif = à payer)", "goto": "analysis"},
        "Disponibilités": {
            "text": "L'argent en banque à cette date : c'est la dernière ligne du plan de trésorerie.",
            "calc": f"Trésorerie fin {label} = {_t(rows[-1]['closing'])} (plan de trésorerie, mois {m})",
            "table": [{"Mois": x["label"], "Entrées": _t(x["inflow"]), "Sorties": _t(x["outflow"]), "Fin de mois": _t(x["closing"])}
                      for x in rows[-3:]], "goto": "analysis"},
        "Capital (apport)": {
            "text": "L'argent apporté par le créateur pour démarrer.",
            "calc": f"Apport = {_t(a['budget'])} ({origin('budget')})", "goto": "quest"},
        "Subventions d'investissement": {
            "text": "Aides reçues qui ne se remboursent pas.", "calc": f"Subventions = {_t(a['grants'])} ({origin('grants')})",
            "goto": "quest"},
        "Résultats antérieurs reportés": {
            "text": "Les bénéfices (ou pertes) des années précédentes, gardés dans l'entreprise.",
            "calc": " + ".join(f"année {k + 1} : {_t(r['pnl'][k]['net'])}" for k in range(max(0, years - 1))) or "Aucune année précédente",
            "goto": "analysis"},
        "Résultat de l'exercice": {
            "text": "Le bénéfice de l'année : c'est la dernière ligne du compte de résultat.",
            "calc": (f"CA {_t(y['sales'])} − coûts variables {_t(y['variable_costs'])} − charges fixes "
                     f"{_t(y['payroll'] + y['rent'] + y['marketing'] + y['other_fixed'])} − amortissements {_t(y['depreciation'])} "
                     f"− intérêts {_t(y['interest'])} − impôt {_t(y['tax'])} = {_t(y['net'])}") if y else "",
            "goto": "analysis"},
        "Emprunts": {
            "text": "Ce qui reste à rembourser à la banque.",
            "calc": f"Prêt {_t(a['loan_amount'])} ({origin('loan_amount')}) − capital déjà remboursé {_t(principal)} = "
                    f"{_t(a['loan_amount'] - principal)}", "goto": "quest"},
        "Fournisseurs": {
            "text": "Ce que l'entreprise doit encore à ses fournisseurs de matières.",
            "calc": f"Achats TTC {_t(buys_ttc)} − paiements faits {_t(paid)} = {_t(buys_ttc - paid)} "
                    f"(délai fournisseurs : {int(a['supplier_payment_days'])} jours)", "goto": "quest"},
        "État, impôt sur les sociétés à payer": {
            "text": "L'impôt de l'année, payé l'année suivante.",
            "calc": (f"Résultat avant impôt {_t(y['ebt'])} × {a['corporate_tax_rate']:.0%} = {_t(y['tax'])}"
                     + (" (exonéré : label Startup)" if a.get("label_startup") else "")) if y else "",
            "goto": "quest"},
        "État, TVA à payer": {
            "text": "TVA encaissée sur les ventes et pas encore reversée à l'État.",
            "calc": f"TVA collectée {_t(vat_c)} − TVA déductible {_t(vat_d)} − TVA déjà reversée {_t(vat_p)} = {_t(vat_c - vat_d - vat_p)}",
            "goto": "analysis"},
        "Concours bancaires (découvert)": {
            "text": "Si le compte est à découvert, le montant manquant apparaît ici.",
            "calc": f"Trésorerie fin {label} = {_t(rows[-1]['closing'])} : découvert = {_t(max(0, -rows[-1]['closing']))}",
            "goto": "analysis"},
    }
