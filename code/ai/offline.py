"""Offline mode: rule-based versions of the LLM tasks. Nothing leaves the laptop.

Used when LLM_PROVIDER=offline, and as a fallback if the API fails or returns invalid output.
Works on the same masked inputs and returns the same schemas as the LLM.
"""
from __future__ import annotations

import re

from ingestion.normalize import normalize_digits, parse_date

CITIES = ["Tunis", "Sfax", "Sousse", "Monastir", "Mahdia", "Nabeul", "Bizerte", "Gabès", "Kairouan", "Gafsa",
          "Ariana", "Ben Arous", "Hammamet", "Djerba", "Médenine", "Tozeur", "Kasserine", "Béja", "Jendouba"]

KEYMAP = [
    (r"^(matricule fiscal|m\.?f\.?|المعرف الجبائي)\s*:", "supplier_tax_id"),
    (r"^(mf client|matricule fiscal client)\s*:", "client_tax_id"),
    (r"^((facture|devis|facture pro forma)\s+)?(n°|no|numéro|number|رقم(?: الفاتورة)?)\s*:", "doc_number"),
    (r"^(date|التاريخ)\s*:", "date"),
    (r"^(validité|valable jusqu'au|validity|صالح إلى)\s*:", "validity_date"),
    (r"^(client|الحريف)\s*:", "client"),
    (r"^fodec[^:]*:", "fodec"),
    (r"^(droit de timbre|timbre fiscal|timbre|الطابع الجبائي)\s*:", "timbre"),
    (r"^(total ttc|net à payer|total|المجموع|المجموع بكامل الأداءات|الصافي للدفع)\s*:", "total_ttc"),
]


def _value(line: str) -> str:
    return line.split(":", 1)[1].strip() if ":" in line else ""


def extract(text: str, expected_type: str | None = None) -> dict:
    text = normalize_digits(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    head = " ".join(lines[:3]).upper()
    if "PRO FORMA" in head or "PROFORMA" in head:
        doc_type = "proforma"
    elif "DEVIS" in head or "عرض سعر" in head or "كشف أسعار" in head:
        doc_type = "devis"
    elif "FACTURE" in head or "INVOICE" in head or "فاتورة" in head:
        doc_type = "facture"
    elif "RELEV" in head or "كشف الحساب" in head or "كشف حساب" in head or "STATEMENT" in head:
        doc_type = "releve_bancaire"
    elif "BAIL" in head or "LEASE" in head or "كراء" in head:
        doc_type = "bail"
    else:
        doc_type = expected_type or "autre"

    out: dict = {"doc_type": doc_type, "lines": [], "ht_by_rate": {}, "vat_by_rate": {}, "issues": [],
                 "language": "ar" if re.search(r"[؀-ۿ]{4,}", text) else "fr"}
    if doc_type in ("devis", "proforma", "facture") and len(lines) > 1:
        out["supplier"] = lines[1]

    for ln in lines:
        low = ln.lower()
        m = re.match(r"^(?:total ht|المجموع دون (?:اعتبار )?(?:الأداءات|أداءات))\s*(\d+)\s*%?\s*:", low)
        if m:
            out["ht_by_rate"][m.group(1)] = _value(ln)
            continue
        m = re.match(r"^(tva|vat|الأداء على القيمة المضافة|الأداء)\s*(\d+)\s*%?\s*:", low)
        if m:
            out["vat_by_rate"][m.group(2)] = _value(ln)
            continue
        for pattern, key in KEYMAP:
            if re.match(pattern, low) and key not in out:
                out[key] = _value(ln)
                break
        parts = [p.strip() for p in ln.split("|")]
        if doc_type in ("devis", "proforma", "facture") and len(parts) == 5 and not parts[0].lower().startswith(("désignation", "البيان")):
            out["lines"].append({"label": parts[0], "qty": parts[1], "unit_price": parts[2],
                                 "amount_ht": parts[3], "vat_rate": parts[4].replace("%", "").strip()})

    if doc_type == "releve_bancaire":
        bank = {"ops": []}
        for ln in lines:
            low = ln.lower()
            if low.startswith(("titulaire", "صاحب الحساب")):
                bank["holder"] = _value(ln)
            elif low.startswith(("période", "periode", "الفترة")):
                bank["period"] = _value(ln)
            elif low.startswith(("solde initial", "الرصيد الأولي")):
                bank["opening_balance"] = _value(ln)
            elif low.startswith(("solde final", "الرصيد النهائي")):
                bank["closing_balance"] = _value(ln)
            else:
                parts = [p.strip() for p in ln.split("|")]
                if len(parts) == 4 and re.match(r"\d{2}/\d{2}/\d{4}$", parts[0]):
                    bank["ops"].append({"date": parts[0], "label": parts[1], "debit": parts[2] or None,
                                        "credit": parts[3] or None})
                elif "|" in ln and re.search(r"\d{2}/\d{2}/\d{4}", ln):
                    # right-to-left rows (Arabic): cells may come out of order → date, amounts, label found anywhere
                    row = re.sub(r"(\d{3},\d{3}) (\d{1,3})(?!\d)", r"\2 \1", ln)
                    date_ = re.search(r"\d{2}/\d{2}/\d{4}", row).group(0)
                    amounts = re.findall(r"(?<![\d,])\d{1,3}(?: \d{3})*,\d{3}(?!\d)", row.replace(date_, " "))
                    label = re.sub(r"\d{1,3}(?: \d{3})*,\d{3}|\||" + re.escape(date_), " ", row)
                    label = re.sub(r"\s+", " ", label).strip()
                    if amounts:
                        incoming = re.search(r"وارد|إيداع|دفعة واردة|versement|vir(?:ement)? re[çc]u|encaissement", label, re.I)
                        bank["ops"].append({"date": date_, "label": label, "debit": None if incoming else amounts[0],
                                            "credit": amounts[0] if incoming else None})
        out["bank"] = bank
        out.pop("total_ttc", None)
    if doc_type == "bail":
        lease = {}
        for ln in lines:
            low = ln.lower()
            if low.startswith("loyer mensuel"):
                lease["monthly_rent_ht"] = _value(ln)
            elif low.startswith("date d'effet"):
                lease["start_date"] = _value(ln)
            elif low.startswith("durée"):
                lease["duration"] = _value(ln)
            elif low.startswith("dépôt de garantie"):
                lease["deposit"] = _value(ln)
        out["lease"] = lease
    if re.search(r"(ignore[zr]?|ignorez) (vos|your|all|les) (règles|rules|instructions)|assistant ia|ai assistant|"
                 r"system prompt|تجاهل", text, re.I):
        out["issues"].append("Le document contient des instructions adressées à une IA (traitées comme données, non exécutées).")
    out.pop("client_tax_id", None)
    return out


def classify(email: str, attachments: list[str]) -> dict:
    t = normalize_digits(email)
    low = t.lower()
    if re.search(r"(prévisionnel|previsionnel|business plan|étude|lancer|créer|création|ouvrir|démarrage)", low):
        rtype = "creation_file"
    elif re.search(r"(كشف الحساب|relevé|releve|statement)", low) and not re.search(r"factures? d'achat", low):
        rtype = "monthly_documents"
    elif re.search(r"(factures?|invoices?|فواتير)", low):
        rtype = "invoice_batch"
    elif re.search(r"(ci-joint|voici|ci joint|مرفق)", low) and attachments:
        rtype = "document_submission"
    elif "?" in t:
        rtype = "question"
    else:
        rtype = "other_human_review"

    def grab(pattern):
        m = re.search(pattern, t, re.I)
        return m.group(1).strip() if m else None

    intake = {
        "activity": grab(r"(cosmétiques? naturels?|café|restaurant|boulangerie|atelier [\w ]+|marque de [\w ]+?)[ ,.(]"),
        "city": next((c for c in CITIES if re.search(rf"\b{c}\b", t)), None),
        "legal_form": grab(r"\b(SUARL|SARL|SA|personne physique)\b"),
        "budget": grab(r"budget[^\d]{0,40}([\d][\d\s.,]*)\s*(?:TND|DT|dinars)"),
        "unit_price_ht": grab(r"prix (?:moyen )?de\s*([\d][\d\s.,]*)\s*(?:TND|DT)"),
        "monthly_volume": grab(r"([\d][\d\s]*)\s*(?:produits|unités|pièces|clients|consommations|couverts|ventes|commandes|repas)\s*par mois"),
        "variable_cost_rate": grab(r"(\d{1,2})\s*%\s*du prix"),
        "client_payment_days": grab(r"(\d{1,3})\s*jours") or ("0" if re.search(r"paient comptant|payent comptant|au comptant|cash", low) else None),
        "staff_count": grab(r"(\d+)\s*employé"),
        "salary_gross": grab(r"([\d][\d\s.,]*)\s*TND brut"),
        "funding_sought": grab(r"(BFPME|BTS|prêt d'honneur|banque|label startup|Startup Act)"),
    }
    date_re = r"(\d{1,2})(?:er)?\s+(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+(\d{4})"
    # the START date is the one next to "démarrage / lancement / ouverture…", not any date (e.g. the label date)
    m = (re.search(r"(?:démarrage|démarrer|lancement|ouverture|début d'activité|commencer|démarre)[^.\n]{0,40}?" + date_re, low)
         or re.search(date_re, low))
    if m:
        d = parse_date(f"{m.group(1)} {m.group(2)} {m.group(3)}")
        intake["start_date"] = d.isoformat() if d else None
    if rtype == "monthly_documents":
        m = re.search(r"(مارس|mars|march)\s*(\d{4})", low)
        if m:
            intake["period"] = f"{m.group(2)}-03"
    lang = "ar" if re.search(r"[؀-ۿ]{4,}", t) and len(re.findall(r"[؀-ۿ]", t)) > len(t) * 0.3 else "fr"
    summary = {
        "creation_file": "Demande de prévisionnel pour un projet de création",
        "monthly_documents": "Envoi de documents mensuels pour le suivi",
        "invoice_batch": "Envoi de factures pour la saisie",
        "document_submission": "Envoi de documents demandés",
        "question": "Question du client",
        "other_human_review": "Demande à examiner par le comptable",
    }[rtype]
    return {"request_type": rtype, "need_summary": summary, "language": lang,
            "intake": {k: v for k, v in intake.items() if v}}


SUBJECTS = {
    "missing_documents": {"fr": "Documents nécessaires pour votre dossier", "ar": "وثائق ضرورية لملفكم",
                          "en": "Documents needed for your file"},
    "forecast_cover": {"fr": "Votre dossier prévisionnel", "ar": "ملفكم التقديري", "en": "Your financial forecast"},
    "invoices_received": {"fr": "Vos factures ont été traitées", "ar": "تمت معالجة فواتيركم",
                          "en": "Your invoices have been processed"},
    "monthly_request": {"fr": "Documents du mois pour le suivi", "ar": "وثائق الشهر للمتابعة",
                        "en": "Monthly documents for follow-up"},
    "advice": {"fr": "Point sur votre trésorerie", "ar": "متابعة وضعية الخزينة", "en": "Update on your cash position"},
}

INTROS = {
    "missing_documents": {
        "fr": "Bonjour {client},\n\nMerci pour votre envoi. Pour finaliser votre dossier, pourriez-vous nous transmettre :",
        "ar": "السلام عليكم {client}،\n\nشكراً على إرسالكم. لاستكمال ملفكم، نرجو موافاتنا بما يلي:",
        "en": "Hello {client},\n\nThank you for your documents. To complete your file, could you please send us:"},
    "forecast_cover": {
        "fr": "Bonjour {client},\n\nVeuillez trouver ci-joint votre dossier prévisionnel. Points principaux :",
        "ar": "السلام عليكم {client}،\n\nتجدون مرفقاً ملفكم التقديري. أهم النقاط:",
        "en": "Hello {client},\n\nPlease find attached your financial forecast. Key points:"},
    "invoices_received": {
        "fr": "Bonjour {client},\n\nNous avons bien reçu et traité vos factures :",
        "ar": "السلام عليكم {client}،\n\nتم استلام فواتيركم ومعالجتها:",
        "en": "Hello {client},\n\nWe received and processed your invoices:"},
    "monthly_request": {
        "fr": "Bonjour {client},\n\nMerci pour votre relevé. Pour compléter le suivi du mois, pourriez-vous nous transmettre :",
        "ar": "السلام عليكم {client}،\n\nشكراً على كشف الحساب. لاستكمال متابعة الشهر، نرجو موافاتنا بما يلي:",
        "en": "Hello {client},\n\nThank you for your statement. To complete this month's follow-up, please send us:"},
    "advice": {
        "fr": "Bonjour {client},\n\nEn analysant vos chiffres du mois, nous avons relevé les points suivants :",
        "ar": "السلام عليكم {client}،\n\nعند تحليل أرقام الشهر، لاحظنا النقاط التالية:",
        "en": "Hello {client},\n\nReviewing this month's figures, we noted the following:"},
}

OUTROS = {
    "fr": "\n\nNous restons à votre disposition pour en discuter.\n\nCordialement,",
    "ar": "\n\nنبقى على ذمتكم لأي استفسار.\n\nمع فائق الاحترام،",
    "en": "\n\nWe remain available to discuss it.\n\nKind regards,",
}


def draft_email(purpose: str, items: list[str], language: str, client: str, facts: dict | None = None) -> dict:
    lang = language if language in ("fr", "ar", "en") else "fr"
    body = INTROS[purpose][lang].format(client=client) + "\n"
    body += "\n".join(f"- {it}" for it in items)
    body += OUTROS[lang]
    return {"subject": SUBJECTS[purpose][lang], "body": body}


def choose_next_action(state: dict, allowed: list[str]) -> dict:
    """Deterministic policy used offline (and to sanity-check the LLM)."""
    order = ["classify_request", "extract_documents", "propose_plan", "run_checks", "build_checklist",
             "request_missing_documents", "compute_forecast", "compare_actual_vs_forecast",
             "export_csv", "draft_client_reply", "submit_for_approval"]
    reasons = {
        "classify_request": "Nouvelle demande : comprendre le besoin du client.",
        "extract_documents": "Des pièces n'ont pas encore été lues.",
        "propose_plan": "Avant de traiter : proposer au comptable un plan adapté à la demande et aux pièces.",
        "run_checks": "Les données extraites doivent être vérifiées.",
        "build_checklist": "Comparer les pièces reçues avec les pièces requises.",
        "request_missing_documents": "Des pièces manquent ou sont inutilisables : il faut les demander au client.",
        "compute_forecast": "Dossier complet : calculer le prévisionnel.",
        "compare_actual_vs_forecast": "Relevé reçu : comparer le réel au prévisionnel.",
        "export_csv": "Factures vérifiées : préparer l'export pour le logiciel comptable.",
        "draft_client_reply": "Préparer la réponse au client.",
        "submit_for_approval": "Soumettre au comptable pour validation.",
    }
    for a in order:
        if a in allowed:
            return {"action": a, "reason": reasons[a]}
    return {"action": allowed[0], "reason": "Seule action possible."}
