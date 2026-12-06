"""Required documents per request type vs documents received."""
from __future__ import annotations

LABELS = {
    "devis": "devis ou factures pro forma des investissements",
    "bail": "contrat de bail du local",
    "releve_bancaire": "relevé bancaire",
    "facture": "factures",
}
SATISFIES = {"devis": {"devis", "proforma"}, "bail": {"bail"}, "releve_bancaire": {"releve_bancaire"},
             "facture": {"facture", "facture_vente"}}

# What to ask the client for each unusable document status
REQUEST_TEXT = {
    "ILLISIBLE": "une copie nette et lisible de « {name} » (le scan reçu est illisible)",
    "INCOHERENT": "une version corrigée de « {name} » (les totaux ne sont pas cohérents : {reason})",
    "EXPIRE": "un devis actualisé à la place de « {name} » (la date de validité est dépassée)",
}


def build(request_type: str, documents: list[dict], settings: dict) -> dict:
    required = settings.get("required_docs", {}).get(request_type, [])
    active = [d for d in documents if not d.get("replaced_by")]
    present_ok = {d["doc_type"] for d in active if d["status"] in ("OK", "ANOMALIE")}
    missing = [r for r in required if not (SATISFIES.get(r, {r}) & present_ok)]
    to_replace = [d for d in active if d["status"] in REQUEST_TEXT]
    ignored = [d for d in active if d["status"] == "DOUBLON"]
    flagged = [d for d in active if d["status"] == "ANOMALIE"]
    return {
        "required": required,
        "missing": missing,
        "missing_labels": [LABELS.get(m, m) for m in missing],
        "to_replace": [{"id": d["id"], "filename": d["filename"], "status": d["status"],
                        "reason": (d.get("reasons") or [""])[0]} for d in to_replace],
        "ignored_duplicates": [d["filename"] for d in ignored],
        "flagged": [{"filename": d["filename"], "reasons": d.get("reasons", [])} for d in flagged],
        "complete": not missing and not to_replace,
    }


def request_items(checklist: dict) -> list[str]:
    items = [f"le {lbl}" if lbl.startswith("contrat") or lbl.startswith("relevé") else f"les {lbl}"
             for lbl in checklist["missing_labels"]]
    for d in checklist["to_replace"]:
        reason = d["reason"].split(";")[-1].strip() if d["reason"] else ""
        items.append(REQUEST_TEXT[d["status"]].format(name=d["filename"], reason=reason))
    return items


AR = [
    (r"^une version corrigée de « (.+?) » \(.*?(écart [\d\s,]+)?\)?$",
     lambda m: f"نسخة مصحّحة من « {m.group(1)} » (المجاميع غير متطابقة" + (f"، الفرق {m.group(2)[6:]}" if m.group(2) else "") + ")"),
    (r"^un devis actualisé à la place de « (.+?) ».*$", lambda m: f"عرض سعر محيَّن عوضاً عن « {m.group(1)} » (انتهت مدّة الصلاحية)"),
    (r"^une copie nette et lisible de « (.+?) ».*$", lambda m: f"نسخة واضحة ومقروءة من « {m.group(1)} » (النسخة الممسوحة غير مقروءة)"),
    (r"^le contrat de bail du local$", lambda m: "عقد كراء المحلّ"),
    (r"^le relevé bancaire.*$", lambda m: "كشف الحساب البنكي"),
    (r"^les devis.*$", lambda m: "عروض الأسعار للاستثمارات"),
    (r"^les factures.*$", lambda m: "الفواتير"),
]


def to_arabic(item: str) -> str:
    """Requests written for a client who writes in Arabic."""
    import re
    for pat, fn in AR:
        m = re.match(pat, item.strip())
        if m:
            return fn(m)
    return item
