"""FICTITIOUS Arabic documents (Tunisian supplier invoices + bank statement) to test how the agent reads Arabic.

Needs arabic-reshaper + python-bidi and a font with Arabic letters (DejaVu Sans, Arial…) to WRITE the PDFs.
Reading them needs nothing extra.
"""
from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import arabic_reshaper
from bidi.algorithm import get_display
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/tahoma.ttf",
         "/Library/Fonts/Arial Unicode.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf"]


def _font() -> str:
    if "ArabicUI" not in pdfmetrics.getRegisteredFontNames():
        path = next((f for f in FONTS if Path(f).exists()), None)
        if not path:
            raise RuntimeError("Aucune police arabe trouvée")
        pdfmetrics.registerFont(TTFont("ArabicUI", path))
    return "ArabicUI"


def _ar(s: str) -> str:
    return get_display(arabic_reshaper.reshape(s))


def page(path: Path, title: str, lines: list[str], color="#1f4e79"):
    font = _font()
    c = canvas.Canvas(str(path), pagesize=A4)
    w, h = A4
    c.setFillColor(HexColor(color))
    c.rect(0, h - 70, w, 70, stroke=0, fill=1)
    c.setFillColor(HexColor("#ffffff"))
    c.setFont(font, 20)
    c.drawRightString(w - 50, h - 45, _ar(title))
    c.setFillColor(HexColor("#000000"))
    y = h - 110
    for ln in lines:
        c.setFont(font, 11)
        if ln:
            c.drawRightString(w - 50, y, _ar(ln))
        y -= 20
    c.setFont(font, 8)
    c.drawRightString(w - 50, 40, _ar("وثيقة وهمية أُنشئت لاختبار حسبة"))
    c.save()


def m(x: Decimal) -> str:
    return f"{x:,.3f}".replace(",", " ").replace(".", ",")


def invoice(path: Path, supplier: str, mf: str | None, number: str, date: str, client: str, items: list[tuple],
            printed_total: Decimal | None = None):
    ht = sum((Decimal(str(q)) * Decimal(str(p)) for _, q, p in items), Decimal(0))
    vat = (ht * Decimal("0.19")).quantize(Decimal("0.001"))
    total = ht + vat + Decimal("1")
    lines = [supplier] + ([f"المعرف الجبائي : {mf}"] if mf else []) + [
        f"رقم : {number}", f"التاريخ : {date}", f"الحريف : {client}", "",
        "البيان | الكمية | السعر الفردي | المبلغ دون أداءات | الأداء"]
    lines += [f"{lbl} | {q} | {m(Decimal(str(p)))} | {m(Decimal(str(q)) * Decimal(str(p)))} | 19%" for lbl, q, p in items]
    lines += ["", f"المجموع دون أداءات 19% : {m(ht)}", f"الأداء على القيمة المضافة 19% : {m(vat)}",
              "الطابع الجبائي : 1,000", f"المجموع : {m(printed_total if printed_total is not None else total)}"]
    page(path, "فاتورة", lines)
    return total


def statement(path: Path, holder: str, period: str, opening: Decimal, ops: list[tuple]):
    bal = opening
    rows = []
    for date, label, debit, credit in ops:
        bal = bal - (debit or 0) + (credit or 0)
        rows.append(f"{date} | {label} | {m(debit) if debit else ''} | {m(credit) if credit else ''}")
    page(path, "كشف الحساب", [f"صاحب الحساب : {holder}", f"الفترة : {period}", f"الرصيد الأولي : {m(opening)}", "",
                              "التاريخ | البيان | مدين | دائن"] + rows + ["", f"الرصيد النهائي : {m(bal)}"], color="#0F4C5C")


EMAIL = {"id": "E5", "from": "hichem.gharbi@example.tn", "subject": "فواتير شهر نوفمبر — عاجل",
         "received_at": "2026-12-04T09:00:00",
         "body": ("السلام عليكم،\n\nنبعثلكم فواتير الشراء متاع شهر نوفمبر ومستخرج الحساب البنكي، باش تعملولي التصريح "
                  "بالأداء على القيمة المضافة. عاجل من فضلكم، لازم قبل 20 ديسمبر.\n\nيعطيكم الصحة،\nهشام الغربي\n"
                  "الهاتف : 98 123 456"),
         "attachments": ["hichem_fatoura_tawzi3.pdf", "hichem_fatoura_matba3a.pdf", "hichem_fatoura_nour.pdf",
                         "hichem_kashf_hisab.pdf"]}
CLIENT = {"key": "hichem", "kind": "normal", "name": "Hichem Gharbi", "name_ar": "هشام الغربي",
          "company": "Gharbi Distribution SARL", "email": "hichem.gharbi@example.tn",
          "address": "Avenue de la République, Mahdia", "language": "ar"}
PLANTED = {"hichem_fatoura_tawzi3.pdf": "OK", "hichem_fatoura_matba3a.pdf": "INCOHERENT (total imprimé 250,000 au lieu de 239,000)",
           "hichem_fatoura_nour.pdf": "ANOMALIE (matricule fiscal du fournisseur absent)", "hichem_kashf_hisab.pdf": "OK"}


def make(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    cl = "شركة الغربي للتوزيع"
    t1 = invoice(folder / "hichem_fatoura_tawzi3.pdf", "شركة التوزيع الساحلي", "8899001H/A/M/000", "FS-2026-501", "05/11/2026", cl,
                 [("مواد تنظيف", 10, "12.5"), ("أكياس تغليف", 200, "0.35")])
    invoice(folder / "hichem_fatoura_matba3a.pdf", "مطبعة الوطن", "9900112J/A/M/000", "MW-88", "12/11/2026", cl,
            [("طباعة دفاتر فواتير", 5, "40")], printed_total=Decimal("250"))
    invoice(folder / "hichem_fatoura_nour.pdf", "مخازن النور", None, "NR-1407", "20/11/2026", cl, [("رفوف معدنية", 2, "180")])
    statement(folder / "hichem_kashf_hisab.pdf", "هشام الغربي", "01/11/2026 - 30/11/2026", Decimal("5000"),
              [("08/11/2026", "دفع فاتورة التوزيع الساحلي", t1, None), ("15/11/2026", "تحويل وارد من حريف", None, Decimal("1500"))])
    return EMAIL
