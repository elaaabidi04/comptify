"""Happy path: every document is correct → no request to the client, every output is produced and consistent."""
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["HSEBHA_DATA_DIR"] = tempfile.mkdtemp(prefix="hsebha_happy_")
os.environ["LLM_PROVIDER"] = "offline"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def _run(folder, client, email):
    from pipeline import agent, approval, demo, plan
    files = [(p.name, p.read_bytes()) for p in sorted(folder.glob("*.pdf"))]
    fid, _ = demo.process_manual(client, "test", email, files)
    assert agent.get_file(fid)["stage"] == "awaiting_plan"
    plan.approve(fid, "test", agent.get_file(fid)["request_type"], {})
    assert all(d["status"] == "OK" for d in agent.get_docs(fid))
    pend = approval.pending(fid)
    assert len(pend) == 1 and pend[0]["kind"] != "missing_doc_request", "nothing should be asked to the client"
    return pend[0], json.loads(pend[0]["meta_json"])


def test_happy_pack():
    import generate_happy_pack as hp
    from core import config, db
    from pipeline import demo
    from workflow import deliverables as dv
    db.init_db()
    demo.reset_demo()
    out = config.DATA_DIR / "happy"
    hp.main(out)
    msg, meta = _run(out / "A_creation_studio_lina", {"name": "Lina Haddad", "email": "lina.haddad@example.tn",
                                                       "company": "Studio Lina SUARL", "kind": "startup"}, hp.EMAIL_A)
    keys = {d["key"]: d for d in meta["deliverables"]}
    assert msg["kind"] == "forecast_cover" and keys["bilan"]["send"], "bilan requested in the e-mail → ticked"
    h, rows = dv.read_table(keys["bilan"]["csv"])
    assert dv.consistency("bilan", h, rows) == ""
    msg, meta = _run(out / "B_saisie_novembre_technobox", {"name": "Nour Ben Amor", "email": "nour.benamor@example.tn",
                                                            "company": "TechnoBox SUARL", "kind": "startup"}, hp.EMAIL_B)
    keys = {d["key"]: d for d in meta["deliverables"]}
    assert {"journal", "ventes", "banque", "balance", "tva", "rapprochement", "recap"} <= set(keys)
    for k in ("journal", "ventes", "banque", "balance"):
        assert dv.consistency(k, *dv.read_table(keys[k]["csv"])) == "", k
    tva = dict((r[0], r[2]) for r in dv.read_table(keys["tva"]["csv"])[1])
    assert tva["TVA à payer"] == "731,500"
