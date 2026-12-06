"""Deterministic checks (Python + Decimal). The LLM never decides whether a document is valid.

Status priority: ILLISIBLE > DOUBLON > INCOHERENT > EXPIRE > ANOMALIE > OK
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from ingestion.normalize import money, parse_amount, parse_date

PRIORITY = ["ILLISIBLE", "DOUBLON", "INCOHERENT", "EXPIRE", "ANOMALIE", "OK"]
INVOICE_TYPES = ("devis", "proforma", "facture", "facture_vente")
MANDATORY = {
    "facture": ["supplier", "supplier_tax_id", "doc_number", "date", "total_ttc"],
    "facture_vente": ["supplier", "supplier_tax_id", "doc_number", "date", "total_ttc"],
    "devis": ["supplier", "supplier_tax_id", "doc_number", "date", "total_ttc"],
    "proforma": ["supplier", "supplier_tax_id", "doc_number", "date", "total_ttc"],
}
FIELD_FR = {"supplier": "fournisseur", "supplier_tax_id": "matricule fiscal du fournisseur",
            "doc_number": "numéro", "date": "date", "total_ttc": "total TTC"}


def _check(name: str, passed: bool, detail: str, status_if_fail: str) -> dict:
    return {"check": name, "passed": passed, "detail": detail, "status_if_fail": status_if_fail}


def check_document(fields: dict, settings: dict, today: date) -> list[dict]:
    tol = Decimal(str(settings.get("amount_tolerance", "0.010")))
    allowed_rates = {str(r) for r in settings.get("vat_rates", [19, 13, 7])}
    fodec_rate = Decimal(str(settings.get("fodec_rate", 1)))
    dtype = fields.get("doc_type", "autre")
    res: list[dict] = []

    for issue in fields.get("issues", []):
        if "IA" in issue or "AI" in issue:
            res.append(_check("instructions_cachees", False, issue, "ANOMALIE"))

    if dtype in INVOICE_TYPES:
        missing = [FIELD_FR[f] for f in MANDATORY[dtype] if not fields.get(f)]
        res.append(_check("mentions_obligatoires", not missing,
                          "Toutes présentes" if not missing else "Manquant : " + ", ".join(missing), "ANOMALIE"))

        # line arithmetic
        bad_lines = []
        sum_by_rate: dict[str, Decimal] = {}
        for ln in fields.get("lines", []):
            q, pu, amt = parse_amount(ln.get("qty")), parse_amount(ln.get("unit_price")), parse_amount(ln.get("amount_ht"))
            rate = str(ln.get("vat_rate") or "").replace("%", "").strip()
            if amt is not None:
                sum_by_rate[rate] = sum_by_rate.get(rate, Decimal(0)) + amt
            if q is not None and pu is not None and amt is not None and abs(q * pu - amt) > tol:
                bad_lines.append(ln.get("label", "?"))
        res.append(_check("calcul_lignes", not bad_lines,
                          "Quantité × prix = montant pour chaque ligne" if not bad_lines else "Lignes incorrectes : " + ", ".join(bad_lines),
                          "INCOHERENT"))

        ht = {k: parse_amount(v) for k, v in fields.get("ht_by_rate", {}).items()}
        vat = {k: parse_amount(v) for k, v in fields.get("vat_by_rate", {}).items()}
        # rates allowed
        bad_rates = sorted(set(ht) | set(vat) - allowed_rates)
        bad_rates = [r for r in bad_rates if r not in allowed_rates]
        res.append(_check("taux_tva", not bad_rates,
                          "Taux conformes" if not bad_rates else "Taux non reconnus : " + ", ".join(bad_rates) + " %", "ANOMALIE"))
        # HT per rate = sum of lines
        mism = [r for r, v in ht.items() if v is not None and r in sum_by_rate and abs(sum_by_rate[r] - v) > tol]
        res.append(_check("total_ht_par_taux", not mism,
                          "Σ lignes = total HT par taux" if not mism else "Écart sur le taux " + ", ".join(mism) + " %", "INCOHERENT"))
        # VAT = rate x base (base HT, or HT + FODEC: Tunisian rule to confirm, both accepted)
        fodec = parse_amount(fields.get("fodec")) or Decimal(0)
        total_ht = sum((v for v in ht.values() if v is not None), Decimal(0))
        vat_bad = []
        for r, v in vat.items():
            base = ht.get(r)
            if base is None or v is None:
                continue
            share = (fodec * base / total_ht) if total_ht else Decimal(0)
            exp1 = (base * Decimal(r) / 100).quantize(Decimal("0.001"))
            exp2 = ((base + share) * Decimal(r) / 100).quantize(Decimal("0.001"))
            if abs(v - exp1) > tol * 5 and abs(v - exp2) > tol * 5:
                vat_bad.append(f"{r} % (attendu {money(exp2)}, lu {money(v)})")
        res.append(_check("calcul_tva", not vat_bad,
                          "TVA = taux × base" if not vat_bad else "TVA incorrecte : " + "; ".join(vat_bad), "INCOHERENT"))
        if fields.get("fodec"):
            exp_f = (total_ht * fodec_rate / 100).quantize(Decimal("0.001"))
            res.append(_check("calcul_fodec", abs(exp_f - fodec) <= tol * 5,
                              f"FODEC attendu {money(exp_f)}, lu {money(fodec)}", "INCOHERENT"))
        # total TTC
        ttc = parse_amount(fields.get("total_ttc"))
        timbre = parse_amount(fields.get("timbre")) or Decimal(0)
        if ttc is not None and ht:
            expected = total_ht + fodec + sum((v for v in vat.values() if v is not None), Decimal(0)) + timbre
            ok = abs(expected - ttc) <= tol
            res.append(_check("total_ttc", ok,
                              f"HT + FODEC + TVA + timbre = {money(expected)} ; TTC lu = {money(ttc)}"
                              + ("" if ok else f" ; écart {money(ttc - expected)}"), "INCOHERENT"))
        if not fields.get("timbre") and dtype in ("facture", "facture_vente"):
            res.append(_check("droit_de_timbre", False, "Droit de timbre absent de la facture", "ANOMALIE"))
        # dates
        d = parse_date(fields.get("date"))
        if d and d > today:
            res.append(_check("date", False, f"Date dans le futur ({d.isoformat()})", "ANOMALIE"))
        if dtype in ("devis", "proforma"):
            v = parse_date(fields.get("validity_date"))
            if v:
                res.append(_check("validite_devis", v >= today,
                                  f"Valable jusqu'au {v.strftime('%d/%m/%Y')}" + ("" if v >= today else " : devis expiré (les banques le refusent)"),
                                  "EXPIRE"))
            else:
                res.append(_check("validite_devis", False, "Date de validité absente", "ANOMALIE"))

    if dtype == "releve_bancaire":
        bank = fields.get("bank") or {}
        op = parse_amount(bank.get("opening_balance"))
        cl = parse_amount(bank.get("closing_balance"))
        if op is not None and cl is not None:
            flow = sum(((parse_amount(o.get("credit")) or 0) - (parse_amount(o.get("debit")) or 0)
                        for o in bank.get("ops", [])), Decimal(0))
            ok = abs(op + flow - cl) <= tol
            res.append(_check("soldes_releve", ok, f"Solde initial + mouvements = {money(op + flow)} ; solde final lu {money(cl)}",
                              "INCOHERENT"))
        else:
            res.append(_check("soldes_releve", False, "Soldes initial/final non lus", "ANOMALIE"))

    if dtype == "bail":
        lease = fields.get("lease") or {}
        res.append(_check("loyer", bool(lease.get("monthly_rent_ht")),
                          "Loyer mensuel : " + (lease.get("monthly_rent_ht") or "absent"), "ANOMALIE"))
    return res


def duplicate_of(fields: dict, sha: str, others: list[dict]) -> dict | None:
    """others: previous documents of the same client (dicts with fields, sha256, id, filename)."""
    for o in others:
        if o["sha256"] == sha:
            return o
        of = o.get("fields") or {}
        if fields.get("doc_type") in INVOICE_TYPES and of.get("doc_type") in INVOICE_TYPES:
            same_id = (fields.get("supplier_tax_id") and fields.get("supplier_tax_id") == of.get("supplier_tax_id")
                       and fields.get("doc_number") and fields.get("doc_number") == of.get("doc_number"))
            same_amt = (fields.get("supplier") and fields.get("supplier") == of.get("supplier")
                        and fields.get("date") == of.get("date") and fields.get("total_ttc")
                        and parse_amount(fields.get("total_ttc")) == parse_amount(of.get("total_ttc")))
            if same_id or same_amt:
                return o
    return None


def status_from(checks: list[dict], readable: bool = True, duplicate: bool = False) -> tuple[str, list[str]]:
    if not readable:
        return "ILLISIBLE", ["Document illisible : une copie nette est nécessaire."]
    statuses = {c["status_if_fail"] for c in checks if not c["passed"]}
    reasons = [c["detail"] for c in checks if not c["passed"]]
    if duplicate:
        statuses.add("DOUBLON")
    for s in PRIORITY:
        if s in statuses:
            return s, reasons
    return "OK", reasons
