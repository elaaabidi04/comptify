"""Outputs generated locally: the prévisionnel PDF and the CSV export for the accounting software."""
from __future__ import annotations

import csv
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from finance.engine import CATEGORIES
from ingestion.normalize import parse_amount


def _m(x) -> str:
    if x is None:
        return "—"
    return f"{x:,.0f}".replace(",", " ")


def _table(data, widths=None, header=True):
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0)
    style = [("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#bbbbbb")),
             ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
    if header:
        style += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1f4e79")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                  ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8)]
    t.setStyle(TableStyle(style))
    return t


def forecast_pdf(path: Path, client_name: str, firm: str, version: int, a: dict, r: dict, incentives: list[dict],
                 unconfirmed: list[str] | None = None) -> Path:
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=colors.HexColor("#1f4e79"), fontSize=16)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=colors.HexColor("#1f4e79"), fontSize=12)
    p = ParagraphStyle("p", parent=ss["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("s", parent=p, fontSize=7.5, textColor=colors.HexColor("#555555"))
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=1.6 * cm, rightMargin=1.6 * cm,
                            topMargin=1.4 * cm, bottomMargin=1.4 * cm)
    el = [Paragraph(f"Dossier prévisionnel — {client_name}", h1),
          Paragraph(f"{firm} · version {version} · activité : {a.get('activity') or '—'} · {a.get('city') or ''} · "
                    f"démarrage {a['start_date']}", p),
          Paragraph("<b>Document prévisionnel d'aide à la décision</b>, établi à partir d'hypothèses listées en section 7. "
                    "Il ne constitue ni des états financiers certifiés, ni un avis fiscal. Les montants sont calculés par le "
                    "moteur du cabinet et validés par le comptable.", small), Spacer(1, 8)]

    el.append(Paragraph("1. Synthèse", h2))
    neg = f"mois {r['first_negative_month']} ({r['first_negative_label']})" if r["first_negative_month"] else "aucun sur l'horizon"
    el.append(_table([
        ["Indicateur", "Valeur (TND)"],
        ["Besoin total de démarrage", _m(r["total_need"])],
        ["Ressources (apport + prêts + subventions)", _m(r["resources"])],
        ["Écart à financer", _m(max(0, r["gap"]))],
        ["Premier mois de trésorerie négative", neg],
        ["Point bas de trésorerie", f"{_m(r['min_cash'])} ({r['min_cash_label']})"],
        ["Seuil de rentabilité annuel (CA HT)", _m(r["breakeven_annual"])],
        ["Seuil en unités par mois", _m(r["breakeven_units_month"])],
    ], widths=[11 * cm, 5 * cm]))
    if r["flags"]:
        el.append(Spacer(1, 6))
        el.append(Paragraph("<b>Points d'attention</b>", p))
        for f in r["flags"]:
            el.append(Paragraph(f"• {f['text']}", p))

    el.append(Paragraph("2. Plan de financement initial", h2))
    rows = [["Besoins", "Montant", "Ressources", "Montant"]]
    needs = [("Investissements HT", r["capex_ht"]), ("TVA sur investissements (avance)", r["capex_vat"]),
             ("Frais de constitution", r["fees"]), ("Stock de départ TTC", r["stock_ht"] + r["stock_vat"]),
             ("Dépôt de garantie", r["deposit"]), (f"BFR ({r['bfr_months']} mois de charges)", r["bfr"])]
    res = [("Apport personnel", r["budget"]), ("Prêt", r["loan"]), ("Subventions", r["grants"]),
           ("Écart à financer", max(0, r["gap"]))]
    for i in range(max(len(needs), len(res))):
        n_ = needs[i] if i < len(needs) else ("", None)
        s_ = res[i] if i < len(res) else ("", None)
        rows.append([n_[0], _m(n_[1]) if n_[0] else "", s_[0], _m(s_[1]) if s_[0] else ""])
    rows.append(["Total", _m(r["total_need"]), "Total", _m(r["total_need"])])
    el.append(_table(rows, widths=[6 * cm, 2.5 * cm, 5 * cm, 2.5 * cm]))

    el.append(Paragraph("3. Investissements et amortissements", h2))
    rows = [["Bien", "Catégorie", "Valeur HT", "Taux", "An 1", "An 2", "An 3"]]
    for d in r["depreciation"]:
        rows.append([d["label"][:38], d["category"][:28], _m(d["value"]), f"{d['rate']:.1%}", _m(d["y1"]), _m(d["y2"]), _m(d["y3"])])
    el.append(_table(rows, widths=[5.2 * cm, 4.3 * cm, 1.8 * cm, 1.3 * cm, 1.3 * cm, 1.3 * cm, 1.3 * cm]))
    if a["loan_amount"]:
        el.append(Spacer(1, 4))
        el.append(Paragraph(f"Prêt simulé : {_m(a['loan_amount'])} TND à {a['loan_rate']:.1%} sur {a['loan_years']} ans, "
                            f"différé de {a['loan_deferral_months']} mois (remplacé par l'échéancier réel de la banque).", p))

    el.append(Paragraph("4. Compte de résultat prévisionnel", h2))
    rows = [["(TND)", "Année 1", "Année 2", "Année 3"]]
    for key, lbl in [("sales", "Chiffre d'affaires HT"), ("variable_costs", "Coûts variables"), ("margin", "Marge sur coûts variables"),
                     ("payroll", "Salaires et charges"), ("rent", "Loyer"), ("marketing", "Marketing"), ("other_fixed", "Autres charges fixes"),
                     ("ebitda", "Excédent brut d'exploitation"), ("depreciation", "Dotations aux amortissements"),
                     ("interest", "Charges financières"), ("ebt", "Résultat avant impôt"), ("tax", "Impôt sur les sociétés"),
                     ("net", "Résultat net"), ("cash_flow", "Cash-flow (résultat net + amortissements)")]:
        rows.append([lbl] + [_m(y[key]) for y in r["pnl"]])
    el.append(_table(rows, widths=[8 * cm, 2.6 * cm, 2.6 * cm, 2.6 * cm]))
    if a.get("bank_file"):
        tri = f"{r['tri']:.1%}" if r["tri"] is not None else "non calculable"
        el.append(Spacer(1, 4))
        el.append(Paragraph(f"VAN à {a['discount_rate']:.0%} sur 3 ans : <b>{_m(r['van'])} TND</b> · TRI : <b>{tri}</b>", p))

    el.append(PageBreak())
    el.append(Paragraph("5. Plan de trésorerie mensuel (TTC)", h2))
    rows = [["Mois", "Ouverture", "Encaiss.", "Financ.", "Démarrage", "Fournis.", "Salaires", "Loyer", "Prêt", "TVA", "Autres", "Clôture"]]
    for pl in r["plan"][:r["horizon"]]:
        rows.append([pl["label"], _m(pl["opening"]), _m(pl["collections"]), _m(pl["financing"]), _m(pl["initial_spend"]),
                     _m(pl["suppliers"]), _m(pl["payroll"]), _m(pl["rent"]), _m(pl["loan"]), _m(pl["vat"]),
                     _m(pl["marketing"] + pl["other"] + pl["tax"]), _m(pl["closing"])])
    t = _table(rows, widths=[1.3 * cm] + [1.4 * cm] * 11)
    for i, pl in enumerate(r["plan"][:r["horizon"]], start=1):
        if pl["closing"] < 0:
            t.setStyle(TableStyle([("BACKGROUND", (-1, i), (-1, i), colors.HexColor("#f8d7da"))]))
    el.append(t)

    el.append(Paragraph("6. Incitations et financements possibles", h2))
    for it in incentives:
        if it["applies"]:
            el.append(Paragraph(f"• <b>{it['name']}</b> — {it['detail']} <i>({it['status']} ; source : {it['source']})</i>", p))

    el.append(Paragraph("7. Hypothèses et sources", h2))
    hyp = [["Hypothèse", "Valeur", "Source"]]
    src = a.get("sources", {})
    for key, lbl, val in [
        ("budget", "Apport", _m(a["budget"])), ("unit_price_ht", "Prix unitaire HT", f"{a['unit_price_ht']:.3f}"),
        ("monthly_volume", "Volume mensuel cible", _m(a["target_monthly_volume"])),
        ("variable_cost_rate", "Coûts variables", f"{a['variable_cost_rate']:.0%} du prix"),
        ("client_payment_days", "Délai de paiement clients", f"{a['client_payment_days']:.0f} jours"),
        ("rent", "Loyer mensuel HT", _m(a["monthly_rent_ht"])),
        ("staff", "Salariés", ", ".join(f"{s['count']} × {s['gross_monthly']:.0f} brut" for s in a["staff"]) or "—"),
        ("marketing", "Marketing mensuel", _m(a["marketing_monthly"])),
        ("ramp", "Montée en charge", f"{a['ramp_start']:.0%} du volume au mois 1, 100 % au mois {a['ramp_months']}")]:
        hyp.append([lbl, val, src.get(key, src.get({"monthly_volume": "monthly_volume", "rent": "rent"}.get(key, key), "hypothèse du cabinet"))])
    el.append(_table(hyp, widths=[5 * cm, 5 * cm, 6 * cm]))
    el.append(Spacer(1, 6))
    for n in r["notes"]:
        el.append(Paragraph(f"Note : {n}", small))
    if unconfirmed:
        el.append(Paragraph("Paramètres encore à confirmer par le comptable : " + " ; ".join(unconfirmed), small))
    el.append(Paragraph("Prévisionnel préparé avec l'assistance d'un agent IA et validé par le comptable. "
                        "Les montants sont calculés par le moteur de calcul du cabinet, jamais par l'IA.", small))
    doc.build(el)
    return path


def csv_export(path: Path, docs: list[dict], columns: list[list[str]], unmask) -> Path:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow([c[0] for c in columns])
        for d in docs:
            fl = d.get("fields") or {}
            row = {"date": fl.get("date"), "journal": "ACH" if fl.get("doc_type") == "facture" else "",
                   "doc_number": fl.get("doc_number"), "supplier": unmask(fl.get("supplier") or ""),
                   "supplier_tax_id": unmask(fl.get("supplier_tax_id") or ""), "fodec": fl.get("fodec") or "",
                   "timbre": fl.get("timbre") or "", "total_ttc": fl.get("total_ttc"), "status": d["status"]}
            for rate in ("19", "13", "7"):
                row[f"ht_{rate}"] = (fl.get("ht_by_rate") or {}).get(rate, "")
                row[f"vat_{rate}"] = (fl.get("vat_by_rate") or {}).get(rate, "")
            w.writerow([row.get(c[1], "") for c in columns])
    return path


def forecast_csv(path: Path, client_name: str, version: int, a: dict, r: dict) -> Path:
    """For the accountant (not sent to the client): every figure of the forecast, one line per value, Excel-ready."""
    def n(x):
        return "" if x is None else f"{x:.3f}".replace(".", ",")
    rows = [("Synthèse", "Besoin total de démarrage", "", r["total_need"]), ("Synthèse", "Ressources", "", r["resources"]),
            ("Synthèse", "Écart à financer", "", max(0, r["gap"])), ("Synthèse", "Seuil de rentabilité annuel HT", "", r["breakeven_annual"]),
            ("Synthèse", "Seuil en ventes par mois", "", r["breakeven_units_month"]),
            ("Synthèse", "Point bas de trésorerie", r["min_cash_label"], r["min_cash"])]
    for lbl, v in [("Investissements HT", r["capex_ht"]), ("TVA sur investissements", r["capex_vat"]), ("Frais de constitution", r["fees"]),
                   ("Stock de départ HT", r["stock_ht"]), ("TVA sur stock", r["stock_vat"]), ("Dépôt de garantie", r["deposit"]),
                   ("BFR", r["bfr"]), ("Apport", r["budget"]), ("Prêt", r["loan"]), ("Subventions", r["grants"])]:
        rows.append(("Plan de financement", lbl, "", v))
    for dline in r["depreciation"]:
        rows.append(("Immobilisations", f"{dline['label']} ({dline['category']}, {dline['rate']:.0%})", "Valeur HT", dline["value"]))
        for y in (1, 2, 3):
            rows.append(("Amortissements", dline["label"], f"Année {y}", dline[f"y{y}"]))
    for y in r["pnl"]:
        for key, lbl in [("sales", "Chiffre d'affaires HT"), ("variable_costs", "Coûts variables"), ("margin", "Marge sur coûts variables"),
                         ("payroll", "Salaires et charges"), ("rent", "Loyer"), ("marketing", "Marketing"), ("other_fixed", "Autres charges fixes"),
                         ("ebitda", "Excédent brut d'exploitation"), ("depreciation", "Dotations aux amortissements"),
                         ("interest", "Charges financières"), ("ebt", "Résultat avant impôt"), ("tax", "Impôt sur les sociétés"),
                         ("net", "Résultat net"), ("cash_flow", "Capacité d'autofinancement")]:
            rows.append(("Compte de résultat", lbl, f"Année {y['year']}", y[key]))
    for m in r["plan"][:r["horizon"]]:
        for key, lbl in [("collections", "Encaissements"), ("financing", "Financement"), ("initial_spend", "Dépenses de démarrage"),
                         ("suppliers", "Fournisseurs"), ("payroll", "Salaires et charges"), ("rent", "Loyer TTC"), ("loan", "Échéance de prêt"),
                         ("vat", "TVA reversée"), ("closing", "Trésorerie fin de mois")]:
            rows.append(("Trésorerie", lbl, m["label"], m[key]))
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(["Client", "Version", "Section", "Poste", "Période", "Montant (TND)"])
        for sec, lbl, per, v in rows:
            w.writerow([client_name, f"v{version}", sec, lbl, per, n(v)])
    return path


__all__ = ["forecast_pdf", "forecast_csv", "csv_export", "CATEGORIES", "parse_amount"]
