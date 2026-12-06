"""Detect and mask sensitive data BEFORE any AI call.

Detection = known entities (client records, Latin + Arabic spellings) + Tunisian patterns.
Patterns are approximate and use context keywords to avoid masking amounts.
Production upgrade: Microsoft Presidio with custom Tunisian recognizers.
"""
from __future__ import annotations

import re

from ingestion.normalize import normalize_digits
from privacy import vault as vault_mod

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# Matricule fiscal: 7 digits + control letter, optionally /X/X/000 (format to confirm)
TAX_RE = re.compile(r"(?<![\w/])\d{7}(?:\s?[A-Z](?:\s?/\s?[A-Z]\s?/\s?[A-Z]\s?/\s?\d{3})?|\s?/\s?[A-Z]\s?/\s?[A-Z]\s?/\s?\d{3})(?![\w])")
DIGITS_RUN_RE = re.compile(r"(?<!\d)(?<!\d[.,])\d[\d ]{14,30}\d(?!\d)(?![.,]\d)")
CIN_RE = re.compile(r"(?<!\d)\d{8}(?!\d)")
PHONE_RE = re.compile(r"(?:\+216[\s.-]?)?(?<!\d)(?<!\d[.,])[2-9]\d[\s.-]?\d{3}[\s.-]?\d{3}(?!\d)(?![.,]\d)")
TITLE_NAME_AR_RE = re.compile(r"(?:السيد|السيدة|الآنسة|السادة)\s+([\u0621-\u064A]{2,}(?:\s+[\u0621-\u064A]{2,})?)")
TITLE_NAME_RE = re.compile(r"\b(?:M\.|Mme|Mlle|Madame|Monsieur|Mr|Mrs|Ms)\s+((?:[A-ZÀ-Ý][\w'’-]+\s?){1,3})")

CIN_CONTEXT = re.compile(r"(c\.?\s?i\.?\s?n|carte d'identit|cin\b|بطاقة التعريف|ب\.ت\.و)", re.I)
PHONE_CONTEXT = re.compile(r"(t[ée]l|gsm|mobile|phone|portable|هاتف|الهاتف|جوال)", re.I)
RIB_CONTEXT = re.compile(r"(rib|iban|compte|حساب)", re.I)


def _luhn(num: str) -> bool:
    s, alt = 0, False
    for d in reversed(num):
        n = int(d)
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        s += n
        alt = not alt
    return s % 10 == 0


def _has_context(text: str, start: int, pattern: re.Pattern, window: int = 30) -> bool:
    return bool(pattern.search(text[max(0, start - window):start]))


def detect(text: str, vault=None) -> list[dict]:
    """Return a list of {kind, value, start, end} without modifying the text."""
    vault = vault or vault_mod.load()
    found: list[dict] = []

    def add(kind, m_start, m_end, value):
        for f in found:   # skip overlaps
            if not (m_end <= f["start"] or m_start >= f["end"]):
                return
        found.append({"kind": kind, "value": value, "start": m_start, "end": m_end})

    # 1. known entities from client records (longest first)
    for value, kind in sorted(vault.known(), key=lambda x: -len(x[0])):
        for m in re.finditer(re.escape(value), text, re.I):
            add(kind, m.start(), m.end(), m.group(0))
    # 2. patterns
    for m in EMAIL_RE.finditer(text):
        add("EMAIL", m.start(), m.end(), m.group(0))
    for m in TAX_RE.finditer(text):
        add("TAX", m.start(), m.end(), m.group(0))
    for m in DIGITS_RUN_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if len(digits) == 20 and (_has_context(text, m.start(), RIB_CONTEXT, 40) or " " not in m.group(0)):
            add("RIB", m.start(), m.end(), m.group(0))
        elif len(digits) == 16 and _luhn(digits):
            add("CARD", m.start(), m.end(), m.group(0))
    for m in CIN_RE.finditer(text):
        if _has_context(text, m.start(), CIN_CONTEXT):
            add("CIN", m.start(), m.end(), m.group(0))
    for m in PHONE_RE.finditer(text):
        if m.group(0).startswith("+216") or _has_context(text, m.start(), PHONE_CONTEXT):
            add("PHONE", m.start(), m.end(), m.group(0))
    for m in TITLE_NAME_RE.finditer(text):
        name = m.group(1).strip()
        if name and not re.search(r"[A-Z]+_\d{2}", name):
            add("PERSON", m.start(1), m.start(1) + len(name), name)
    for m in TITLE_NAME_AR_RE.finditer(text):
        add("PERSON", m.start(1), m.end(1), m.group(1))
    return sorted(found, key=lambda f: f["start"])


def mask(text: str, vault=None, save: bool = True) -> tuple[str, list[dict]]:
    """Replace sensitive values with stable tokens. Returns (masked_text, detections without values)."""
    if not text:
        return text, []
    vault = vault or vault_mod.load()
    text = normalize_digits(text)
    dets = detect(text, vault)
    out, pos, report = [], 0, []
    for d in dets:
        token = vault.token_for(d["value"], d["kind"])
        out.append(text[pos:d["start"]])
        out.append(token)
        pos = d["end"]
        report.append({"kind": d["kind"], "token": token})
    out.append(text[pos:])
    if save:
        vault.save()
    return "".join(out), report


def unmask(text: str, vault=None) -> str:
    """Restore real values locally (only after accountant approval, or for local display)."""
    if not text:
        return text
    vault = vault or vault_mod.load()

    def rep(m):
        return vault.value_of(m.group(0)) or m.group(0)

    return re.sub(r"\b[A-Z]{3,8}_\d{2}\b", rep, text)


def register_client_identity(values: dict, vault=None) -> None:
    """Teach the masker the client's identity (names in Latin/Arabic, company, address)."""
    vault = vault or vault_mod.load()
    kinds = {"name": "PERSON", "name_ar": "PERSON", "company": "COMPANY", "address": "ADDRESS"}
    for k, kind in kinds.items():
        if values.get(k):
            vault.register_known(values[k], kind)
    for extra in values.get("companies", []):
        vault.register_known(extra, "COMPANY")
    vault.save()
