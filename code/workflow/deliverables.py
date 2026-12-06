"""Documents produced for a file: each one is a table (CSV, editable by the accountant) + its PDF (what the client gets).

The accountant opens the table in the dashboard, corrects it, saves: the PDF is regenerated from his version. He ticks
which PDFs go to the client; the CSVs stay at the firm.
"""
from __future__ import annotations

import csv
import time
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import cm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from finance import statements
from ingestion.normalize import parse_amount

NOTE_FORECAST = ("Document prévisionnel d'aide à la décision, établi à partir d'hypothèses validées par le cabinet. "
                 "Il ne constitue ni des états financiers certifiés, ni un avis fiscal.")


def fmt(x, dec: int = 0) -> str:
    if x is None or x == "":
        return ""
    s = f"{x:,.{dec}f}".replace(",", " ").replace(".", ",")
    return "0" if s in ("-0", "-0,000") else s


def num(s) -> float:
    v = parse_amount(s) if s not in (None, "") else None
    return float(v) if v is not None else 0.0


_ARABIC_FONT = None


def _arabic_font():
    """A font with Arabic letters, if the machine has one (DejaVu, Arial, Tahoma)."""
    global _ARABIC_FONT
    if _ARABIC_FONT is None:
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        _ARABIC_FONT = ""
        for f in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/tahoma.ttf",
                  "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]:
            if Path(f).exists():
                pdfmetrics.registerFont(TTFont("ArabicPDF", f))
                _ARABIC_FONT = "ArabicPDF"
                break
    return _ARABIC_FONT


def pdf_text(v) -> str:
    """Arabic text is shaped and put in display order for the PDF (when the libraries are installed)."""
    v = str(v)
    if not any("\u0600" <= ch <= "\u06FF" for ch in v):
        return v
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        v = get_display(arabic_reshaper.reshape(v))
    except ImportError:
        pass
    font = _arabic_font()
    return f"<font name='{font}'>{v}</font>" if font else v


# ---- files --------------------------------------------------------------------------------
def read_table(csv_path: str) -> tuple[list[str], list[list[str]]]:
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f, delimiter=";"))
    return (rows[0], rows[1:]) if rows else ([], [])


def write_csv(path: Path, header: list[str], rows: list[list]) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        for r in rows:
            w.writerow(["" if v is None else v for v in r])


def table_pdf(path: Path, title: str, client: str, firm: str, header: list[str], rows: list[list[str]], note: str = "",
              warning: str = "") -> Path:
    wide = len(header) > 6
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=colors.HexColor("#0F4C5C"), fontSize=15)
    p = ParagraphStyle("p", parent=ss["BodyText"], fontSize=8.5, leading=11)
    small = ParagraphStyle("s", parent=p, fontSize=7, textColor=colors.HexColor("#555555"))
    cell = ParagraphStyle("c", parent=p, fontSize=7.2 if wide else 8, leading=9 if wide else 10)
    doc = SimpleDocTemplate(str(path), pagesize=landscape(A4) if wide else A4, leftMargin=1.4 * cm, rightMargin=1.4 * cm,
                            topMargin=1.2 * cm, bottomMargin=1.2 * cm)
    el = [Paragraph(pdf_text(title), h1), Paragraph(f"{pdf_text(client)} · {firm} · établi le {time.strftime('%d/%m/%Y')}", p),
          Spacer(1, 6)]
    if warning:
        el.append(Paragraph(f"<font color='#B91C1C'><b>⚠ {warning}</b></font>", p))
    numeric = [all((parse_amount(r[i]) is not None) or r[i] in ("", "—") for r in rows if i < len(r)) and i > 0
               for i in range(len(header))]
    data = [[Paragraph(f"<b>{h}</b>", cell) for h in header]]
    bold_rows = []
    for k, r in enumerate(rows, 1):
        is_total = str(r[0]).lower().startswith(("total", "besoin total", "écart")) or (len(r) > 1 and str(r[1]).lower().startswith("total"))
        if is_total:
            bold_rows.append(k)
        data.append([(str(v) if (i < len(numeric) and numeric[i]) else Paragraph((f"<b>{pdf_text(v)}</b>" if is_total else pdf_text(v)), cell))
                     for i, v in enumerate(r)])
    usable = (landscape(A4)[0] if wide else A4[0]) - 2.8 * cm
    first = 0.34 if len(header) <= 3 else 0.24
    widths = [usable * first] + [usable * (1 - first) / (len(header) - 1)] * (len(header) - 1)
    t = Table(data, colWidths=widths, repeatRows=1)
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F4C5C")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
             ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CBD5E1")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
             ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")])]
    style.append(("FONTSIZE", (0, 1), (-1, -1), 7.2 if wide else 8))
    for i, is_num in enumerate(numeric):
        if is_num:
            style.append(("ALIGN", (i, 1), (i, -1), "RIGHT"))
    for k in bold_rows:
        style += [("BACKGROUND", (0, k), (-1, k), colors.HexColor("#E2E8F0")), ("FONTNAME", (0, k), (-1, k), "Helvetica-Bold")]
    t.setStyle(TableStyle(style))
    # header cells are Paragraphs: make them white
    for c in data[0]:
        c.style = ParagraphStyle("hw", parent=cell, textColor=colors.white)
    el.append(t)
    if note:
        el += [Spacer(1, 8), Paragraph(note, small)]
    doc.build(el)
    return path


# ---- checks run again on the accountant's version ------------------------------------------
def consistency(key: str, header: list[str], rows: list[list[str]]) -> str:
    """Empty string if fine, otherwise a warning shown on screen and printed on the PDF."""
    if key == "bilan":
        msgs = []
        for col in range(2, len(header)):
            actif = sum(num(r[col]) for r in rows if r[0] == "Actif")
            passif = sum(num(r[col]) for r in rows if r[0] == "Passif")
            if abs(actif - passif) > 1:
                msgs.append(f"{header[col]} : actif {fmt(actif)} ≠ passif {fmt(passif)}")
        return "Bilan déséquilibré après modification — " + " ; ".join(msgs) if msgs else ""
    if key == "balance":
        d_, c_ = sum(num(r[2]) for r in rows if r[0] != "Total"), sum(num(r[3]) for r in rows if r[0] != "Total")
        return "" if abs(d_ - c_) < 0.01 else f"Balance déséquilibrée : débit {fmt(d_, 3)} ≠ crédit {fmt(c_, 3)}"
    if key in ("journal", "ventes", "banque"):
        by_piece = {}
        for r in rows:
            d = by_piece.setdefault(r[2], [0.0, 0.0])
            d[0] += num(r[5])
            d[1] += num(r[6])
        bad = [f"{k} (débit {fmt(v[0], 3)} ≠ crédit {fmt(v[1], 3)})" for k, v in by_piece.items() if abs(v[0] - v[1]) > 0.001]
        return "Écritures déséquilibrées : " + " ; ".join(bad) if bad else ""
    return ""


def recompute_totals(key: str, header: list[str], rows: list[list[str]]) -> list[list[str]]:
    """Total lines are recalculated from the lines the accountant edited."""
    if key == "bilan":
        rows = [r for r in rows if not str(r[1]).startswith("Total")]
        out = []
        for side in ("Actif", "Passif"):
            part = [r for r in rows if r[0] == side]
            out += part + [[side, f"Total {side.lower()}"] + [fmt(sum(num(r[c]) for r in part)) for c in range(2, len(header))]]
        return out
    return rows


# ---- forecast documents -----------------------------------------------------------------------
def build_forecast(folder: Path, client: str, firm: str, version: int, a: dict, r: dict, full_pdf: str, full_csv: str,
                   wants_bilan: bool) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    v = f"v{version}"
    tables = []
    fin = [["Investissements HT", fmt(r["capex_ht"])], ["TVA sur investissements (avance)", fmt(r["capex_vat"])],
           ["Frais de constitution", fmt(r["fees"])], ["Stock de départ TTC", fmt(r["stock_ht"] + r["stock_vat"])],
           ["Dépôt de garantie", fmt(r["deposit"])], [f"BFR ({r['bfr_months']} mois de charges)", fmt(r["bfr"])],
           ["Besoin total", fmt(r["total_need"])], ["Apport personnel", fmt(r["budget"])], ["Prêt", fmt(r["loan"])],
           ["Subventions", fmt(r["grants"])], ["Écart à financer", fmt(max(0, r["gap"]))]]
    tables.append(("financement", "Plan de financement initial", ["Poste", "Montant (TND)"], fin, False))
    pl_keys = [("sales", "Chiffre d'affaires HT"), ("variable_costs", "Coûts variables"), ("margin", "Marge sur coûts variables"),
               ("payroll", "Salaires et charges sociales"), ("rent", "Loyer"), ("marketing", "Marketing"),
               ("other_fixed", "Autres charges fixes"), ("ebitda", "Excédent brut d'exploitation"),
               ("depreciation", "Dotations aux amortissements"), ("interest", "Charges financières"),
               ("ebt", "Résultat avant impôt"), ("tax", "Impôt sur les sociétés"), ("net", "Résultat net"),
               ("cash_flow", "Capacité d'autofinancement")]
    tables.append(("resultat", "Compte de résultat prévisionnel", ["Poste", "Année 1", "Année 2", "Année 3"],
                   [[lbl] + [fmt(y[k]) for y in r["pnl"]] for k, lbl in pl_keys], False))
    tables.append(("tresorerie", "Plan de trésorerie mensuel",
                   ["Mois", "Encaissements", "Financement", "Démarrage", "Fournisseurs", "Salaires", "Loyer TTC", "Prêt",
                    "TVA", "Trésorerie fin de mois"],
                   [[m["label"], fmt(m["collections"]), fmt(m["financing"]), fmt(m["initial_spend"]), fmt(m["suppliers"]),
                     fmt(m["payroll"]), fmt(m["rent"]), fmt(m["loan"]), fmt(m["vat"]), fmt(m["closing"])]
                    for m in r["plan"][:r["horizon"]]], False))
    bl = statements.bilan(a, (12, 24))
    head = ["Rubrique", "Poste"] + [f"Au {b['label']}" for b in bl]
    rows = []
    for side in ("actif", "passif"):
        for i, (lbl, _) in enumerate(bl[0][side]):
            rows.append([side.capitalize(), lbl] + [fmt(b[side][i][1]) for b in bl])
        rows.append([side.capitalize(), f"Total {side}"] + [fmt(b[f"total_{side}"]) for b in bl])
    tables.append(("bilan", "Bilan prévisionnel", head, rows, wants_bilan))
    out = [{"key": "complet", "title": "Dossier prévisionnel complet", "pdf": full_pdf, "csv": full_csv, "send": True,
            "editable": False, "note": "Calculé à partir des hypothèses : pour le changer, modifiez les hypothèses."}]
    for key, title, header, rows_, send in tables:
        csv_p, pdf_p = folder / f"{key}_{v}.csv", folder / f"{key}_{v}.pdf"
        write_csv(csv_p, header, rows_)
        table_pdf(pdf_p, f"{title} — {client}", client, firm, header, rows_, NOTE_FORECAST)
        out.append({"key": key, "title": title, "csv": str(csv_p), "pdf": str(pdf_p), "send": send, "editable": True,
                    "edited": False, "note": ""})
    return out


# ---- invoice documents ------------------------------------------------------------------------
def build_invoices(folder: Path, client: str, firm: str, docs: list[dict], accounts: dict, unmask) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    journal, recap = [], []
    for d in docs:
        f = d["fields"]
        if d["status"] in ("ILLISIBLE",) or f.get("doc_type") != "facture":
            continue
        supplier = unmask(f.get("supplier") or "")
        status = {"OK": "enregistrée", "ANOMALIE": "enregistrée, mention à vérifier", "DOUBLON": "doublon : non enregistrée",
                  "INCOHERENT": "totaux incohérents : à corriger", "ECARTE": "écartée"}.get(d["status"], d["status"])
        ht = sum(num(x) for x in (f.get("ht_by_rate") or {}).values())
        tva = sum(num(x) for x in (f.get("vat_by_rate") or {}).values())
        recap.append([f.get("doc_number") or d["filename"], f.get("date") or "", supplier, fmt(ht, 3), fmt(tva, 3),
                      f.get("total_ttc") or "", status])
        if d["status"] not in ("OK", "ANOMALIE"):
            continue
        piece, date, lib = f.get("doc_number") or d["filename"], f.get("date") or "", f"Facture {f.get('doc_number') or ''} {supplier}"
        fodec = num(f.get("fodec"))
        journal.append([date, "ACH", piece, accounts["achats"], lib, fmt(ht + fodec, 3), ""])
        for rate, amount in (f.get("vat_by_rate") or {}).items():
            journal.append([date, "ACH", piece, accounts["tva"], f"TVA déductible {rate} %", fmt(num(amount), 3), ""])
        if num(f.get("timbre")):
            journal.append([date, "ACH", piece, accounts["timbre"], "Droit de timbre", fmt(num(f.get("timbre")), 3), ""])
        journal.append([date, "ACH", piece, f"{accounts['fournisseurs']}", f"Fournisseur {supplier}", "",
                        fmt(num(f.get("total_ttc")), 3)])
    out = []
    for key, title, header, rows, send, note in [
        ("journal", "Journal des achats (écritures)", ["Date", "Journal", "N° pièce", "Compte", "Libellé", "Débit", "Crédit"],
         journal, False, "Comptes proposés par défaut (Paramètres) : à vérifier avant import dans le logiciel comptable."),
        ("recap", "Récapitulatif des factures reçues", ["N° facture", "Date", "Fournisseur", "HT", "TVA", "TTC", "Traitement"],
         recap, True, "")]:
        csv_p, pdf_p = folder / f"{key}.csv", folder / f"{key}.pdf"
        write_csv(csv_p, header, rows)
        table_pdf(pdf_p, f"{title} — {client}", client, firm, header, rows, note, consistency(key, header, rows))
        out.append({"key": key, "title": title, "csv": str(csv_p), "pdf": str(pdf_p), "send": send, "editable": True,
                    "edited": False, "note": note})
    return out


# ---- monthly bookkeeping: purchases, sales, bank, trial balance, VAT, bank reconciliation -----------------------
JOURNAL_HEADER = ["Date", "Journal", "N° pièce", "Compte", "Libellé", "Débit", "Crédit"]


def _match_bank(ops: list[dict], invoices: list[dict]) -> list[tuple[dict, dict | None]]:
    """Each bank movement → the invoice with the same TTC (money in ↔ sales, money out ↔ purchases), used once."""
    used, out = set(), []
    for op in ops:
        amount = num(op.get("credit")) or num(op.get("debit"))
        side = "facture_vente" if num(op.get("credit")) else "facture"
        inv = next((i for i in invoices if i["id"] not in used and i["doc_type"] == side
                    and abs(num(i["fields"].get("total_ttc")) - amount) < 0.01), None)
        if inv:
            used.add(inv["id"])
        out.append((op, inv))
    return out


def build_bookkeeping(folder: Path, client: str, firm: str, docs: list[dict], acc: dict, unmask) -> list[dict]:
    folder.mkdir(parents=True, exist_ok=True)
    usable = [d for d in docs if d["status"] in ("OK", "ANOMALIE") and not d.get("replaced_by")]
    buys = [d for d in usable if d["doc_type"] == "facture"]
    sales = [d for d in usable if d["doc_type"] == "facture_vente"]
    bank = next((d for d in usable if d["doc_type"] == "releve_bancaire"), None)
    ach, ven, ban, recap = [], [], [], []
    vat_d, vat_c, timbre_c = {}, {}, 0.0
    for d in docs:
        f = d["fields"]
        if f.get("doc_type") not in ("facture", "facture_vente") and d["doc_type"] not in ("facture", "facture_vente"):
            continue
        status = {"OK": "enregistrée", "ANOMALIE": "enregistrée, mention à vérifier", "DOUBLON": "doublon : non enregistrée",
                  "INCOHERENT": "totaux incohérents : à corriger", "ECARTE": "écartée"}.get(d["status"], d["status"])
        tiers = (unmask(f.get("client") or "").split("—")[0].strip() if d["doc_type"] == "facture_vente"
                 else unmask(f.get("supplier") or ""))
        recap.append([("Vente" if d["doc_type"] == "facture_vente" else "Achat"), f.get("doc_number") or d["filename"],
                      f.get("date") or "", tiers,
                      fmt(sum(num(x) for x in (f.get("ht_by_rate") or {}).values()), 3), f.get("total_ttc") or "", status])
    for d in buys:
        f = d["fields"]
        sup, piece, date = unmask(f.get("supplier") or ""), f.get("doc_number") or d["filename"], f.get("date") or ""
        ht = sum(num(x) for x in (f.get("ht_by_rate") or {}).values()) + num(f.get("fodec"))
        ach.append([date, "ACH", piece, acc["achats"], f"Facture {piece} {sup}", fmt(ht, 3), ""])
        for rate, amount in (f.get("vat_by_rate") or {}).items():
            ach.append([date, "ACH", piece, acc["tva"], f"TVA déductible {rate} %", fmt(num(amount), 3), ""])
            vat_d[rate] = vat_d.get(rate, [0.0, 0.0])
            vat_d[rate][0] += num((f.get("ht_by_rate") or {}).get(rate))
            vat_d[rate][1] += num(amount)
        if num(f.get("timbre")):
            ach.append([date, "ACH", piece, acc["timbre"], "Droit de timbre", fmt(num(f.get("timbre")), 3), ""])
        ach.append([date, "ACH", piece, acc["fournisseurs"], f"Fournisseur {sup}", "", fmt(num(f.get("total_ttc")), 3)])
    for d in sales:
        f = d["fields"]
        cli = unmask(f.get("client") or "").split("—")[0].strip() or "client"
        piece, date = f.get("doc_number") or d["filename"], f.get("date") or ""
        ven.append([date, "VTE", piece, acc["clients"], f"Client {cli}", fmt(num(f.get("total_ttc")), 3), ""])
        ven.append([date, "VTE", piece, acc["ventes"], f"Facture {piece}", "",
                    fmt(sum(num(x) for x in (f.get("ht_by_rate") or {}).values()), 3)])
        for rate, amount in (f.get("vat_by_rate") or {}).items():
            ven.append([date, "VTE", piece, acc["tva_collectee"], f"TVA collectée {rate} %", "", fmt(num(amount), 3)])
            vat_c[rate] = vat_c.get(rate, [0.0, 0.0])
            vat_c[rate][0] += num((f.get("ht_by_rate") or {}).get(rate))
            vat_c[rate][1] += num(amount)
        if num(f.get("timbre")):
            ven.append([date, "VTE", piece, acc["timbre_collecte"], "Droit de timbre collecté", "", fmt(num(f.get("timbre")), 3)])
            timbre_c += num(f.get("timbre"))
    rappro = []
    if bank:
        ops = (bank["fields"].get("bank") or {}).get("ops") or []
        for op, inv in _match_bank(ops, buys + sales):
            amount = num(op.get("credit")) or num(op.get("debit"))
            incoming = bool(num(op.get("credit")))
            piece = f"BQ-{op.get('date', '')}"
            if inv:
                counter = acc["clients"] if incoming else acc["fournisseurs"]
                lib = f"{'Encaissement' if incoming else 'Paiement'} facture {inv['fields'].get('doc_number')}"
            else:
                counter, lib = acc["attente"], f"{op.get('label')} (à identifier)"
            if incoming:
                ban += [[op.get("date"), "BQ", piece, acc["banque"], lib, fmt(amount, 3), ""],
                        [op.get("date"), "BQ", piece, counter, lib, "", fmt(amount, 3)]]
            else:
                ban += [[op.get("date"), "BQ", piece, counter, lib, fmt(amount, 3), ""],
                        [op.get("date"), "BQ", piece, acc["banque"], lib, "", fmt(amount, 3)]]
            rappro.append([op.get("date") or "", op.get("label") or "", ("+" if incoming else "−") + fmt(amount, 3),
                           (inv["fields"].get("doc_number") if inv else "—"),
                           "✓ rapproché" if inv else "✗ à identifier (compte d'attente)"])
        matched = {inv["id"] for _, inv in _match_bank(ops, buys + sales) if inv}
        for d in buys + sales:
            if d["id"] not in matched:
                rappro.append([d["fields"].get("date") or "", f"Facture {d['fields'].get('doc_number')} "
                               f"({'vente' if d['doc_type'] == 'facture_vente' else 'achat'})",
                               d["fields"].get("total_ttc") or "", d["fields"].get("doc_number") or "",
                               "en attente : pas encore " + ("encaissée" if d["doc_type"] == "facture_vente" else "payée")])
    # trial balance
    totals = {}
    for r in ach + ven + ban:
        t = totals.setdefault(r[3], [0.0, 0.0])
        t[0] += num(r[5])
        t[1] += num(r[6])
    names = {acc["achats"]: "Achats", acc["tva"]: "TVA déductible", acc["timbre"]: "Impôts et taxes (timbre)",
             acc["fournisseurs"]: "Fournisseurs", acc["ventes"]: "Ventes", acc["tva_collectee"]: "TVA collectée",
             acc["timbre_collecte"]: "Timbre collecté à reverser", acc["clients"]: "Clients", acc["banque"]: "Banque",
             acc["attente"]: "Compte d'attente (à identifier)"}
    bal = [[k, names.get(k, ""), fmt(v[0], 3), fmt(v[1], 3), fmt(max(0, v[0] - v[1]), 3), fmt(max(0, v[1] - v[0]), 3)]
           for k, v in sorted(totals.items())]
    td, tc = sum(v[0] for v in totals.values()), sum(v[1] for v in totals.values())
    bal.append(["Total", "", fmt(td, 3), fmt(tc, 3), "", ""])
    # VAT pre-return
    tva = []
    for rate, (base, amount) in sorted(vat_c.items()):
        tva.append([f"TVA collectée {rate} %", fmt(base, 3), fmt(amount, 3)])
    for rate, (base, amount) in sorted(vat_d.items()):
        tva.append([f"TVA déductible sur achats {rate} %", fmt(base, 3), fmt(amount, 3)])
    net = sum(a for _, a in vat_c.values()) - sum(a for _, a in vat_d.values())
    tva.append(["Total TVA collectée", "", fmt(sum(a for _, a in vat_c.values()), 3)])
    tva.append(["Total TVA déductible", "", fmt(sum(a for _, a in vat_d.values()), 3)])
    tva.append(["TVA à payer" if net >= 0 else "Crédit de TVA à reporter", "", fmt(abs(net), 3)])
    tva.append(["Droit de timbre collecté sur les factures de vente", "", fmt(timbre_c, 3)])
    specs = [
        ("journal", "Journal des achats", JOURNAL_HEADER, ach, False, "Comptes proposés par défaut (Paramètres) : à vérifier."),
        ("ventes", "Journal des ventes", JOURNAL_HEADER, ven, False, "Comptes proposés par défaut (Paramètres) : à vérifier."),
        ("banque", "Journal de banque", JOURNAL_HEADER, ban, False,
         "Mouvements sans facture correspondante : compte d'attente, à identifier par le comptable."),
        ("balance", "Balance des comptes", ["Compte", "Intitulé", "Total débit", "Total crédit", "Solde débiteur",
                                            "Solde créditeur"], bal, False, "Balance issue des journaux du mois."),
        ("tva", "Pré-déclaration de TVA du mois", ["Ligne", "Base HT", "Montant"], tva, True,
         "Brouillon à reporter sur la déclaration mensuelle : retenues à la source, TFP, FOPROLOS et autres taxes non "
         "incluses. À valider par le cabinet avant dépôt."),
        ("rapprochement", "Rapprochement bancaire", ["Date", "Libellé", "Montant", "Pièce", "Statut"], rappro, False,
         "Rapprochement automatique par montant TTC : à confirmer."),
        ("recap", "Récapitulatif des factures du mois", ["Type", "N° facture", "Date", "Tiers", "HT", "TTC", "Traitement"],
         recap, True, ""),
    ]
    out = []
    for key, title, header, rows, send, note in specs:
        if not rows or (key == "banque" and not bank) or (key == "rapprochement" and not bank) or (key == "ventes" and not sales) \
                or (key == "tva" and not (vat_c or vat_d)):
            continue
        csv_p, pdf_p = folder / f"{key}.csv", folder / f"{key}.pdf"
        write_csv(csv_p, header, rows)
        table_pdf(pdf_p, f"{title} — {client}", client, firm, header, rows, note, consistency(key, header, rows))
        out.append({"key": key, "title": title, "csv": str(csv_p), "pdf": str(pdf_p), "send": send, "editable": True,
                    "edited": False, "note": note})
    return out


def save_edit(deliv: dict, header: list[str], rows: list[list[str]], client: str, firm: str) -> str:
    """The accountant's version replaces the table; the PDF is regenerated. Returns a warning ('' if consistent)."""
    rows = [[("" if v is None else str(v)) for v in r] for r in rows if any(str(v or "").strip() for v in r)]
    rows = recompute_totals(deliv["key"], header, rows)
    warn = consistency(deliv["key"], header, rows)
    write_csv(Path(deliv["csv"]), header, rows)
    table_pdf(Path(deliv["pdf"]), f"{deliv['title']} — {client}", client, firm, header, rows,
              NOTE_FORECAST if deliv["key"] in ("financement", "resultat", "tresorerie", "bilan") else deliv.get("note", ""), warn)
    return warn
