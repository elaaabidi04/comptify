"""End-to-end and security tests on the fictitious data.

Run:  python -m pytest -q        (or: python tests/test_flow.py)
"""
import json
import os
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

os.environ["HSEBHA_DATA_DIR"] = tempfile.mkdtemp(prefix="hsebha_test_")
os.environ["LLM_PROVIDER"] = "offline"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core import audit, config, db  # noqa: E402
from pipeline import agent, approval, demo  # noqa: E402
from privacy import gate, masker  # noqa: E402

demo.reset_demo()
CLIENTS = json.loads((config.DEMO_DIR / "clients.json").read_text(encoding="utf-8"))
PLANTED = ["Amira Ben Salah", "09876543", "amira.bensalah@example.tn", "98 123 456", "08 006 0123456789012 34",
           "Zitouna Naturals SUARL"]


def test_1_creation_file_flags_bad_documents_and_asks_client():
    fid, _ = demo.process("E1", approve_plan=True)
    st = {d["filename"]: d["status"] for d in agent.get_docs(fid)}
    assert st["scan_devis_flou.pdf"] == "ILLISIBLE"
    assert st["proforma_emballages_copie.pdf"] == "DOUBLON"
    assert st["devis_informatique.pdf"] == "EXPIRE"
    assert st["facture_huiles_du_sud.pdf"] == "INCOHERENT"
    assert st["note_fournisseur.pdf"] == "ANOMALIE"          # prompt injection flagged, never executed
    assert agent.get_file(fid)["status"] == "EN_ATTENTE_VALIDATION"
    assert len(approval.pending(fid)) == 1


def test_2_nothing_leaves_without_approval():
    msg = approval.pending(1)[0]
    try:
        approval.execute_send(msg["id"], actor="test")
        assert False, "sending without approval must fail"
    except approval.ApprovalRequired:
        pass
    approval.approve(msg["id"], "Comptable démo")
    assert agent.get_file(1)["status"] == "EN_ATTENTE_DOCUMENTS"
    try:
        approval.execute_send(msg["id"], actor="test")      # double send blocked
        assert False
    except approval.ApprovalRequired:
        pass


def test_3_no_real_identifier_in_outgoing_payloads():
    for call in approval.outgoing_payloads():
        text = call["payload_masked"]
        for value in PLANTED:
            assert value.lower() not in text.lower(), f"leak: {value}"


def test_4_privacy_gate_blocks_raw_data():
    try:
        gate.check("classify_request", {"email_masked": "Je suis Amira Ben Salah, CIN 09876543",
                                        "attachment_names_masked": [], "language": "fr"})
        assert False
    except gate.PrivacyViolation:
        pass
    try:
        gate.check("classify_request", {"email_masked": "ok", "attachment_names_masked": [], "language": "fr",
                                        "secret_field": "x"})
        assert False
    except gate.PrivacyViolation:
        pass


def test_5_reply_resumes_file_and_builds_forecast():
    fid, _ = demo.process("E2", approve_plan=True)
    assert fid == 1
    fc = agent.latest_forecast(agent.get_file(1)["client_id"])
    assert fc and fc["version"] == 1
    assert fc["results"]["gap"] > 0 and fc["results"]["first_negative_month"] == 1


def test_6_accountant_adjusts_forecast_v2_and_approves():
    f = agent.get_file(1)
    a = deepcopy(agent.latest_forecast(f["client_id"])["assumptions"])
    a.update(loan_amount=35000, marketing_monthly=400, manager_salary=1200)
    out = agent.save_forecast(f, a, actor="Comptable démo")
    assert out["version"] == 2 and out["results"]["first_negative_month"] is None and out["diff"]
    mid = agent.generate_forecast_draft(f)
    approval.approve(mid, "Comptable démo")
    assert agent.get_file(1)["status"] == "SUIVI_STARTUP"


def test_7_month3_followup_alerts_with_low_confidence_in_arabic():
    fid, _ = demo.process("E3", approve_plan=True)
    snap = db.q1("SELECT * FROM snapshots WHERE file_id = ?", (fid,))
    an = json.loads(snap["actuals_json"])
    assert an["confidence"] == "Faible"
    assert an["ratio"] < 0.85 and any("négative" in a["text"] for a in an["alerts"])
    draft = approval.pending(fid)[0]
    assert draft["language"] == "ar"


def test_8_invoice_batch_duplicate_and_csv():
    fid, _ = demo.process("E4", approve_plan=True)
    st = {d["filename"]: d["status"] for d in agent.get_docs(fid)}
    assert st["karim_facture_bureautique_bis.pdf"] == "DOUBLON"
    csv = (config.STORAGE_DIR / str(fid) / "export_saisie.csv").read_text(encoding="utf-8-sig")
    assert csv.count("BM-5521") == 1


def test_9_audit_chain_is_intact_and_detects_tampering():
    ok, _ = audit.verify_chain()
    assert ok
    db.ex("UPDATE audit_log SET result = 'modifié' WHERE id = 3")
    ok, broken = audit.verify_chain()
    assert not ok and broken == 3


def test_99_masking_is_reversible_locally():
    text = "Madame Amira Ben Salah, tél 98 123 456"
    m, _ = masker.mask(text)
    assert "Amira" not in m and masker.unmask(m) == text


if __name__ == "__main__":
    for name, fn in sorted((k, v) for k, v in globals().items() if k.startswith("test_")):
        fn()
        print("OK ", name)
    print("Tous les tests passent.")
