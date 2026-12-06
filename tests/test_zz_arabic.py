"""Arabic test: Darija e-mail + Arabic invoices and bank statement → read, checked, prioritised, answered in Arabic."""
import os
import sys
import tempfile
from pathlib import Path

os.environ["HSEBHA_DATA_DIR"] = tempfile.mkdtemp(prefix="hsebha_ar_")
os.environ["LLM_PROVIDER"] = "offline"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def test_arabic_file():
    from core import db
    from pipeline import agent, approval, demo, priority
    from privacy import masker
    db.init_db()
    demo.reset_demo()
    e5 = next(e for e in demo.inbox() if e["id"] == "E5")
    pr = priority.score(e5)
    assert any("عاجل" in r for r in pr["reasons"]), "Arabic urgency word detected"
    fid, _ = demo.process("E5", approve_plan=True)
    st = {d["filename"]: d for d in agent.get_docs(fid)}
    assert st["hichem_fatoura_tawzi3.pdf"]["status"] == "OK"
    assert st["hichem_fatoura_tawzi3.pdf"]["fields"]["supplier_tax_id"]          # MF read from an Arabic label
    assert st["hichem_fatoura_matba3a.pdf"]["status"] == "INCOHERENT"          # wrong printed total found
    assert st["hichem_fatoura_nour.pdf"]["status"] == "ANOMALIE"               # missing MF found
    bank = st["hichem_kashf_hisab.pdf"]
    assert bank["status"] == "OK" and len(bank["fields"]["bank"]["ops"]) == 2  # right-to-left table rows read
    msg = approval.pending(fid)[0]
    assert msg["language"] == "ar" and "نسخة مصحّحة" in masker.unmask(msg["masked_body"])
