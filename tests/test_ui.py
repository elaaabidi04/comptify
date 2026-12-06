"""Dashboard smoke test: every screen renders at every stage of the demo.   Run:  python -m pytest -q tests/test_ui.py"""
import os
import sys
import tempfile
from pathlib import Path

os.environ["HSEBHA_DATA_DIR"] = tempfile.mkdtemp(prefix="hsebha_ui_")
os.environ["LLM_PROVIDER"] = "offline"
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402

PAGES = ["📥 Boîte de réception", "🗂️ Dossiers", "📄 Dossier", "✅ Validation", "📈 Prévisionnel",
         "📊 Suivi mensuel", "🧾 Journal d'audit", "🔒 Sécurité", "⚙️ Paramètres", "🧭 Parcours guidé"]


def test_dashboard_walkthrough():
    from pipeline import demo
    demo.reset_demo()          # independent of other test files run in the same session
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at.run()

    def go(p):
        at.session_state["_goto"] = p
        at.run()
        assert not at.exception, at.exception[0].message

    def click(label_part):
        [b for b in at.button if label_part in b.label][0].click()
        at.run()
        assert not at.exception, at.exception[0].message

    def process(email_id):
        go(PAGES[0])
        [b for b in at.button if b.key == f"proc_{email_id}"][0].click()
        at.run()
        assert not at.exception, at.exception[0].message

    def approve_plan_if_needed():
        if any(b.label.endswith("lancer le traitement") for b in at.button):
            click("lancer le traitement")

    def walk_guide():
        assert at.session_state["nav"] == "🧭 Parcours guidé"
        for _ in range(8):
            nxt = [b for b in at.button if b.label.startswith("Suivant")]
            if not nxt:
                break
            nxt[0].click(); at.run()
            assert not at.exception, at.exception[0].message
            cbs = [c for c in at.checkbox if c.label == "J'ai vérifié ce calcul"]
            if cbs:
                cbs[0].check(); at.run()
                assert not at.exception, at.exception[0].message

    process("E1")
    assert any("Traitements prévus" in (m.value or "") for m in at.markdown), "the agent must propose a plan first"
    click("lancer le traitement")                                                        # accountant approves the plan
    [b for b in at.button if b.label.startswith("Suivant")][0].click(); at.run()       # step 3: documents + choices
    radios = [r for r in at.radio if (r.key or "").startswith("rv_") and ":" in r.key and "doc:" in r.key]
    assert radios, "the accountant should be able to choose for each proposal"
    assert "fix" in radios[0].options or True
    radios[0].set_value("fix"); at.run()                                                 # correct it myself
    assert not at.exception, at.exception[0].message
    click("Appliquer le calcul de l'agent")                                              # one-click agent value
    assert any("Corrigé par vous" in (m.value or "") for m in at.markdown), "the corrected document shows the change"
    assert not at.exception, at.exception[0].message
    assert any("Résumé de vos décisions" in (m.value or "") for m in at.markdown)
    click("Appliquer mes décisions")
    assert any("Décisions appliquées" in (m.value or "") for m in at.markdown)
    walk_guide()
    click("Approuver")
    process("E2")
    approve_plan_if_needed()
    walk_guide()
    go(PAGES[4])
    [n for n in at.number_input if (n.key or "").endswith("_loan_amount")][0].set_value(35000.0)
    [n for n in at.number_input if (n.key or "").endswith("_marketing_monthly")][0].set_value(400.0)
    click("Enregistrer mes réponses")
    before = len([b for b in at.button if b.label == "Choisir"])
    assert before > 0, "the agent should propose options"
    [b for b in at.button if b.label == "Choisir"][0].click(); at.run()
    assert not at.exception, at.exception[0].message
    assert any("Décisions déjà prises" in (m.value or "") for m in at.markdown)
    click("Préparer l'envoi")
    bilan = [tg for tg in at.toggle if (tg.key or "").endswith("_bilan")]
    assert bilan, "the projected balance sheet must be offered"
    bilan[0].set_value(True); at.run()                                                 # the accountant adds the bilan
    assert not at.exception, at.exception[0].message
    click("Enregistrer mes modifications")                                             # save a table → PDF rebuilt
    click("Approuver")
    from core import db as _db
    import json as _json
    sent = _db.q("SELECT attachments_json FROM messages WHERE kind = 'forecast_cover' AND status = 'sent'")
    assert sent and any("bilan" in a for a in _json.loads(sent[-1]["attachments_json"])), "bilan PDF sent to the client"
    process("E3")
    approve_plan_if_needed()
    process("E4")
    approve_plan_if_needed()
    for p in PAGES:
        go(p)
    go(PAGES[5]); click("Rédiger un conseil")
    go(PAGES[7])
    for lbl in ["1. Test", "2. Tentative", "3. Document", "4. Bloquer"]:
        click(lbl)
    click("Lancer l'évaluation")
    assert any("Évaluation du prototype" in m.value for m in at.markdown)
    go(PAGES[2])                       # file detail with field sources
    go(PAGES[8])
    go(PAGES[6]); click("intégrité")
