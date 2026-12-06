"""Local document reading. Original files never leave the laptop."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path

try:
    import pymupdf as fitz  # PyMuPDF
except ImportError:  # older installs
    import fitz

ALLOWED_EXT = {".pdf", ".txt"}
MAX_BYTES = 15 * 1024 * 1024


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def validate_file(path: Path) -> tuple[bool, str]:
    p = Path(path)
    if not p.exists():
        return False, "Fichier introuvable"
    if p.suffix.lower() not in ALLOWED_EXT:
        return False, f"Type non supporté ({p.suffix})"
    if p.stat().st_size > MAX_BYTES:
        return False, "Fichier trop volumineux"
    head = p.read_bytes()[:5]
    if p.suffix.lower() == ".pdf" and head != b"%PDF-":
        return False, "Le contenu ne correspond pas à un PDF"
    return True, "ok"


_AR = re.compile(r"[\u0600-\u06FF]")


def _fix_number_cell(cell: str) -> str:
    """In an Arabic table row, an amount with a thousands space can come out reversed: « 260,000 1 » for « 1 260,000 »."""
    toks = cell.split()
    if len(toks) > 1 and all(re.fullmatch(r"[\d.,]+", t) for t in toks) and "," in toks[0] and "," not in toks[-1]:
        return " ".join(reversed(toks))
    return cell


def fix_arabic(text: str) -> str:
    """Arabic PDFs often store display forms (U+FB50–U+FEFF) and, on lines mixing Arabic with numbers, the visual
    right-to-left order. Back to normal letters (NFKC) and to reading order, so Arabic labels can be recognised."""
    import unicodedata
    text = unicodedata.normalize("NFKC", text)
    out = []
    for ln in text.splitlines():
        toks = ln.split()
        if not toks or not _AR.search(ln) or _AR.search(toks[0]):
            out.append(ln)                     # pure Arabic or already in reading order
            continue
        if "|" in ln:                          # table row: cells come right-to-left
            ln = " | ".join(_fix_number_cell(c.strip()) for c in reversed(ln.split("|")))
        else:                                  # "value : label" → "label : value", Arabic words kept together
            runs, cur = [], []
            for t in toks:
                if _AR.search(t):
                    cur.append(t)
                else:
                    if cur:
                        runs.append(" ".join(cur))
                        cur = []
                    runs.append(t)
            if cur:
                runs.append(" ".join(cur))
            ln = " ".join(reversed(runs))
        out.append(re.sub(r"%(\d+(?:[.,]\d+)?)", r"\1%", ln))
    return "\n".join(out)


def read_text(path: Path, min_chars: int = 40) -> dict:
    """Returns {text, pages, chars, readable, method, reason}."""
    p = Path(path)
    ok, why = validate_file(p)
    if not ok:
        return {"text": "", "pages": 0, "chars": 0, "readable": False, "method": "none", "reason": why}
    if p.suffix.lower() == ".txt":
        text = p.read_text(encoding="utf-8", errors="replace")
        return {"text": text, "pages": 1, "chars": len(text), "readable": len(text.strip()) >= min_chars,
                "method": "txt", "reason": ""}
    try:
        doc = fitz.open(p)
    except Exception as e:  # corrupted file
        return {"text": "", "pages": 0, "chars": 0, "readable": False, "method": "pdf", "reason": f"PDF illisible: {e}"}
    pages = [page.get_text("text") for page in doc]
    text = "\n".join(pages)
    if _AR.search(text) or re.search(r"[\uFB50-\uFEFF]", text):
        text = fix_arabic(text)
    chars = len(re.sub(r"\s", "", text))
    method = "pdf_text"
    if chars < min_chars:
        ocr_text = _try_ocr(doc)
        if ocr_text and len(re.sub(r"\s", "", ocr_text)) >= min_chars:
            text, chars, method = ocr_text, len(re.sub(r"\s", "", ocr_text)), "ocr"
    readable = chars >= min_chars
    reason = "" if readable else "Scan illisible: texte insuffisant (document flou ou image). Une copie nette est nécessaire."
    return {"text": text, "pages": len(pages), "chars": chars, "readable": readable, "method": method, "reason": reason}


def _try_ocr(doc) -> str:
    """Optional local OCR with Tesseract (fra+ara+eng). Skipped silently if not installed."""
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return ""
    out = []
    try:
        for page in doc:
            pix = page.get_pixmap(dpi=200)
            img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
            out.append(pytesseract.image_to_string(img, lang="fra+ara+eng"))
    except Exception:
        return ""
    return "\n".join(out)


def detect_language(text: str) -> str:
    if not text:
        return "fr"
    letters = re.findall(r"[^\W\d_]", text)
    if not letters:
        return "fr"
    ar = sum(1 for ch in letters if "؀" <= ch <= "ۿ")
    ratio = ar / len(letters)
    if ratio > 0.6:
        return "ar"
    if ratio > 0.1:
        return "mixed"
    low = f" {text.lower()} "
    fr = sum(low.count(w) for w in (" le ", " la ", " les ", " de ", " des ", " et ", " facture", " bonjour", " merci"))
    en = sum(low.count(w) for w in (" the ", " and ", " of ", " invoice", " hello", " please", " thank"))
    return "en" if en > fr else "fr"
