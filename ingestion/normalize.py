"""Normalization for French / Arabic / English documents: digits, amounts (TND, 3 decimals), dates."""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal, InvalidOperation

EASTERN_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
ARABIC_SEPARATORS = str.maketrans({"٫": ",", "٬": " "})

AR_MONTHS = {"جانفي": 1, "يناير": 1, "فيفري": 2, "فبراير": 2, "مارس": 3, "أفريل": 4, "أبريل": 4, "ماي": 5,
             "مايو": 5, "جوان": 6, "يونيو": 6, "جويلية": 7, "يوليو": 7, "أوت": 8, "أغسطس": 8, "سبتمبر": 9,
             "أكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12}
FR_MONTHS = {"janvier": 1, "février": 2, "fevrier": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
             "juillet": 7, "août": 8, "aout": 8, "septembre": 9, "octobre": 10, "novembre": 11,
             "décembre": 12, "decembre": 12}


def normalize_digits(text: str) -> str:
    return (text or "").translate(EASTERN_DIGITS).translate(ARABIC_SEPARATORS)


def parse_amount(raw) -> Decimal | None:
    """'1 250,500' | '1.250,500' | '1,250.500' | '1250.5' | '40 000 TND' -> Decimal."""
    if raw is None:
        return None
    if isinstance(raw, (int, float, Decimal)):
        return Decimal(str(raw))
    s = normalize_digits(str(raw))
    s = re.sub(r"(TND|DT|D\.T\.?|dinars?|د\.ت|دينار)", "", s, flags=re.I)
    s = s.replace(" ", " ").replace(" ", " ").strip()
    s = re.sub(r"[^\d,.\- ]", "", s).strip()
    if not s:
        return None
    s = s.replace(" ", "")
    if "," in s and "." in s:
        if s.rfind(",") > s.rfind("."):       # 1.250,500
            s = s.replace(".", "").replace(",", ".")
        else:                                  # 1,250.500
            s = s.replace(",", "")
    elif "," in s:
        parts = s.split(",")
        s = s.replace(",", ".") if len(parts) == 2 and len(parts[1]) <= 3 else s.replace(",", "")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def parse_date(raw) -> date | None:
    if not raw:
        return None
    s = normalize_digits(str(raw)).strip().lower()
    m = re.search(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, mo, d = map(int, m.groups())
        return _safe(y, mo, d)
    m = re.search(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})", s)
    if m:
        d, mo, y = map(int, m.groups())
        return _safe(y, mo, d)
    for months in (FR_MONTHS, AR_MONTHS):
        for name, mo in months.items():
            m = re.search(rf"(\d{{1,2}})\s+{name}\s+(\d{{4}})", s)
            if m:
                return _safe(int(m.group(2)), mo, int(m.group(1)))
    return None


def _safe(y, mo, d):
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def money(x) -> str:
    """Format a Decimal in TND with 3 decimals and thin spaces: 40 000,000."""
    if x is None:
        return "—"
    q = Decimal(str(x)).quantize(Decimal("0.001"))
    sign = "-" if q < 0 else ""
    ent, dec = f"{abs(q):.3f}".split(".")
    ent = f"{int(ent):,}".replace(",", " ")
    return f"{sign}{ent},{dec}"
