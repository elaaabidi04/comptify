"""Comptfy — tableau de bord du comptable.   Run:  streamlit run app.py"""
from __future__ import annotations

import html
import json
import re
from copy import deepcopy
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from ai import llm
from core import audit, config, db
from core.db import loads
from finance import advisor, engine, incentives
from ingestion.normalize import money
from ingestion.reader import read_text
from pipeline import agent, approval, demo
from privacy import masker, vault

st.set_page_config(page_title="Comptfy — Agent IA du cabinet", page_icon="🧮", layout="wide")
db.init_db()

STATUS_COLORS = {"OK": "#16A34A", "ILLISIBLE": "#DC2626", "DOUBLON": "#7C3AED", "INCOHERENT": "#DC2626",
                 "EXPIRE": "#F59E0B", "ANOMALIE": "#EA580C", "NOUVEAU": "#64748B", "EXTRAIT": "#64748B", "ECARTE": "#475569"}
STATUS_FR = {"OK": "OK", "ILLISIBLE": "Illisible", "DOUBLON": "Doublon", "INCOHERENT": "Incohérent",
             "EXPIRE": "Expiré", "ANOMALIE": "Anomalie", "NOUVEAU": "Nouveau", "EXTRAIT": "Extrait", "ECARTE": "Écarté par vous"}
KIND_FR = {"missing_doc_request": "Demande de pièces", "forecast_cover": "Envoi du prévisionnel", "reply": "Réponse au client",
           "monthly_request": "Suivi mensuel", "advice": "Conseil au client", "client_email": "E-mail du client"}
LEVEL_ICON = {"high": "🔴", "medium": "🟠", "low": "🔵", "ok": "✅"}
GUIDE = "🧭 Parcours guidé"
PAGES = ["📥 Boîte de réception", GUIDE, "🗂️ Dossiers", "📄 Dossier", "✅ Validation", "📈 Prévisionnel",
         "📊 Suivi mensuel", "🧾 Journal d'audit", "🔒 Sécurité", "⚙️ Paramètres"]

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');
html, body, [class*="css"], .stApp, button, input, textarea, select { font-family: 'Inter', 'Segoe UI', system-ui, sans-serif !important; }
.stApp { background: #F4F6FA; }
.block-container { padding-top: 1.6rem !important; padding-bottom: 3rem !important; max-width: 1350px; }
[data-testid="stAppDeployButton"], [data-testid="stMainMenu"], footer, [data-testid="stDecoration"] { display: none !important; }
[data-testid="stHeader"] { background: transparent; height: 2.2rem; }

/* ---------- sidebar = real navigation ---------- */
section[data-testid="stSidebar"] { background: linear-gradient(180deg, #0B1F33 0%, #102A43 100%); border-right: none; }
section[data-testid="stSidebar"] * { color: #CBD5E1; }
section[data-testid="stSidebar"] .brand { display:flex; align-items:center; gap:10px; margin: 0 0 4px 0; }
section[data-testid="stSidebar"] .brand .logo { width:38px; height:38px; border-radius:10px; background: linear-gradient(135deg,#14B8A6,#0F766E);
  display:flex; align-items:center; justify-content:center; color:#fff !important; font-weight:800; font-size:1.15rem; }
section[data-testid="stSidebar"] .brand .name { color:#fff !important; font-weight:800; font-size:1.25rem; letter-spacing:-0.02em; }
section[data-testid="stSidebar"] .tagline { font-size:0.78rem; color:#94A3B8 !important; line-height:1.35; margin-bottom:14px; }
section[data-testid="stSidebar"] [data-testid="stRadioOption"] > div > div:first-child { display: none; }
section[data-testid="stSidebar"] [data-testid="stRadioOption"] { width:100%; padding: 8px 12px; border-radius: 9px; margin: 1px 0; transition: background .15s; }
section[data-testid="stSidebar"] [data-testid="stRadioOption"]:hover { background: rgba(255,255,255,0.06); }
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] { background: rgba(20,184,166,0.18); box-shadow: inset 3px 0 0 #14B8A6; }
section[data-testid="stSidebar"] [data-testid="stRadioOption"][data-selected="true"] p { color:#fff !important; font-weight:600; }
section[data-testid="stSidebar"] [data-testid="stRadioOption"] p { font-size: 0.93rem; }
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] { gap: 0 !important; width:100%; }
section[data-testid="stSidebar"] [data-testid="stRadioGroup"] > div, section[data-testid="stSidebar"] [data-testid="stRadio"] { width:100%; }
section[data-testid="stSidebar"] input { background:#0B1F33 !important; color:#E2E8F0 !important; }
section[data-testid="stSidebar"] [data-testid="stTextInputRootElement"] { background:#0B1F33; border:1px solid #334155; border-radius:8px; }
section[data-testid="stSidebar"] [data-testid="stWidgetLabel"] p { font-size:0.75rem; text-transform:uppercase; letter-spacing:.06em; color:#64748B !important; }
section[data-testid="stSidebar"] .side-note { font-size:0.8rem; border-radius:9px; padding:9px 11px; margin:8px 0; line-height:1.35; }
section[data-testid="stSidebar"] .side-note.warn { background: rgba(245,158,11,0.15); color:#FCD34D !important; border:1px solid rgba(245,158,11,0.35); }
section[data-testid="stSidebar"] .side-note.info { background: rgba(56,189,248,0.10); color:#7DD3FC !important; border:1px solid rgba(56,189,248,0.3); }
section[data-testid="stSidebar"] .side-note.ai { background: rgba(255,255,255,0.04); color:#94A3B8 !important; border:1px solid #1E3A5F; }
section[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"] { background: transparent; border:1px solid #334155; color:#CBD5E1; }
section[data-testid="stSidebar"] [data-testid="stBaseButton-secondary"]:hover { border-color:#14B8A6; color:#fff; }
section[data-testid="stSidebar"] hr { border-color:#1E3A5F; }

/* ---------- page header ---------- */
.page-head { background: linear-gradient(120deg, #0B1F33 0%, #0F4C5C 60%, #0F766E 100%); color:#fff; border-radius:16px;
  padding: 22px 26px; margin-bottom: 18px; box-shadow: 0 8px 24px rgba(15,23,42,0.12); }
.page-head .kicker { font-size:0.72rem; letter-spacing:.14em; text-transform:uppercase; color:#99F6E4; font-weight:600; }
.page-head h1 { color:#fff !important; font-size:1.75rem !important; font-weight:800 !important; margin: 4px 0 2px 0 !important; padding:0 !important; letter-spacing:-0.02em; }
.page-head .sub { color:#CBD5E1; font-size:0.92rem; margin:0; }

/* ---------- cards & widgets ---------- */
[data-testid="stMetric"] { background:#fff; border:1px solid #E5E9F0; border-radius:14px; padding:14px 16px; box-shadow: 0 1px 2px rgba(15,23,42,0.04); }
[data-testid="stMetricLabel"] p { color:#64748B !important; font-size:0.8rem !important; font-weight:600; text-transform:uppercase; letter-spacing:.04em; }
[data-testid="stMetricValue"] { font-weight:700; color:#0F172A; font-size:1.65rem !important; }
[data-testid="stVerticalBlockBorderWrapper"], div[data-testid="stLayoutWrapper"] > div[data-testid="stVerticalBlock"][style*="border"] {
  background:#fff; border-radius:14px !important; border:1px solid #E5E9F0 !important; box-shadow: 0 1px 3px rgba(15,23,42,0.05); }
[data-testid="stExpander"] { background:#fff; border-radius:12px; border:1px solid #E5E9F0; }
[data-testid="stExpander"] details { border:none !important; }
[data-testid="stExpander"] summary:hover { background:#F8FAFC; border-radius:12px; }
.stButton button, .stDownloadButton button, [data-testid="stPopover"] button { border-radius:10px; font-weight:600; }
[data-testid="stBaseButton-primary"] { background: linear-gradient(135deg,#14B8A6,#0F766E); border:none; box-shadow: 0 4px 12px rgba(15,118,110,0.25); }
[data-testid="stBaseButton-primary"]:hover { filter: brightness(1.05); }
[data-testid="stBaseButton-secondary"] { background:#fff; border:1px solid #D7DEE8; }
.stTabs [data-baseweb="tab-list"] { gap: 4px; border-bottom: 1px solid #E5E9F0; }
.stTabs [data-baseweb="tab"] { padding: 8px 14px; border-radius: 8px 8px 0 0; font-weight:600; color:#64748B; }
.stTabs [aria-selected="true"] { color:#0F766E !important; }
[data-testid="stDataFrame"], [data-testid="stTable"] { border:1px solid #E5E9F0; border-radius:12px; overflow:hidden; background:#fff; }
[data-testid="stAlert"] { border-radius:12px; }
h2, h3 { font-weight:700 !important; letter-spacing:-0.01em; color:#0F172A; }
.stSelectbox [data-baseweb="select"] > div, .stTextInput [data-baseweb="input"], .stTextArea textarea, .stNumberInput input { border-radius:10px !important; }

/* ---------- custom components ---------- */
.badge{display:inline-block;white-space:nowrap;padding:3px 10px;border-radius:999px;color:#fff;font-size:0.74rem;font-weight:700;letter-spacing:.02em}
.chip{display:inline-block;padding:2px 9px;border-radius:999px;background:#EEF2F7;color:#334155;font-size:0.75rem;font-weight:600;margin-right:4px}
.chip.teal{background:#CCFBF1;color:#115E59}.chip.amber{background:#FEF3C7;color:#92400E}.chip.red{background:#FEE2E2;color:#991B1B}
.mail{background:#F8FAFC;border:1px solid #E5E9F0;border-radius:12px;padding:14px 16px;font-size:0.93rem;line-height:1.55;color:#1E293B}
.stepper{display:flex;align-items:flex-start;background:#fff;border:1px solid #E5E9F0;border-radius:14px;padding:16px 10px 12px;margin:8px 0 16px}
.stepper .st{flex:1;text-align:center;position:relative}
.stepper .st:not(:last-child)::after{content:"";position:absolute;top:17px;left:calc(50% + 22px);right:calc(-50% + 22px);height:3px;border-radius:2px;background:#E2E8F0}
.stepper .st.done:not(:last-child)::after{background:#14B8A6}
.stepper .dot{width:36px;height:36px;border-radius:50%;line-height:36px;margin:0 auto;font-weight:800;font-size:0.9rem;background:#E2E8F0;color:#64748B}
.stepper .st.done .dot{background:#0F766E;color:#fff}
.stepper .st.cur .dot{background:#F59E0B;color:#fff;box-shadow:0 0 0 5px rgba(245,158,11,0.2)}
.stepper .lbl{font-size:0.8rem;font-weight:600;color:#334155;margin-top:7px;padding:0 4px}
.stepper .tm{font-size:0.7rem;color:#94A3B8}
.mailcard{display:flex;gap:14px;align-items:flex-start}
.avatar{width:42px;height:42px;border-radius:50%;background:linear-gradient(135deg,#0F4C5C,#14B8A6);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;flex-shrink:0}
.mailcard .subj{font-weight:700;color:#0F172A;font-size:1rem}
.mailcard .meta{color:#64748B;font-size:0.82rem;margin:2px 0 6px}
.kcol{background:#E8EDF4;border-radius:12px;padding:10px 10px 2px;margin-bottom:10px}
.kcol .khead{display:flex;justify-content:space-between;align-items:center;font-weight:700;color:#334155;font-size:0.88rem;margin:2px 4px 10px}
.kcol .kcount{background:#fff;border-radius:999px;padding:1px 9px;font-size:0.75rem;color:#475569}
.vtile{background:#fff;border:1px solid #E5E9F0;border-left:5px solid;border-radius:12px;padding:10px 14px;min-height:104px;margin-bottom:12px}
.vtile .vl{color:#64748B;font-size:0.76rem;font-weight:600;text-transform:uppercase;letter-spacing:.03em}.vtile .vv{font-size:1.9rem;font-weight:800;line-height:1.2}
.vs{color:#64748B;font-size:0.76rem}
.vsec{display:flex;align-items:center;gap:10px;margin:26px 0 12px;font-weight:800;font-size:1.2rem;color:#0F172A}
.vsec span{background:#0F766E;color:#fff;border-radius:999px;width:28px;height:28px;display:inline-flex;align-items:center;justify-content:center;font-size:0.9rem}
.vsec small{font-weight:500;color:#64748B;font-size:0.8rem}
.vdochead{display:flex;justify-content:space-between;align-items:center;background:#fff;border:1px solid #E5E9F0;border-radius:12px;padding:10px 14px;margin-bottom:8px}
.vdt{font-weight:800;color:#0F172A;font-size:1.02rem}
.vcheck{font-size:0.84rem;padding:6px 10px;border-radius:8px;margin-bottom:4px;background:#F8FAFC;border:1px solid #EEF2F7}
.vcheck.bad{background:#FEF2F2;border-color:#FECACA}
.vcard{background:#fff;border:1px solid #E5E9F0;border-top:4px solid;border-radius:12px;padding:10px 12px;margin-bottom:6px;font-weight:800;color:#0F172A}
.ioitem{font-size:0.86rem;color:#1E293B;padding:7px 10px;border-bottom:1px solid #EEF2F7}
.alert-line.ok{border-left:4px solid #16A34A}
.chip{display:inline-block;padding:3px 10px;border-radius:999px;font-size:0.76rem;font-weight:600}
.qsec{margin:18px 0 6px;font-weight:800;color:#0F766E;font-size:1rem;border-bottom:2px solid #CCFBF1;padding-bottom:4px}
.qq{font-weight:600;color:#0F172A;font-size:0.9rem}.qw{color:#64748B;font-size:0.76rem}
.stp{display:flex;align-items:center;gap:10px;font-weight:800;color:#0F172A;font-size:1.02rem;margin-bottom:4px}
.stp span{color:#fff;border-radius:999px;width:26px;height:26px;display:inline-flex;align-items:center;justify-content:center;font-size:0.85rem}
.sgt{font-weight:800;color:#0F172A;font-size:1.05rem}.sgw{color:#475569;font-size:0.85rem;margin:2px 0 10px}
.opt{background:#F8FAFC;border:1px solid #E5E9F0;border-radius:12px;padding:10px 12px;min-height:200px;margin-bottom:6px}
.opt.rec{background:#F0FDFA;border:2px solid #14B8A6}
.opt .star{font-size:0.72rem;font-weight:800;color:#0F766E;margin-bottom:2px}
.opt .ol{font-weight:800;color:#0F172A;font-size:0.95rem}.opt .od{color:#64748B;font-size:0.78rem;margin:3px 0 8px;min-height:34px}
.eff{display:flex;justify-content:space-between;gap:6px;font-size:0.78rem;border-top:1px dashed #E2E8F0;padding:4px 0}
.eff span{color:#64748B}.eff b{text-align:right}
.tl{display:flex;gap:12px;background:#fff;border:1px solid #E5E9F0;border-radius:12px;padding:10px 14px;margin-bottom:8px}
.tln{width:28px;height:28px;border-radius:50%;background:#0F766E;color:#fff;display:flex;align-items:center;justify-content:center;font-weight:700;flex:none}
.tlt{font-weight:800;color:#0F172A}.tlt small{font-weight:500;color:#64748B}.tl ul{margin:4px 0 0 0;padding-left:18px;font-size:0.84rem;color:#334155}
.uses{font-size:0.8rem;color:#475569;margin-top:4px;line-height:2}
.dbx{font-weight:800;color:#0F172A;font-size:0.92rem}.dbx small{font-weight:500;color:#64748B}
.dadd{color:#166534;background:#DCFCE7;padding:1px 6px;border-radius:6px}
.ddel{color:#991B1B;background:#FEE2E2;padding:1px 6px;border-radius:6px;text-decoration:line-through}
.dsame{color:#475569}
.fcard{background:#fff;border:1px solid #E5E9F0;border-left:4px solid #0F766E;border-radius:10px;padding:10px 12px;margin-bottom:6px}
.fcard .t{font-weight:700;color:#0F172A;font-size:0.92rem}.fcard .s{color:#64748B;font-size:0.78rem;margin-top:2px}
.alert-line{background:#fff;border:1px solid #E5E9F0;border-radius:10px;padding:9px 12px;margin:6px 0;font-size:0.92rem}
.alert-line.high{border-left:4px solid #DC2626}.alert-line.medium{border-left:4px solid #F59E0B}.alert-line.low{border-left:4px solid #3B82F6}
</style>""", unsafe_allow_html=True)


# ---- helpers -------------------------------------------------------------------------------

def page_header(kicker: str, title: str, sub: str = ""):
    st.markdown(f"<div class='page-head'><div class='kicker'>{kicker}</div><h1>{title}</h1>"
                f"<p class='sub'>{sub}</p></div>", unsafe_allow_html=True)


def alert_line(level: str, text: str):
    st.markdown(f"<div class='alert-line {level}'>{LEVEL_ICON.get(level, '')} {html.escape(text)}</div>",
                unsafe_allow_html=True)


def badge(status: str) -> str:
    return f"<span class='badge' style='background:{STATUS_COLORS.get(status, '#607d8b')}'>{STATUS_FR.get(status, status)}</span>"


def mail_box(text: str, lang: str = "fr"):
    direction = "rtl" if lang == "ar" else "ltr"
    align = "right" if lang == "ar" else "left"
    safe = html.escape(text).replace("\n", "<br>")
    st.markdown(f"<div class='mail' style='white-space:normal;direction:{direction};text-align:{align}'>{safe}</div>",
                unsafe_allow_html=True)


def go_to(page: str, **state):
    st.session_state.update(state)
    st.session_state["_goto"] = page
    st.rerun()


def client_name(client_id: int) -> str:
    c = db.q1("SELECT display_name FROM clients WHERE id = ?", (client_id,))
    return c["display_name"] if c else "?"


def files_df() -> list[dict]:
    rows = db.q("SELECT f.*, c.display_name, c.kind FROM files f JOIN clients c ON c.id = f.client_id ORDER BY f.priority, f.id DESC")
    for r in rows:
        r["docs"] = db.q("SELECT status, replaced_by FROM documents WHERE file_id = ?", (r["id"],))
    return rows


FIELD_FR = {"supplier": "Fournisseur", "supplier_tax_id": "Matricule fiscal", "doc_number": "Numéro", "date": "Date",
            "validity_date": "Validité", "fodec": "FODEC", "timbre": "Droit de timbre", "total_ttc": "Total TTC"}


def source_line(raw: str, value: str | None) -> str:
    if not raw or not value:
        return "—"
    for ln in raw.splitlines():
        if value in ln:
            return ln.strip()[:110]
    return "valeur non retrouvée telle quelle : à vérifier"


def tnd(x) -> str:
    return "—" if x is None else f"{x:,.0f} TND".replace(",", " ")


# ---- sidebar -------------------------------------------------------------------------------

with st.sidebar:
    st.markdown("<div class='brand'><div class='logo'>C</div><div class='name'>Comptfy</div></div>"
                "<div class='tagline'>Agent IA du cabinet<br>L'IA propose · Python vérifie · le comptable décide</div>",
                unsafe_allow_html=True)
    st.session_state.setdefault("approver", "Mme Comptable (démo)")
    st.session_state["approver"] = st.text_input("Comptable connecté", st.session_state["approver"])
    if "_goto" in st.session_state:
        st.session_state["nav"] = st.session_state.pop("_goto")
    st.session_state.setdefault("nav", PAGES[0])
    page = st.radio("Navigation", PAGES, key="nav", label_visibility="collapsed")
    n_plans = db.q1("SELECT COUNT(*) AS n FROM files WHERE stage = 'awaiting_plan'")["n"]
    if n_plans:
        st.markdown(f"<div class='side-note warn'>🧭 {n_plans} plan(s) de traitement à approuver</div>", unsafe_allow_html=True)
    n_pending = len(approval.pending())
    if n_pending:
        st.markdown(f"<div class='side-note warn'>⏳ {n_pending} brouillon(s) en attente de votre validation</div>",
                    unsafe_allow_html=True)
    st.divider()
    st.markdown(f"<div class='side-note ai'>🤖 {llm.provider_label()}</div>", unsafe_allow_html=True)
    sim = db.get_settings().get("simulated_today")
    if sim:
        st.markdown(f"<div class='side-note info'>🗓️ Mode démo : date simulée au {sim}</div>", unsafe_allow_html=True)
    if st.button("🔄 Réinitialiser la démo", width="stretch"):
        demo.reset_demo()
        st.session_state.pop("file_id", None)
        st.session_state.pop("last_trace", None)
        st.session_state["_goto"] = PAGES[0]
        st.rerun()

if not db.q("SELECT id FROM clients LIMIT 1"):
    demo.reset_demo()


# =============================================================================================
# 1. INBOX
# =============================================================================================
def page_inbox():
    page_header("Étape 1 · Demandes", "Boîte de réception", "Chaque e-mail est masqué avant tout appel à l'IA, puis l'agent traite le dossier jusqu'à ce qu'il ait besoin de vous ou du client.")
    files = files_df()
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("En attente de validation", sum(f["status"] == "EN_ATTENTE_VALIDATION" for f in files))
    c2.metric("En attente de documents", sum(f["status"] == "EN_ATTENTE_DOCUMENTS" for f in files))
    c3.metric("Startups en suivi", db.q1("SELECT COUNT(*) n FROM clients WHERE kind='startup'")["n"])
    c4.metric("Dossiers terminés", sum(f["status"] in ("TERMINE",) for f in files))
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)
    st.markdown("#### Messages reçus <span class='chip'>triés par priorité</span>", unsafe_allow_html=True)
    from pipeline import priority
    mails = demo.inbox()
    for e in mails:
        e["prio"] = priority.score(e)
    mails.sort(key=lambda e: (e["processed"], e["prio"]["rank"], -e["prio"]["score"]))
    with st.expander("ℹ️ Comment l'agent classe les e-mails"):
        st.markdown("Un score transparent, chaque point est expliqué sur l'e-mail :\n"
                    "- **Échéance fiscale** (TVA, saisie du mois) : déclaration mensuelle le 20 → J-5 : +35 · J-10 : +20\n"
                    "- **Urgence exprimée** (« urgent », « avant le… », « عاجل »…) : +25\n"
                    "- **Financement en jeu** (prêt, banque, BFPME) : +15\n"
                    "- **Réponse à une demande en cours** (le dossier peut avancer) : +15\n"
                    "- **Ancienneté** : > 48 h : +15 · > 24 h : +8\n"
                    "- **Startup en suivi** : +10 · **simple question sans pièce** : −10\n\n"
                    "**Haute** ≥ 50 · **moyenne** 25–49 · **basse** < 25. Les e-mails déjà traités passent en bas.")
    for e in mails:
        with st.container(border=True):
            a, b = st.columns([5, 1], vertical_alignment="center")
            lang = "ar" if any("؀" <= ch <= "ۿ" for ch in e["body"]) else "fr"
            initials = "".join(w[0] for w in e["from"].split("@")[0].replace(".", " ").split()[:2]).upper()
            chips = f"<span class='chip'>📎 {len(e['attachments'])} pièce(s)</span>"
            if lang == "ar":
                chips += "<span class='chip amber'>العربية</span>"
            chips += ("<span class='chip teal'>✓ traité</span>" if e["processed"] else "<span class='chip red'>nouveau</span>")
            pr = e["prio"]
            if not e["processed"]:
                color = {"haute": "#DC2626", "moyenne": "#D97706", "basse": "#64748B"}[pr["level"]]
                chips += (f"<span class='chip' style='background:{color};color:#fff'>Priorité {pr['level']} · {pr['score']} pts</span>")
            a.markdown(f"<div class='mailcard'><div class='avatar'>{initials}</div><div>"
                       f"<div class='subj'>{html.escape(e['subject'])}</div>"
                       f"<div class='meta'>{e['from']} · {e['received_at'][:16].replace('T', ' à ')}</div>{chips}</div></div>",
                       unsafe_allow_html=True)
            with a.expander("Lire l'e-mail (vue locale, non masquée)" + ("" if e["processed"] else " · pourquoi cette priorité")):
                if not e["processed"]:
                    for r_ in pr["reasons"]:
                        io_item(html.escape(r_))
                mail_box(e["body"], lang)
                st.caption("Pièces jointes : " + ", ".join(e["attachments"]))
            if e["processed"]:
                b.markdown("<div style='text-align:center;color:#0F766E;font-weight:700'>✓ Traité</div>", unsafe_allow_html=True)
            elif b.button("Traiter ▶", key=f"proc_{e['id']}", type="primary", width="stretch"):
                with st.spinner("L'agent travaille…"):
                    fid, trace = demo.process(e["id"])
                st.session_state["last_trace"] = (fid, trace)
                st.session_state[f"gstep_{fid}"] = 0 if agent.get_file(fid)["stage"] == "awaiting_plan" else 1
                go_to(GUIDE, file_id=fid)
    with st.expander("➕ Nouveau dossier : déposer vos propres fichiers (PDF fictifs uniquement)"):
        st.caption("Simule un e-mail reçu d'un client avec ses pièces jointes. Utilisez uniquement des données fictives "
                   "(règle du hackathon). Si le client a un dossier en attente de pièces, l'envoi y est rattaché.")
        known = db.q("SELECT * FROM clients ORDER BY id")
        options = ["Nouveau client"] + [f"{c['display_name']} · {c['email']}" for c in known]
        pick = st.selectbox("Client", options, key="man_client")
        if pick == "Nouveau client":
            c1, c2 = st.columns(2)
            m_name = c1.text_input("Nom du client (fictif)", "Yasmine Trabelsi", key="man_name")
            m_email = c2.text_input("E-mail (fictif)", "yasmine.trabelsi@example.tn", key="man_email")
            m_company = c1.text_input("Société (fictive)", "Café Yasmine SUARL", key="man_company")
            m_name_ar = c2.text_input("Nom en arabe (facultatif)", "", key="man_name_ar")
            m_kind = c1.selectbox("Type de client", ["startup", "normal"], key="man_kind",
                                  format_func=lambda k: "Startup / création" if k == "startup" else "Client courant")
            client = {"name": m_name, "email": m_email, "company": m_company, "name_ar": m_name_ar or None,
                      "kind": m_kind, "language": "fr"}
        else:
            c = known[options.index(pick) - 1]
            client = {"name": c["display_name"], "email": c["email"], "name_ar": c.get("display_name_ar"),
                      "kind": c["kind"], "language": c["language"]}
        m_subject = st.text_input("Objet", "Demande d'étude prévisionnelle — café à Sousse", key="man_subject")
        m_body = st.text_area("Message du client", height=170, key="man_body", value=(
            "Bonjour,\n\nJe souhaite ouvrir un café à Sousse avec un démarrage prévu le 1er mars 2027. "
            "Mon budget (apport personnel) est de 35 000 TND. Je prévois de vendre environ 3 000 consommations par mois "
            "une fois lancé, à un prix moyen de 4,500 TND HT. Le coût des matières représente environ 35 % du prix. "
            "Mes clients paient comptant.\n\nNous serons 3 employés (environ 1 000 TND brut chacun).\n\n"
            "Pouvez-vous préparer mon étude prévisionnelle pour une demande de prêt BFPME ? Les devis sont en pièces jointes.\n\n"
            "Cordialement"))
        files = st.file_uploader("Pièces jointes (PDF)", type=["pdf", "txt"], accept_multiple_files=True, key="man_files")
        if st.button("Envoyer au cabinet et lancer l'agent ▶", type="primary", disabled=not (files and client["email"])):
            with st.spinner("L'agent travaille…"):
                fid, trace = demo.process_manual(client, m_subject, m_body, [(f.name, f.getvalue()) for f in files])
            st.session_state["last_trace"] = (fid, trace)
            st.session_state[f"gstep_{fid}"] = 0 if agent.get_file(fid)["stage"] == "awaiting_plan" else 1
            go_to(GUIDE, file_id=fid)
    if st.session_state.get("last_trace"):
        fid, trace = st.session_state["last_trace"]
        st.markdown(f"#### 🤖 Ce que l'agent vient de faire · dossier #{fid}")
        items = "".join(
            f"<div style='display:flex;gap:12px;margin:0 0 10px'><div style='width:28px;height:28px;line-height:28px;"
            f"border-radius:50%;background:#0F766E;color:#fff;text-align:center;font-weight:700;font-size:0.8rem;flex-shrink:0'>{i}</div>"
            f"<div><div style='font-weight:700;color:#0F172A'>{html.escape(t['action'])}</div>"
            f"<div style='color:#334155'>{html.escape(str(t['result']))}</div>"
            f"<div style='color:#94A3B8;font-size:0.8rem'>Pourquoi : {html.escape(str(t['reason']))}</div></div></div>"
            for i, t in enumerate(trace, 1))
        st.markdown(f"<div class='mail' style='background:#fff'>{items}</div>", unsafe_allow_html=True)
        c1, c2 = st.columns(2)
        if c1.button("Ouvrir le dossier"):
            go_to("📄 Dossier", file_id=fid)
        if approval.pending(fid) and c2.button("Aller à la validation", type="primary"):
            go_to("✅ Validation", file_id=fid)


# =============================================================================================
# 2. BOARD
# =============================================================================================
def page_board():
    page_header("Suivi des dossiers", "Dossiers", "Où en est chaque client : reçu, en attente de pièces, en attente de votre validation, en suivi, terminé.")
    cols = st.columns(5)
    order = ["RECU", "EN_ATTENTE_DOCUMENTS", "EN_ATTENTE_VALIDATION", "SUIVI_STARTUP", "TERMINE"]
    accent = {"RECU": "#64748B", "EN_ATTENTE_DOCUMENTS": "#3B82F6", "EN_ATTENTE_VALIDATION": "#F59E0B",
              "SUIVI_STARTUP": "#14B8A6", "TERMINE": "#16A34A"}
    files = files_df()
    for col, status in zip(cols, order):
        items = [x for x in files if x["status"] == status]
        with col:
            st.markdown(f"<div class='kcol'><div class='khead'><span>{agent.STATUS_LABELS[status]}</span>"
                        f"<span class='kcount'>{len(items)}</span></div></div>", unsafe_allow_html=True)
            for f in items:
                bad = sum(d["status"] in ("ILLISIBLE", "INCOHERENT", "EXPIRE", "ANOMALIE") and not d["replaced_by"]
                          for d in f["docs"])
                st.markdown(f"<div class='fcard' style='border-left-color:{accent[status]}'><div class='t'>#{f['id']} · "
                            f"{html.escape(f['display_name'])}</div><div class='s'>{agent.REQUEST_LABELS.get(f['request_type'], 'Nouveau')}</div>"
                            f"<div class='s'>📎 {len(f['docs'])} pièce(s) · {'⚠️ ' + str(bad) + ' à traiter' if bad else '✓ pièces OK'}"
                            + (f" · {f['period']}" if f["period"] else "") + "</div></div>", unsafe_allow_html=True)
                if st.button("Ouvrir", key=f"open_{f['id']}", width="stretch"):
                    go_to("📄 Dossier", file_id=f["id"])


# =============================================================================================
# 3. FILE DETAIL
# =============================================================================================
def pick_file(label="Dossier") -> dict | None:
    files = files_df()
    if not files:
        st.info("Aucun dossier pour l'instant : traitez un e-mail dans la boîte de réception.")
        return None
    ids = [f["id"] for f in files]
    cur = st.session_state.get("file_id", ids[0])
    idx = ids.index(cur) if cur in ids else 0
    choice = st.selectbox(label, files, index=idx,
                          format_func=lambda f: f"#{f['id']} · {f['display_name']} · {agent.REQUEST_LABELS.get(f['request_type'], '—')}"
                                                f" · {agent.STATUS_LABELS.get(f['status'])}")
    st.session_state["file_id"] = choice["id"]
    return agent.get_file(choice["id"])


def stepper(file: dict):
    steps = agent.steps_status(file)
    parts = []
    for s in steps:
        cls = "done" if s["done"] else ("cur" if s.get("current") else "")
        mark = "✓" if s["done"] else s["n"]
        parts.append(f"<div class='st {cls}'><div class='dot'>{mark}</div><div class='lbl'>{s['name']}</div>"
                     f"<div class='tm'>{s['time'] or '&nbsp;'}</div></div>")
    st.markdown("<div class='stepper'>" + "".join(parts) + "</div>", unsafe_allow_html=True)


def page_file():
    page_header("Détail du dossier", "Dossier", "Les 6 étapes, les pièces et leurs contrôles, les messages, et tout ce que l'agent a fait.")
    file = pick_file()
    if not file:
        return
    cl = loads(file["checklist_json"], {})
    st.markdown(f"**Client :** {client_name(file['client_id'])} · **Type :** {agent.REQUEST_LABELS.get(file['request_type'], '—')}"
                f" · **Statut :** {agent.STATUS_LABELS.get(file['status'])} · **Résumé :** {file['summary'] or '—'}")
    stepper(file)
    if approval.pending(file["id"]):
        if st.button("✅ Un brouillon attend votre validation", type="primary"):
            go_to("✅ Validation", file_id=file["id"])
    t1, t2, t3, t4, t5 = st.tabs(["Pièces", "Checklist", "Messages", "Journal de l'agent", "Ce qui part vers l'IA"])
    with t1:
        for d in agent.get_docs(file["id"]):
            replaced = f" · remplacé par le document #{d['replaced_by']}" if d["replaced_by"] else ""
            with st.expander(f"{d['filename']} — {STATUS_FR.get(d['status'], d['status'])}{replaced}"):
                st.markdown(f"{badge(d['status'])} &nbsp; type : **{d['doc_type'] or '—'}** · langue : {d['language'] or '—'}",
                            unsafe_allow_html=True)
                for r in d["reasons"]:
                    st.markdown(f"⚠️ {r}")
                if d["checks"]:
                    st.dataframe(pd.DataFrame([{"Contrôle": c["check"], "OK": "✅" if c["passed"] else "❌", "Détail": c["detail"]}
                                               for c in d["checks"]]), hide_index=True, width="stretch")
                f = d["fields"]
                raw = read_text(Path(d["path"]))["text"] if Path(d["path"]).exists() else ""
                if f:
                    rows = []
                    keys = ["supplier", "supplier_tax_id", "doc_number", "date", "validity_date", "fodec", "timbre", "total_ttc"]
                    if d["doc_type"] in ("devis", "proforma", "facture"):
                        for k in keys:
                            v = f.get(k)
                            val = masker.unmask(str(v)) if v else None
                            if val is None and (k == "fodec" or (k == "validity_date" and d["doc_type"] == "facture")):
                                continue   # optional fields
                            rows.append({"Champ": FIELD_FR.get(k, k), "Valeur extraite": val or "inconnu",
                                         "Ligne du document (source)": source_line(raw, val) if val else
                                         "absent ou illisible : à vérifier par le comptable"})
                        for k, v in f.get("ht_by_rate", {}).items():
                            rows.append({"Champ": f"HT {k} %", "Valeur extraite": v, "Ligne du document (source)": source_line(raw, v)})
                        for k, v in f.get("vat_by_rate", {}).items():
                            rows.append({"Champ": f"TVA {k} %", "Valeur extraite": v, "Ligne du document (source)": source_line(raw, v)})
                        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
                    for issue in f.get("issues", []):
                        st.markdown(f"🚩 {issue}")
                    if f.get("lines"):
                        st.dataframe(pd.DataFrame(f["lines"]), hide_index=True, width="stretch")
                    if f.get("bank"):
                        st.dataframe(pd.DataFrame(f["bank"].get("ops", [])), hide_index=True, width="stretch")
                    if f.get("lease"):
                        st.json(f["lease"])
                if raw:
                    with st.popover("Texte lu sur le document (vue locale)"):
                        st.code(raw[:4000])
                elif d["status"] == "ILLISIBLE":
                    st.caption("Aucun texte exploitable : rien n'a été deviné, une copie nette est demandée au client.")
                p = Path(d["path"])
                if p.exists():
                    st.download_button("Télécharger l'original (local)", p.read_bytes(), file_name=p.name, key=f"dl_{d['id']}")
    with t2:
        if not cl:
            st.info("Checklist non encore construite.")
        else:
            st.markdown("**Pièces requises :** " + ", ".join(cl.get("required", [])))
            st.markdown("✅ Dossier complet" if cl.get("complete") else "⏳ Dossier incomplet")
            for m in cl.get("missing_labels", []):
                st.markdown(f"❌ Manquant : {m}")
            for r in cl.get("to_replace", []):
                st.markdown(f"🔁 À remplacer : {r['filename']} ({STATUS_FR.get(r['status'])})")
            for dname in cl.get("ignored_duplicates", []):
                st.markdown(f"🗑️ Doublon écarté : {dname}")
            for fl in cl.get("flagged", []):
                st.markdown(f"🚩 Anomalie signalée au comptable : {fl['filename']} — {', '.join(fl['reasons'])}")
    with t3:
        for m in db.q("SELECT * FROM messages WHERE file_id = ? ORDER BY id", (file["id"],)):
            arrow = "⬅️ Reçu" if m["direction"] == "in" else "➡️ Sortant"
            st.markdown(f"**{arrow} · {KIND_FR.get(m['kind'], m['kind'])} · #{m['id']} v{m['version']} · {m['status']}** · {m['created_at'][:16]}")
            mail_box(masker.unmask(m["subject"]) + "\n\n" + masker.unmask(m["masked_body"]), m["language"])
    with t4:
        rows = audit.entries(file["id"])
        st.dataframe(pd.DataFrame(rows)[["ts", "step", "action", "result", "actor", "model", "prompt_version"]]
                     if rows else pd.DataFrame(), hide_index=True, width="stretch")
    with t5:
        st.caption("Exactement ce qui a été transmis au modèle : uniquement des données masquées et des champs autorisés.")
        for c in approval.outgoing_payloads(file["id"]):
            with st.expander(f"{c['created_at'][11:19]} · {c['task']} · {c['provider']} · {c['prompt_version']}"):
                st.json(c["payload"])


# =============================================================================================
# 4. VALIDATION
# =============================================================================================
INTAKE_FR = {"activity": "Activité", "city": "Ville", "start_date": "Démarrage", "budget": "Budget / apport (TND)",
             "unit_price_ht": "Prix unitaire HT (TND)", "monthly_volume": "Volume mensuel", "variable_cost_rate": "Coût matières (%)",
             "client_payment_days": "Délai de paiement clients (jours)", "staff_count": "Effectif", "salary_gross": "Salaire brut (TND)",
             "funding_sought": "Financement visé", "period": "Période"}
CHECK_FR = {"mentions_obligatoires": "Mentions obligatoires", "calcul_lignes": "Calcul de chaque ligne (qté × prix)",
            "taux_tva": "Taux de TVA autorisés", "total_ht_par_taux": "Total HT par taux", "calcul_tva": "Calcul de la TVA",
            "calcul_fodec": "Calcul du FODEC", "total_ttc": "Total TTC", "droit_de_timbre": "Droit de timbre",
            "date": "Date du document", "validite_devis": "Validité du devis", "soldes_releve": "Soldes du relevé",
            "loyer": "Loyer du bail", "instructions_cachees": "Texte suspect adressé à l'IA", "doublon": "Doublon"}
DOC_FIELDS = [("supplier", "Fournisseur"), ("supplier_tax_id", "Matricule fiscal"), ("doc_number", "Numéro"),
              ("date", "Date"), ("validity_date", "Valable jusqu'au"), ("fodec", "FODEC"), ("timbre", "Droit de timbre"),
              ("total_ttc", "Total TTC")]
DOC_TYPE_FR = {"devis": "Devis", "facture": "Facture d'achat", "facture_vente": "Facture de vente", "proforma": "Facture pro forma", "releve_bancaire": "Relevé bancaire",
               "bail": "Contrat de bail", "autre": "Autre document"}
STATUS_DOT = {"INCOHERENT": "🔴", "ILLISIBLE": "⚫", "ANOMALIE": "🟠", "EXPIRE": "🟡", "DOUBLON": "🟣", "OK": "🟢", "ECARTE": "⚪"}
STATUS_ORDER = {"INCOHERENT": 0, "ILLISIBLE": 1, "ANOMALIE": 2, "EXPIRE": 3, "DOUBLON": 4, "OK": 5, "ECARTE": 6}


def io_item(text: str):
    st.markdown(f"<div class='ioitem'>{text}</div>", unsafe_allow_html=True)


def highlight_terms(d: dict) -> list[str]:
    """Text to box in red on the document, one group per failed check."""
    f, terms = d["fields"], []
    for c in d["checks"]:
        if c["passed"]:
            continue
        name, det = c["check"], c["detail"] or ""
        if name == "validite_devis" and f.get("validity_date"):
            terms.append(f["validity_date"])
        elif name == "doublon" and f.get("doc_number"):
            terms.append(f["doc_number"])
        elif name == "taux_tva":
            terms += [f"{n}%" for n in re.findall(r"(\d+)\s*%", det)]
        elif name == "mentions_obligatoires":
            low = det.lower()
            terms += [lbl for key, lbl in (("matricule", "Matricule fiscal"), ("date", "Date :"), ("numéro", "N°"),
                                           ("adresse", "Adresse")) if key in low]
        elif name == "calcul_lignes":
            terms += [x.strip() for x in det.split(":", 1)[-1].split(",")]
        elif name == "date" and f.get("date"):
            terms.append(f["date"])
        else:
            terms += {"total_ttc": ["Total TTC"], "calcul_tva": ["TVA 19", "TVA 7", "TVA 13"], "calcul_fodec": ["FODEC"],
                      "droit_de_timbre": ["timbre"], "soldes_releve": ["Solde"], "loyer": ["Loyer"],
                      "total_ht_par_taux": ["Total HT"]}.get(name, [])
    return [t for t in terms if t]


@st.cache_data(show_spinner=False)
def render_page(path: str, mtime: float, terms: tuple, page_no: int = 0, green: tuple = ()):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open(path)
    page = doc[min(page_no, len(doc) - 1)]
    hits = 0
    for t in green:                                  # what the accountant clicked: values used by the agent
        for r in page.search_for(t):
            page.draw_rect(fitz.Rect(r.x0 - 3, r.y0 - 2, r.x1 + 3, r.y1 + 2), color=(0.09, 0.55, 0.25),
                           fill=(0.73, 0.97, 0.82), fill_opacity=0.45, width=1.6, overlay=True)
    for t in terms:                                  # problems found by the checks
        for r in page.search_for(t):
            page.draw_rect(fitz.Rect(r.x0 - 3, r.y0 - 2, r.x1 + 3, r.y1 + 2), color=(0.86, 0.15, 0.15),
                           fill=(1, 0.85, 0.2), fill_opacity=0.35, width=1.6, overlay=True)
            hits += 1
    blocks = [fitz.Rect(b[:4]) for b in page.get_text("blocks")]
    bottom = max((r.y1 for r in blocks), default=page.rect.y1)
    right = max((r.x1 for r in blocks), default=page.rect.x1)
    clip = fitz.Rect(page.rect.x0, page.rect.y0, min(page.rect.x1, max(right + 30, page.rect.width * 0.6)),
                     min(page.rect.y1, bottom + 30))
    return page.get_pixmap(dpi=150, clip=clip).tobytes("png"), len(doc), hits


def line_rows(d: dict) -> list[dict]:
    from decimal import Decimal
    from ingestion.normalize import parse_amount
    out = []
    for ln in d["fields"].get("lines") or []:
        q, u, a = parse_amount(ln.get("qty")), parse_amount(ln.get("unit_price")), parse_amount(ln.get("amount_ht"))
        calc = (q * u) if (q is not None and u is not None) else None
        ok = calc is None or a is None or abs(calc - a) <= Decimal("0.01")
        out.append({"": "✅" if ok else "❌", "Désignation": masker.unmask(ln.get("label") or ""), "Qté": ln.get("qty"),
                    "P.U. HT": ln.get("unit_price"), "Montant écrit": ln.get("amount_ht"),
                    "Recalculé par l'agent": "—" if calc is None else f"{calc:,.3f}".replace(",", " ").replace(".", ","),
                    "TVA %": ln.get("vat_rate")})
    return out


def tile(col, label: str, value, color: str, sub: str = ""):
    col.markdown(f"<div class='vtile' style='border-left-color:{color}'><div class='vl'>{label}</div>"
                 f"<div class='vv' style='color:{color}'>{value}</div><div class='vs'>{html.escape(sub)}</div></div>",
                 unsafe_allow_html=True)


def decision_box(fid: int, item: dict):
    from pipeline import review
    store = st.session_state.setdefault(f"choices_{fid}", {})
    cur = store.get(item["id"], item["suggested"])
    with st.container(border=True):
        st.markdown(f"<div class='dbx'>🧑‍💼 Votre décision · <small>l'agent suggère : "
                    f"{review.LABELS[item['suggested']]}</small></div>", unsafe_allow_html=True)
        wkey = f"rv_{fid}_{item['id']}"
        store[item["id"]] = st.radio(
            "Décision", item["choices"], index=item["choices"].index(cur), horizontal=True, label_visibility="collapsed",
            key=wkey, format_func=lambda c: review.LABELS[c] + (" ⭐" if c == item["suggested"] else ""),
            on_change=lambda: store.__setitem__(item["id"], st.session_state[wkey]))   # list on the left updates at once


def _vals(*xs) -> list[str]:
    return [masker.unmask(str(x)).replace(" TND", "").strip() for x in xs if x not in (None, "")]


def check_terms(d: dict, name: str) -> list[str]:
    """The values a check used, to frame them on the document."""
    f = d["fields"]
    lines = f.get("lines") or []
    ht, vat = list((f.get("ht_by_rate") or {}).values()), list((f.get("vat_by_rate") or {}).values())
    bank, lease = f.get("bank") or {}, f.get("lease") or {}
    return {
        "mentions_obligatoires": _vals(f.get("supplier"), f.get("supplier_tax_id"), f.get("doc_number"), f.get("date")),
        "calcul_lignes": _vals(*[x for ln in lines for x in (ln.get("unit_price"), ln.get("amount_ht"))]),
        "taux_tva": [f"{r}%" for r in sorted({str(ln.get("vat_rate")) for ln in lines if ln.get("vat_rate")})],
        "total_ht_par_taux": ["Total HT"] + _vals(*ht, *[ln.get("amount_ht") for ln in lines]),
        "calcul_tva": _vals(*ht, *vat),
        "calcul_fodec": ["FODEC"] + _vals(f.get("fodec"), *ht),
        "total_ttc": ["Total TTC"] + _vals(*ht, *vat, f.get("fodec"), f.get("timbre"), f.get("total_ttc")),
        "droit_de_timbre": ["timbre"] + _vals(f.get("timbre")),
        "date": _vals(f.get("date")),
        "validite_devis": _vals(f.get("date"), f.get("validity_date")),
        "doublon": _vals(f.get("doc_number"), f.get("supplier")),
        "soldes_releve": _vals(bank.get("opening_balance"), bank.get("closing_balance"),
                               *[o.get("credit") or o.get("debit") for o in bank.get("ops") or []]),
        "loyer": _vals(lease.get("monthly_rent_ht"), lease.get("deposit")),
    }.get(name, [])


def edit_fields(d: dict):
    """The accountant corrects what the agent read; the checks run again on the corrected values."""
    from pipeline import review
    f = d["fields"]
    st.markdown("**✏️ Ce que l'agent a lu : corrigez directement**")
    fix = review.agent_fix(d)
    if fix:
        what = []
        if "total_ttc" in fix:
            what.append(f"Total TTC = {fix['total_ttc']}")
        if "lines" in fix:
            what.append("montants de ligne = quantité × prix")
        clicked = st.button("🪄 Appliquer le calcul de l'agent", type="primary", width="stretch", key=f"agentfix_{d['id']}")
        st.caption("Valeur proposée : " + " ; ".join(what))
        if clicked:
            res = review.correct_document(d["id"], fix, st.session_state["approver"])
            st.session_state["flash"] = f"{d['filename']} corrigé → {STATUS_FR.get(res['status'], res['status'])}"
            st.rerun()
        st.caption("Ou modifiez vous-même les valeurs ci-dessous, puis « Enregistrer ».")
    keys = [k for k, _ in DOC_FIELDS]
    ed = st.data_editor([{"Champ": lbl, "Valeur": masker.unmask(str(f.get(k) or ""))} for k, lbl in DOC_FIELDS],
                        hide_index=True, width="stretch", disabled=["Champ"], key=f"edf_{d['id']}")
    lines = f.get("lines") or []
    led = None
    if lines:
        st.markdown("**Lignes du document**")
        led = st.data_editor(pd.DataFrame(lines)[["label", "qty", "unit_price", "amount_ht", "vat_rate"]]
                             .rename(columns={"label": "Désignation", "qty": "Qté", "unit_price": "P.U. HT",
                                              "amount_ht": "Montant HT", "vat_rate": "TVA %"}),
                             hide_index=True, width="stretch", disabled=["Désignation"], key=f"edl_{d['id']}")
    if st.button("💾 Enregistrer mes corrections et revérifier", width="stretch", key=f"savefix_{d['id']}"):
        new = {k: (row["Valeur"] or "") for k, row in zip(keys, ed if isinstance(ed, list) else ed.to_dict("records"))}
        if led is not None:
            back = led.rename(columns={"Désignation": "label", "Qté": "qty", "P.U. HT": "unit_price",
                                       "Montant HT": "amount_ht", "TVA %": "vat_rate"}).to_dict("records")
            new["lines"] = [{**orig, **{k: str(v) for k, v in b.items()}} for orig, b in zip(lines, back)]
        res = review.correct_document(d["id"], new, st.session_state["approver"])
        st.session_state["flash"] = f"{d['filename']} : contrôles relancés → {STATUS_FR.get(res['status'], res['status'])}"
        st.rerun()


def doc_viewer(d: dict, docs: list[dict] | None = None, key: str = "", item: dict | None = None, fid: int | None = None):
    st.markdown(f"<div class='vdochead'><div><div class='vdt'>📄 {html.escape(d['filename'])}</div>"
                f"<div class='vs'>{DOC_TYPE_FR.get(d['doc_type'], d['doc_type'] or '')}"
                f"{' · remplacé par une nouvelle version du client' if d['replaced_by'] else ''}</div></div>"
                f"{badge(d['status'])}</div>", unsafe_allow_html=True)
    if d["replaced_by"] and docs:
        new = next((x for x in docs if x["id"] == d["replaced_by"]), None)
        if new:
            alert_line("ok", f"Problème réglé : le client a envoyé « {new['filename']} », vérifiée OK. Cette version n'est plus utilisée.")
            if st.button(f"Ouvrir la nouvelle version : {new['filename']}", key=f"open_new_{d['id']}"):
                st.session_state[key] = new["id"]
                st.rerun()
    if d["reasons"]:
        for r in d["reasons"]:
            alert_line("ok" if d["status"] == "OK" else "high" if d["status"] in ("INCOHERENT", "ILLISIBLE") else "medium",
                       masker.unmask(r))
    else:
        alert_line("ok", "Aucun problème détecté : document exploitable.")
    if item and fid is not None:
        decision_box(fid, item)
    f = d["fields"]
    read = [{"Champ": lbl, "Valeur lue": masker.unmask(str(f.get(k)))} for k, lbl in DOC_FIELDS if f.get(k) not in (None, "")]
    sel_chk = st.session_state.get(f"selchk_{d['id']}")
    green, green_label = [], ""
    if sel_chk:
        green, green_label = check_terms(d, sel_chk), CHECK_FR.get(sel_chk, sel_chk)
    fsel = st.session_state.get(f"rd_{d['id']}")
    rows_sel = list(getattr(getattr(fsel, "selection", None), "rows", []) or (fsel or {}).get("selection", {}).get("rows", [])
                    if fsel else [])
    if rows_sel and rows_sel[0] < len(read):
        green, green_label = _vals(read[rows_sel[0]]["Valeur lue"]), read[rows_sel[0]]["Champ"]
    pic, info = st.columns([1.45, 1], gap="medium")
    with pic:
        p = Path(d["path"])
        if p.exists() and p.suffix.lower() == ".pdf":
            png, n_pages, hits = render_page(str(p), p.stat().st_mtime, tuple(highlight_terms(d)), 0, tuple(green))
            st.image(png, width="stretch")
            st.caption((f"🟩 {green_label} : valeurs utilisées par l'agent, encadrées en vert. " if green else
                        "Cliquez sur un contrôle ou sur une ligne de « Ce que l'agent a lu » pour la voir sur le document. ")
                       + (f"🟥 {hits} zone(s) en rouge : le problème. " if hits else "")
                       + (f"Page 1 / {n_pages}." if n_pages > 1 else ""))
            st.download_button("⬇️ Télécharger l'original", p.read_bytes(), file_name=p.name, key=f"dl_{d['id']}",
                               width="stretch")
        elif p.exists():
            mail_box(p.read_text(encoding="utf-8", errors="replace")[:3000])
        else:
            st.warning("Fichier introuvable sur le disque.")
    with info:
        st.markdown("**Contrôles effectués** <small>· cliquez pour voir sur le document</small>", unsafe_allow_html=True)
        for c in d["checks"]:
            on = sel_chk == c["check"]
            detail = masker.unmask(c["detail"] or "")
            if st.button(f"{'✅' if c['passed'] else '❌'} **{CHECK_FR.get(c['check'], c['check'])}**  \n{detail}",
                         key=f"chk_{d['id']}_{c['check']}", width="stretch", type="primary" if on else "secondary"):
                st.session_state[f"selchk_{d['id']}"] = None if on else c["check"]
                st.session_state.pop(f"rd_{d['id']}", None)
                st.rerun()
        editing = bool(item and fid is not None and
                       st.session_state.get(f"choices_{fid}", {}).get(item["id"], item["suggested"]) == "fix")
        if editing:
            edit_fields(d)
        else:
            shown = read + ([{"Champ": lbl, "Valeur lue": "❌ absent du document"} for k, lbl in DOC_FIELDS[:4] if not f.get(k)]
                            if d["doc_type"] in ("devis", "facture", "proforma") else [])
            if shown:
                st.markdown("**Ce que l'agent a lu** <small>· cliquez une ligne pour la voir sur le document</small>",
                            unsafe_allow_html=True)
                st.dataframe(shown, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                             key=f"rd_{d['id']}")
        if f.get("bank"):
            b = f["bank"]
            st.markdown("**Relevé lu**")
            st.dataframe([{"Champ": "Période", "Valeur lue": b.get("period")},
                          {"Champ": "Solde initial", "Valeur lue": b.get("opening_balance")},
                          {"Champ": "Solde final", "Valeur lue": b.get("closing_balance")},
                          {"Champ": "Opérations", "Valeur lue": str(len(b.get("ops") or []))}],
                         hide_index=True, width="stretch")
    rows = line_rows(d)
    if rows and not (item and fid is not None and
                     st.session_state.get(f"choices_{fid}", {}).get(item["id"], item["suggested"]) == "fix"):
        st.markdown("**Lignes du document, recalculées par l'agent**")
        st.dataframe(rows, hide_index=True, width="stretch")


def sec_head(n, title: str, small: str = ""):
    st.markdown(f"<div class='vsec'><span>{n}</span> {title} <small>{small}</small></div>", unsafe_allow_html=True)


def inbound_emails(file: dict) -> list[dict]:
    return db.q("SELECT * FROM messages WHERE file_id = ? AND direction = 'in' ORDER BY id", (file["id"],))


def show_inbound(inbound: list[dict], expanded: bool = False):
    for m in inbound:
        m_meta = loads(m["meta_json"], {})
        when = (m_meta.get("received_at") or m["created_at"] or "").replace("T", " à ")[:19]
        with st.expander(f"✉️ E-mail reçu : {masker.unmask(m['subject']) or '(sans objet)'} · {when} · "
                         f"{len(loads(m['attachments_json'], []))} pièce(s)", expanded=expanded):
            mail_box(masker.unmask(m["masked_body"]), m["language"])


def docs_tiles(docs: list[dict], cl: dict, inbound: list[dict]):
    active = [d for d in docs if not d["replaced_by"]]
    t = st.columns(5)
    tile(t[0], "Pièces reçues", len(docs), "#334155", f"{len(inbound)} e-mail(s) du client")
    tile(t[1], "Conformes", sum(d["status"] == "OK" for d in active), "#16A34A", "utilisables telles quelles")
    tile(t[2], "Avec un problème", sum(d["status"] in ("INCOHERENT", "ANOMALIE", "EXPIRE", "ILLISIBLE") for d in active),
         "#EA580C", "à corriger ou à vérifier")
    tile(t[3], "Doublons écartés", sum(d["status"] == "DOUBLON" for d in active), "#7C3AED", "non comptés")
    tile(t[4], "Manquantes", len(cl.get("missing", [])), "#DC2626", ", ".join(cl.get("missing_labels", [])) or "aucune")


def forecast_result(msg: dict, file: dict, show_edit: bool = True):
    fc = agent.latest_forecast(file["client_id"])
    if not fc:
        return
    r = fc["results"]
    k1, k2, k3, k4 = st.columns(4)
    tile(k1, "Besoin total de démarrage", tnd(r["total_need"]), "#334155", "investissements + BFR + frais")
    tile(k2, "Écart à financer", tnd(max(0, r["gap"])), "#DC2626" if r["gap"] > 0 else "#16A34A",
         "le budget ne couvre pas le besoin" if r["gap"] > 0 else "le budget couvre le besoin")
    tile(k3, "Trésorerie", f"mois {r['first_negative_month']}" if r["first_negative_month"] else "positive",
         "#EA580C" if r["first_negative_month"] else "#16A34A",
         "premier mois négatif" if r["first_negative_month"] else "sur tout l'horizon")
    tile(k4, "Points d'attention", len(r["flags"]), "#B45309", "à discuter avec le client")
    fl, pdf = st.columns([1, 1.5], gap="medium")
    with fl:
        st.markdown("**Points d'attention relevés par l'agent**")
        for f in r["flags"]:
            alert_line(f["level"], f["text"])
        if show_edit and st.button("✏️ Modifier les hypothèses", width="stretch", key=f"edit_{msg['id']}"):
            go_to("📈 Prévisionnel", client_id=file["client_id"])
    with pdf:
        pdfs = [Path(a) for a in loads(msg["attachments_json"], []) if str(a).lower().endswith(".pdf") and Path(a).exists()]
        if pdfs:
            fp = pdfs[0]
            _, n_pages, _ = render_page(str(fp), fp.stat().st_mtime, ())
            tabs = st.tabs([f"Page {i + 1}" for i in range(n_pages)])
            for i, tab in enumerate(tabs):
                with tab:
                    st.image(render_page(str(fp), fp.stat().st_mtime, (), i)[0], width="stretch")
            st.download_button(f"⬇️ Télécharger {fp.name}", fp.read_bytes(), file_name=fp.name, width="stretch",
                               key=f"fcdl_{msg['id']}")


def docs_review(file: dict, docs: list[dict], decide: bool = False) -> str:
    from pipeline import review
    fid = file["id"]
    items = review.proposals(file) if decide else []
    by_doc = {it["doc_id"]: it for it in items if it["doc_id"]}
    store = st.session_state.setdefault(f"choices_{fid}", {})
    ordered = sorted(docs, key=lambda d: (bool(d["replaced_by"]), STATUS_ORDER.get(d["status"], 9), d["id"]))
    key = f"vdoc_{fid}"
    if st.session_state.get(key) not in [d["id"] for d in ordered]:
        st.session_state[key] = ordered[0]["id"]
    for it in [i for i in items if not i["doc_id"]]:          # missing documents: no file to open
        with st.container(border=True):
            l, r = st.columns([2, 2.4], vertical_alignment="center")
            l.markdown(f"<span class='chip' style='background:#DC2626;color:#fff'>Pièce manquante</span> "
                       f"<b>{html.escape(it['title'])}</b>", unsafe_allow_html=True)
            with r:
                decision_box(fid, it)
    lcol, vcol = st.columns([1, 3.1], gap="medium")
    with lcol:
        shown_sep = False
        for d in ordered:
            if d["replaced_by"] and not shown_sep:
                st.caption("Anciennes versions, remplacées par le client :")
                shown_sep = True
            sub = STATUS_FR.get(d["status"], d["status"]) + (" · remplacé" if d["replaced_by"] else "")
            it = by_doc.get(d["id"])
            if it:
                sub += "  \n→ " + review.LABELS[store.get(it["id"], it["suggested"])]
            if st.button(f"{STATUS_DOT.get(d['status'], '⚪')} {d['filename']}  \n{sub}", key=f"pick_{d['id']}",
                         width="stretch", type="primary" if st.session_state[key] == d["id"] else "secondary"):
                st.session_state[key] = d["id"]
                st.rerun()
    with vcol:
        doc_viewer(next(d for d in docs if d["id"] == st.session_state[key]), docs, key,
                   item=by_doc.get(st.session_state[key]), fid=fid)
    if items:
        apply_bar(file, items)
    return key


def apply_bar(file: dict, items: list[dict]):
    from pipeline import review
    fid = file["id"]
    store = st.session_state.setdefault(f"choices_{fid}", {})
    choices = {it["id"]: store.get(it["id"], it["suggested"]) for it in items}
    p = review.plan(file, items, choices)
    changed = (p["requests"] != p["old_requests"]) or p["doc_changes"] or p["waived"]
    n_diff = sum(choices[i["id"]] != i["suggested"] for i in items)
    with st.container(border=True):
        st.markdown(f"<div class='sgt'>📋 Résumé de vos décisions</div><div class='sgw'>{len(items)} point(s) · "
                    f"{n_diff} différent(s) de la suggestion de l'agent · {len(p['requests'])} élément(s) à demander au "
                    "client</div>", unsafe_allow_html=True)
        c1, c2 = st.columns(2, gap="medium")
        with c1:
            show_email_diff(p["old_requests"], p["requests"], "L'e-mail au client")
        with c2:
            st.markdown("**Le dossier**")
            for _, name, status, note in p["doc_changes"]:
                io_item(f"<b>{html.escape(name)}</b> → {badge(status)}")
            for w in p["waived_labels"]:
                io_item(f"<b>{html.escape(w)}</b> : ne sera pas demandé")
            io_item(f"📨 Nouveau brouillon de demande ({len(p['requests'])} élément(s)) à valider" if p["next"] == "request"
                    else "▶️ Rien à demander : l'agent reprend le dossier"
                    + (" et calcule le prévisionnel" if file["request_type"] == "creation_file" else ""))
        if st.button("✅ Appliquer mes décisions", type="primary", key=f"apply_{fid}", disabled=not changed,
                     help=None if changed else "Vos décisions = suggestions de l'agent : le brouillon actuel est déjà bon."):
            with st.spinner("Mise à jour du dossier…"):
                res = review.apply(fid, items, choices, st.session_state["approver"])
            st.session_state.pop(f"choices_{fid}", None)
            st.session_state[f"applied_{fid}"] = res
            st.session_state["flash"] = res["outcome"]
            st.rerun()
        if not changed:
            st.caption("Vos décisions sont identiques aux suggestions de l'agent : le brouillon actuel est déjà bon, "
                       "passez à l'étape suivante.")


def applied_recap(file: dict):
    res = st.session_state.get(f"applied_{file['id']}")
    if not res:
        return
    with st.container(border=True):
        st.markdown("<div class='sgt'>✅ Décisions appliquées</div>", unsafe_allow_html=True)
        alert_line("ok", res["outcome"])
        c1, c2 = st.columns(2)
        with c1:
            show_email_diff(res["plan"]["old_requests"], res["plan"]["requests"], "E-mail avant → après")
        with c2:
            st.markdown("**Vos décisions**")
            for line in res["log"]:
                io_item(html.escape(line))
        if st.button("OK, masquer", key=f"hide_applied_{file['id']}"):
            st.session_state.pop(f"applied_{file['id']}")
            st.rerun()


def proposals(file: dict, cl: dict, msg: dict | None = None):
    from checks import checklist as clm
    ask = clm.request_items(cl) if cl and (cl.get("missing") or cl.get("to_replace")) else []
    p1, p2, p3 = st.columns(3, gap="medium")
    with p1:
        st.markdown("<div class='vcard' style='border-top-color:#0F766E'>📨 Demander au client</div>", unsafe_allow_html=True)
        for a in ask or ["Rien à demander"]:
            io_item(html.escape(a))
    with p2:
        st.markdown("<div class='vcard' style='border-top-color:#EA580C'>⚠️ À vérifier par vous</div>", unsafe_allow_html=True)
        for f in cl.get("flagged", []) or [{"filename": "Aucune anomalie", "reasons": []}]:
            io_item(f"<b>{html.escape(f['filename'])}</b>" + (f" : {html.escape('; '.join(f['reasons']))}" if f["reasons"] else ""))
    with p3:
        st.markdown("<div class='vcard' style='border-top-color:#7C3AED'>⏭️ Écarté automatiquement</div>", unsafe_allow_html=True)
        for n in cl.get("ignored_duplicates", []) or ["Rien"]:
            io_item(html.escape(n) + (" (doublon, non compté)" if cl.get("ignored_duplicates") else ""))
    if msg and msg["kind"] == "monthly_request":
        snap = db.q1("SELECT * FROM snapshots WHERE file_id = ? ORDER BY id DESC LIMIT 1", (file["id"],))
        if snap:
            an = loads(snap["actuals_json"], {})
            st.markdown(f"**Suivi mensuel · confiance {an['confidence']}** · {an['confidence_reason']}")
            for a in an["alerts"]:
                alert_line(a["level"], a["text"])
    intake = loads(file["intake_json"], {})
    rows = [{"Information": INTAKE_FR.get(k, k), "Valeur": masker.unmask(str(v))} for k, v in intake.items() if v not in (None, "")]
    if rows:
        with st.expander(f"🧭 Ce que l'agent a compris de la demande : {agent.REQUEST_LABELS.get(file['request_type'], '—')}"):
            st.dataframe(rows, hide_index=True, width="stretch")


def stale_forecast_draft(msg: dict, file: dict) -> bool:
    """True when the pending e-mail carries an older forecast than the latest version: it must be regenerated."""
    if msg["kind"] != "forecast_cover":
        return False
    fc = agent.latest_forecast(file["client_id"])
    return bool(fc) and loads(msg["meta_json"], {}).get("forecast_version") != fc["version"]


def refresh_forecast_draft(msg: dict, file: dict):
    db.ex("UPDATE messages SET status = 'superseded' WHERE id = ?", (msg["id"],))
    audit.log("4_preparation", "brouillon_remplace", f"Brouillon #{msg['id']} remplacé : le prévisionnel a changé",
              file_id=file["id"], actor=st.session_state["approver"])
    agent.generate_forecast_draft(file)
    agent.set_file(file["id"], stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")


def goto_guide_step(file: dict, step_id: str, doc_id: int | None = None):
    steps = [sid for sid, _ in guide_steps(file)]
    if doc_id:
        st.session_state[f"vdoc_{file['id']}"] = doc_id
    st.session_state[f"gstep_{file['id']}"] = steps.index(step_id) if step_id in steps else 0
    go_to(GUIDE, file_id=file["id"])


def source_panel(d: dict, msg: dict, file: dict, header: list[str], rows: list[list[str]]):
    """« D'où vient ce chiffre ? » : explanation in plain words + the source (document framed in green, or assumption)."""
    from workflow import deliverables as dv
    if not rows:
        return
    with st.container(border=True):
        st.markdown("<div class='sgt'>🔎 D'où vient ce chiffre ?</div><div class='sgw'>Choisissez une ligne : l'agent explique "
                    "le calcul avec les vrais montants et vous montre la source.</div>", unsafe_allow_html=True)
        if d["key"] in ("journal", "ventes", "banque"):
            labels = [f"{r[2]} · {r[3]} · {r[4]} · " + (f"débit {r[5]}" if r[5] else f"crédit {r[6]}") for r in rows]
            i = st.selectbox("Écriture", range(len(rows)), format_func=lambda k: labels[k], key=f"src_{msg['id']}_journal")
            r = rows[i]
            fdocs = agent.get_docs(file["id"])
            doc = (next((x for x in fdocs if x["doc_type"] == "releve_bancaire"), None) if d["key"] == "banque"
                   else next((x for x in fdocs if x["fields"].get("doc_number") == r[2]), None))
            amount = r[5] or r[6]
            piece = [x for x in rows if x[2] == r[2]]
            deb, cre = sum(dv.num(x[5]) for x in piece), sum(dv.num(x[6]) for x in piece)
            f = doc["fields"] if doc else {}
            expl = {
                "607": "Achat HT lu sur la facture : " + (" + ".join(f"HT {k} % {v}" for k, v in (f.get("ht_by_rate") or {}).items())
                                                             or amount)
                       + (f" + FODEC {f.get('fodec')}" if f.get("fodec") else "") + f" = **{amount}** → débit du compte d'achats. "
                       "Si c'est un bien durable (mobilier, matériel), remplacez le compte par un compte d'immobilisation.",
                "4366": f"TVA lue sur la facture : {amount} → débit « TVA déductible » : elle sera récupérée sur la déclaration du mois.",
                "66": f"Droit de timbre lu sur la facture : {amount} → c'est une charge (impôts et taxes).",
                "401": f"Total TTC lu sur la facture : {amount} → crédit du fournisseur : c'est ce que l'entreprise lui doit.",
            }
            acc = db.get_settings()["journal_accounts"]
            expl.update({
                "707": f"Montant HT de la facture de vente : {amount} → crédit du compte de ventes (le chiffre d'affaires).",
                "4367": f"TVA facturée au client : {amount} → crédit « TVA collectée » : elle sera reversée à l'État.",
                "4368": f"Droit de timbre facturé au client : {amount} → à reverser sur la déclaration du mois.",
                "411": f"Total TTC facturé au client : {amount} → débit du client (ce qu'il doit). Il est soldé quand il paie.",
                "532": f"Mouvement lu sur l'extrait bancaire : {amount} → compte banque.",
                "471": f"Mouvement bancaire de {amount} sans facture correspondante → compte d'attente : remplacez 471 par le bon "
                       "compte (ex. salaires, frais bancaires) dans le tableau, puis enregistrez."})
            kind = next((k for k, v in {"607": acc["achats"], "4366": acc["tva"], "66": acc["timbre"], "401": acc["fournisseurs"],
                                        "707": acc.get("ventes", "707"), "4367": acc.get("tva_collectee", "4367"),
                                        "4368": acc.get("timbre_collecte", "4368"), "411": acc.get("clients", "411"),
                                        "532": acc.get("banque", "532"), "471": acc.get("attente", "471")}.items()
                         if r[3] == v), None)
            if d["key"] == "banque" and kind == "401":
                kind = None
                expl[None] = f"Paiement au fournisseur de {amount}, rapproché avec sa facture → débit du fournisseur (dette soldée)."
            if d["key"] == "banque" and kind == "411":
                expl["411"] = f"Encaissement de {amount}, rapproché avec la facture de vente → crédit du client (créance soldée)."
            c1, c2 = st.columns([1, 1.2], gap="medium")
            with c1:
                st.markdown(expl.get(kind) or f"Montant {amount} saisi sur le compte {r[3]}.")
                st.markdown(f"**Contrôle de l'écriture {r[2]}** : total débit {dv.fmt(deb, 3)} = total crédit {dv.fmt(cre, 3)} "
                            + ("✅" if abs(deb - cre) < 0.001 else "❌ déséquilibrée"))
                st.dataframe([{"Compte": x[3], "Libellé": x[4], "Débit": x[5], "Crédit": x[6]} for x in piece], hide_index=True,
                             width="stretch")
                if doc and st.button("↩️ Aller à la source : ouvrir la pièce dans « Vérifier les pièces »",
                                     key=f"back_{msg['id']}_{i}"):
                    goto_guide_step(file, "docs", doc["id"])
            with c2:
                if doc and Path(doc["path"]).exists():
                    p = Path(doc["path"])
                    terms = tuple(t for t in {amount, *(dv.fmt(dv.num(v), 3) for v in (f.get("ht_by_rate") or {}).values())}
                                  if t) if kind == "607" else (amount, f.get("total_ttc") or "") if kind == "401" else (amount,)
                    st.image(render_page(str(p), p.stat().st_mtime, (), 0, tuple(x for x in terms if x))[0], width="stretch")
                    st.caption(f"🟩 Le montant sur la facture d'origine : {doc['filename']}")
                else:
                    st.info("Pièce d'origine introuvable (ligne ajoutée à la main ?).")
        elif d["key"] == "bilan":
            from finance import statements
            fc = db.q1("SELECT * FROM forecasts WHERE client_id = ? AND version = ?",
                       (file["client_id"], loads(msg["meta_json"], {}).get("forecast_version")))
            if not fc:
                return
            a = loads(fc["assumptions_json"], {})
            dates = header[2:]
            c0, c1 = st.columns([2, 1])
            i = c0.selectbox("Ligne du bilan", [k for k, r in enumerate(rows) if not r[1].startswith("Total")],
                             format_func=lambda k: f"{rows[k][0]} · {rows[k][1]}", key=f"src_{msg['id']}_bilan")
            col = c1.radio("Date", range(len(dates)), format_func=lambda k: dates[k], horizontal=True, key=f"srcd_{msg['id']}")
            month = 12 * (col + 1)
            det = statements.bilan_detail(a, month).get(rows[i][1])
            computed = next((b for b in statements.bilan(a, (month,))), None)
            agent_val = dict(computed[rows[i][0].lower()]).get(rows[i][1]) if computed else None
            shown = rows[i][2 + col]
            st.markdown(f"**{rows[i][1]} · {dates[col]} : {shown} TND**")
            if agent_val is not None and abs(dv.num(shown) - agent_val) > 1:
                alert_line("medium", f"Vous avez modifié cette ligne : calcul de l'agent {dv.fmt(agent_val)} → votre valeur {shown}.")
            if det:
                st.markdown(f"💬 {det['text']}")
                st.markdown(f"🧮 **Calcul :** {det['calc']}")
                if det.get("table"):
                    st.dataframe(det["table"], hide_index=True, width="stretch")
                target = {"docs": "Vérifier les pièces", "quest": "Hypothèses", "analysis": "Vérifier les calculs"}[det["goto"]]
                if st.button(f"↩️ Aller à la source : « {target} »", key=f"backb_{msg['id']}_{i}_{col}"):
                    goto_guide_step(file, det["goto"])


def deliverables_block(msg: dict, file: dict) -> bool:
    """Every document of the file: open the table, correct it, save (PDF regenerated), tick what goes to the client.
    Returns False when there is nothing of this kind for this draft."""
    msg = db.q1("SELECT * FROM messages WHERE id = ?", (msg["id"],))      # always the stored version, never a widget copy
    meta = loads(msg["meta_json"], {})
    delivs = meta.get("deliverables")
    if not delivs:
        return False
    from workflow import deliverables as dv
    client = client_name(file["client_id"])
    firm = db.get_settings()["firm_name"]
    st.markdown("<div class='sgt'>📎 Documents du dossier</div><div class='sgw'>Ouvrez chaque document, corrigez si besoin, "
                "enregistrez : le PDF est refait à partir de votre version. Cochez ce qui part chez le client (en PDF). "
                "Les CSV restent au cabinet.</div>", unsafe_allow_html=True)

    def persist(new_delivs):
        meta["deliverables"] = new_delivs
        db.ex("UPDATE messages SET meta_json = ?, attachments_json = ? WHERE id = ?",
              (json.dumps(meta, ensure_ascii=False), json.dumps([d["pdf"] for d in new_delivs if d["send"]]), msg["id"]))

    tabs = st.tabs([("📧 " if d["send"] else "🗂️ ") + d["title"] + (" ✏️" if d.get("edited") else "") for d in delivs])
    for i, (tab, d) in enumerate(zip(tabs, delivs)):
        with tab:
            c1, c2, c3 = st.columns([1.6, 1, 1], vertical_alignment="center")
            send = c1.toggle("📧 Envoyer au client (PDF)", value=d["send"], key=f"send_{msg['id']}_{d['key']}")
            if send != d["send"]:
                delivs[i]["send"] = send
                persist(delivs)
                audit.log("5_validation", "document_envoi", f"{d['title']} : {'ajouté à' if send else 'retiré de'} l'envoi",
                          file_id=file["id"], actor=st.session_state["approver"])
                st.rerun()
            if Path(d["pdf"]).exists():
                c2.download_button("⬇️ PDF", Path(d["pdf"]).read_bytes(), file_name=Path(d["pdf"]).name, width="stretch",
                                   key=f"dpdf_{msg['id']}_{d['key']}")
            if d.get("csv") and Path(d["csv"]).exists():
                c3.download_button("⬇️ CSV", Path(d["csv"]).read_bytes(), file_name=Path(d["csv"]).name, width="stretch",
                                   key=f"dcsv_{msg['id']}_{d['key']}")
            if d.get("edited"):
                alert_line("ok", f"Modifié par {d.get('edited_by', 'vous')} : le PDF correspond à votre version.")
            if d.get("warning"):
                alert_line("high", d["warning"])
            if d["editable"]:
                header, rows = dv.read_table(d["csv"])
                df = pd.DataFrame(rows, columns=header)
                ed = st.data_editor(df, hide_index=True, width="stretch", num_rows="dynamic", key=f"ed_{msg['id']}_{d['key']}",
                                    height=min(38 * (len(df) + 2), 520))
                if st.button("💾 Enregistrer mes modifications (le PDF est refait)", key=f"savedv_{msg['id']}_{d['key']}",
                             type="primary"):
                    new_rows = ed.fillna("").astype(str).values.tolist()
                    changed = sum(1 for a_, b_ in zip(rows, new_rows) for x, y in zip(a_, b_) if x != y) + abs(len(rows) - len(new_rows))
                    warn = dv.save_edit(d, header, new_rows, client, firm)
                    delivs[i].update(edited=True, edited_by=st.session_state["approver"], warning=warn)
                    persist(delivs)
                    audit.log("5_validation", "document_modifie", f"{d['title']} modifié ({changed} cellule(s)) ; PDF régénéré"
                              + (f" ; ⚠ {warn}" if warn else ""), file_id=file["id"], actor=st.session_state["approver"])
                    st.session_state["flash"] = f"{d['title']} enregistré" + (" — attention : " + warn if warn else "")
                    st.rerun()
                if d["key"] in ("journal", "bilan"):
                    source_panel(d, msg, file, *dv.read_table(d["csv"]))
            else:
                st.caption(d.get("note", ""))
            if Path(d["pdf"]).exists():
                with st.expander("👁 Aperçu du PDF qui partira"):
                    pdfp = Path(d["pdf"])
                    _, n_pages, _ = render_page(str(pdfp), pdfp.stat().st_mtime, ())
                    for pg in range(min(n_pages, 3)):
                        st.image(render_page(str(pdfp), pdfp.stat().st_mtime, (), pg)[0], width="stretch")
    sent = [d for d in delivs if d["send"]]
    o1, o2 = st.columns(2, gap="medium")
    with o1:
        st.markdown("<div class='vcard' style='border-top-color:#0F766E'>📧 Part chez le client si vous approuvez</div>",
                    unsafe_allow_html=True)
        io_item("✉️ l'e-mail ci-dessous")
        for d in sent:
            io_item(f"📎 {html.escape(Path(d['pdf']).name)} — {html.escape(d['title'])}")
    with o2:
        st.markdown("<div class='vcard' style='border-top-color:#334155'>🗂️ Reste au cabinet</div>", unsafe_allow_html=True)
        for d in delivs:
            if d.get("csv"):
                io_item(f"📊 {html.escape(Path(d['csv']).name)}")
    return True


def decision(msg: dict, file: dict, cl: dict):
    from checks import checklist as clm
    msg = db.q1("SELECT * FROM messages WHERE id = ?", (msg["id"],)) or msg
    meta = loads(msg["meta_json"], {})
    if stale_forecast_draft(msg, file):
        latest = agent.latest_forecast(file["client_id"])["version"]
        st.warning(f"Ce brouillon contient le prévisionnel v{meta.get('forecast_version')}, mais vous avez créé la "
                   f"v{latest} depuis. Mettez-le à jour avant de l'envoyer.")
        if st.button(f"🔄 Mettre à jour le brouillon avec la v{latest}", type="primary", key=f"refresh_{msg['id']}"):
            refresh_forecast_draft(msg, file)
            st.session_state["flash"] = f"Brouillon mis à jour avec le prévisionnel v{latest}."
            st.rerun()
        return
    atts = [Path(a) for a in loads(msg["attachments_json"], []) if Path(a).exists()]
    csvp = Path(meta["csv"]) if meta.get("csv") and Path(meta["csv"]).exists() else None
    if deliverables_block(msg, file):
        pass
    elif atts or csvp:
        o1, o2 = st.columns(2, gap="medium")
        with o1:
            st.markdown("<div class='vcard' style='border-top-color:#0F766E'>📧 Part chez le client si vous approuvez</div>",
                        unsafe_allow_html=True)
            io_item("✉️ l'e-mail ci-dessous")
            for p_ in atts:
                io_item(f"📎 {html.escape(p_.name)}")
        with o2:
            st.markdown("<div class='vcard' style='border-top-color:#334155'>🗂️ Reste au cabinet, pour vous</div>",
                        unsafe_allow_html=True)
            if csvp:
                io_item(f"📊 {html.escape(csvp.name)} : tous les chiffres, à ouvrir dans Excel ou à importer")
                st.download_button("📥 Télécharger le CSV", csvp.read_bytes(), file_name=csvp.name, width="stretch",
                                   key=f"csvtop_{msg['id']}")
            else:
                io_item("Rien")
    with st.expander(f"✉️ E-mail préparé pour le client : {KIND_FR.get(msg['kind'], msg['kind'])} (cliquez pour lire ou modifier)"):
        subject = st.text_input("Objet", masker.unmask(msg["subject"]), key=f"subj_{msg['id']}")
        body = st.text_area("Texte (l'IA n'a vu que des jetons ; les vrais noms sont remis ici)",
                            masker.unmask(msg["masked_body"]), height=240, key=f"body_{msg['id']}")
        if msg["language"] == "ar":
            mail_box(body, "ar")
        for a in loads(msg["attachments_json"], []):
            p = Path(a)
            if p.exists():
                st.download_button(f"📎 Pièce jointe : {p.name}", p.read_bytes(), file_name=p.name, key=f"att_{msg['id']}_{p.name}")
        if meta.get("csv"):
            p = Path(meta["csv"])
            if p.exists():
                st.download_button("📥 CSV pour le cabinet", p.read_bytes(), file_name=p.name, key=f"csv_{msg['id']}")
    note = st.text_input("Note interne (facultatif)", key=f"note_{msg['id']}")
    b1, b2, b3 = st.columns(3)
    if b1.button("✅ Approuver et envoyer", type="primary", width="stretch", key=f"ok_{msg['id']}"):
        res = approval.approve(msg["id"], st.session_state["approver"], edited_subject=subject, edited_body=body, note=note)
        st.session_state["flash"] = f"Envoyé (message #{res['message_id']}). Copie dans data/outbox."
        st.rerun()
    with b2.popover("❓ Demander autre chose au client", width="stretch"):
        options = (clm.request_items(cl) if cl else []) + [
            "le contrat de bail signé", "les factures d'achat du mois", "le relevé bancaire du mois",
            "une confirmation du prix de vente", "une confirmation du budget marketing"]
        chosen = st.multiselect("Éléments à demander", sorted(set(options)), key=f"askm_{msg['id']}")
        extra = st.text_input("Précision (facultatif)", key=f"aske_{msg['id']}")
        if st.button("Préparer la demande", key=f"askb_{msg['id']}"):
            approval.ask_client(file["id"], st.session_state["approver"], chosen, extra)
            st.rerun()
    with b3.popover("❌ Rejeter", width="stretch"):
        reason = st.selectbox("Motif", ["Document non fiable", "Dossier incomplet", "Hypothèses à revoir", "Autre"],
                              key=f"rejm_{msg['id']}")
        rnote = st.text_input("Précision", key=f"reje_{msg['id']}")
        if st.button("Confirmer le rejet", key=f"rejb_{msg['id']}"):
            approval.reject(msg["id"], st.session_state["approver"], reason, rnote)
            st.rerun()
    with st.expander("🔒 Voir ce qui est parti vers l'IA pour ce dossier"):
        for c in approval.outgoing_payloads(file["id"])[:6]:
            st.caption(f"{c['task']} · {c['provider']}")
            st.json(c["payload"], expanded=False)


def show_email_diff(old: list[str], new: list[str], title: str):
    st.markdown(f"**{title}**")
    rows = []
    for x in new:
        rows.append(("=" if x in old else "+", x))
    for x in old:
        if x not in new:
            rows.append(("-", x))
    if not rows:
        io_item("Aucune demande")
    for kind, x in rows:
        if kind == "+":
            io_item(f"<span class='dadd'>＋ {html.escape(x)}</span>")
        elif kind == "-":
            io_item(f"<span class='ddel'>－ {html.escape(x)}</span>")
        else:
            io_item(f"<span class='dsame'>{html.escape(x)}</span>")


def page_validation():
    page_header("Règle 02 · Validation humaine", "Validation du comptable",
                "Vérifiez les pièces, voyez ce que l'agent propose, puis décidez. Rien ne part sans vous.")
    pend = approval.pending()
    if not pend:
        st.success("Aucun brouillon en attente.")
        return
    cur = st.session_state.get("file_id")
    idx = next((i for i, m in enumerate(pend) if m["file_id"] == cur), 0)
    msg = st.selectbox("Dossier à valider", pend, index=idx,
                       format_func=lambda m: f"#{m['id']} · dossier #{m['file_id']} · {client_name(agent.get_file(m['file_id'])['client_id'])}"
                                             f" · {KIND_FR.get(m['kind'], m['kind'])}")
    file = agent.get_file(msg["file_id"])
    if st.button("🧭 Suivre ce dossier pas à pas", key="to_guide_val"):
        go_to(GUIDE, file_id=file["id"])
    docs = agent.get_docs(file["id"])
    cl = loads(file["checklist_json"], {})
    inbound = inbound_emails(file)
    docs_tiles(docs, cl, inbound)
    show_inbound(inbound)
    sec = 1
    if msg["kind"] == "forecast_cover":
        sec_head(sec, "Résultat : le prévisionnel", "document qui partira au client si vous approuvez")
        sec += 1
        forecast_result(msg, file)
    applied_recap(file)
    if docs:
        sec_head(sec, "Vérifier les pièces et décider", "ouvrez chaque document : sa proposition est à côté")
        sec += 1
        docs_review(file, docs, decide=msg["kind"] == "missing_doc_request")
    if msg["kind"] != "missing_doc_request":
        sec_head(sec, "Ce que l'agent propose")
        sec += 1
        proposals(file, cl, msg)
    sec_head(sec, "Votre décision")
    decision(msg, file, cl)


# =============================================================================================
# 5. FORECAST
# =============================================================================================
def pick_startup() -> dict | None:
    clients = db.q("SELECT c.* FROM clients c WHERE EXISTS (SELECT 1 FROM forecasts f WHERE f.client_id = c.id)")
    if not clients:
        st.info("Aucun prévisionnel : traitez d'abord le dossier de création (e-mails E1 puis E2).")
        return None
    ids = [c["id"] for c in clients]
    cur = st.session_state.get("client_id", ids[0])
    c = st.selectbox("Client startup", clients, index=ids.index(cur) if cur in ids else 0,
                     format_func=lambda c: c["display_name"])
    st.session_state["client_id"] = c["id"]
    return c


def cash_chart(plan, horizon, actual: dict | None = None):
    p = plan[:horizon]
    fig = go.Figure()
    fig.add_bar(x=[x["label"] for x in p], y=[x["closing"] for x in p], name="Trésorerie fin de mois",
                marker_color=["#DC2626" if x["closing"] < 0 else "#0F4C5C" for x in p])
    fig.add_scatter(x=[x["label"] for x in p], y=[x["collections"] for x in p], name="Encaissements", mode="lines+markers",
                    line=dict(color="#14B8A6", width=3))
    fig.add_scatter(x=[x["label"] for x in p], y=[x["outflow"] for x in p], name="Décaissements", mode="lines",
                    line=dict(color="#F59E0B", dash="dot", width=2))
    if actual:
        fig.add_scatter(x=[actual["label"]], y=[actual["closing"]], name="Réel", mode="markers",
                        marker=dict(size=16, color="#000", symbol="diamond"))
    fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=10), legend=dict(orientation="h"),
                      yaxis_title="TND", plot_bgcolor="#fff", paper_bgcolor="#fff", font=dict(family="Inter, Segoe UI"),
                      yaxis=dict(gridcolor="#EEF2F7"))
    st.plotly_chart(fig, width="stretch")


CHIP = {"client": ("✉️", "#DCFCE7", "#166534"), "document": ("📄", "#DBEAFE", "#1E40AF"),
        "accountant": ("👤", "#CCFBF1", "#115E59"), "default": ("⚙️", "#FEF3C7", "#92400E"),
        "missing": ("❓", "#FEE2E2", "#991B1B")}
DAY_CHOICES = [0, 15, 30, 45, 60, 90]


def chip(kind: str, text: str) -> str:
    icon, bg, fg = CHIP[kind]
    return f"<span class='chip' style='background:{bg};color:{fg}'>{icon} {html.escape(text)}</span>"


def _q_input(q, value, key):
    k, label, typ = q[0], q[1], q[2]
    kw = {"label_visibility": "collapsed", "key": key}
    if typ == "text":
        return st.text_input(label, str(value or ""), **kw)
    if typ == "legal":
        return st.selectbox(label, advisor.LEGAL_FORMS, index=advisor.LEGAL_FORMS.index(value) if value in advisor.LEGAL_FORMS else 0, **kw)
    if typ == "date":
        from datetime import date as _d
        return st.date_input(label, _d.fromisoformat(value), format="DD/MM/YYYY", **kw).isoformat()
    if typ == "percent":
        return st.number_input(label, 0.0, 100.0, float(value or 0) * 100, 5.0, format="%.0f", **kw) / 100
    if typ == "days":
        v = int(value or 0)
        return float(st.selectbox(label, DAY_CHOICES, index=DAY_CHOICES.index(v) if v in DAY_CHOICES else 2,
                                  format_func=lambda d: "comptant" if d == 0 else f"{d} jours", **kw))
    if typ == "int":
        return int(st.number_input(label, 0, 500, int(value or 0), 1, **kw))
    return float(st.number_input(label, 0.0, None, float(value or 0), 50.0 if typ == "money" else 10.0, format="%.3f"
                                 if k == "unit_price_ht" else "%.0f", **kw))


def _effect_line(label: str, new, old, money=True, good_if_lower=True) -> str:
    if money:
        txt = tnd(new)
        d = (new or 0) - (old or 0)
        if abs(d) >= 1:
            better = (d < 0) == good_if_lower
            txt += f" <span style='color:{'#16A34A' if better else '#DC2626'}'>({'+' if d > 0 else '−'}{tnd(abs(d))})</span>"
    else:
        txt = new
    return f"<div class='eff'><span>{label}</span><b>{txt}</b></div>"


STEP_USES = {
    "Les investissements": [], "Les frais de démarrage": ["legal_form"],
    "Le besoin en fonds de roulement (BFR)": ["client_payment_days", "target_monthly_volume", "unit_price_ht", "variable_cost_rate"],
    "Le plan de financement": ["budget", "loan_amount", "grants"],
    "L'activité": ["unit_price_ht", "target_monthly_volume", "ramp_start", "variable_cost_rate"],
    "Les charges fixes du mois": ["staff_count", "staff_gross", "manager_salary", "monthly_rent_ht", "marketing_monthly",
                                  "other_fixed_monthly"],
    "Le seuil de rentabilité": ["variable_cost_rate"], "La trésorerie mois par mois": ["start_date", "client_payment_days"],
    "Le résultat": [],
}
SHORT = {"activity": "Activité", "city": "Ville", "legal_form": "Forme", "start_date": "Démarrage", "budget": "Apport",
         "loan_amount": "Prêt", "grants": "Subventions", "unit_price_ht": "Prix HT", "target_monthly_volume": "Ventes/mois",
         "ramp_start": "Mois 1", "client_payment_days": "Délai clients", "variable_cost_rate": "Matières",
         "supplier_payment_days": "Délai fournisseurs", "monthly_rent_ht": "Loyer", "staff_count": "Employés",
         "staff_gross": "Salaire brut", "manager_salary": "Gérant", "marketing_monthly": "Marketing",
         "other_fixed_monthly": "Autres charges"}


def fmt_answer(key: str, v) -> str:
    q = next((q for q in advisor.QUESTIONS if q[0] == key), None)
    typ = q[2] if q else ""
    if typ == "percent":
        return f"{float(v or 0):.0%}"
    if typ == "days":
        return "comptant" if not v else f"{int(v)} j"
    if typ == "money":
        return f"{float(v or 0):,.3f}".rstrip("0").rstrip(".").replace(",", " ") + " TND" if key == "unit_price_ht" else tnd(v)
    if typ == "int":
        return str(int(v or 0))
    if typ == "number":
        return f"{float(v or 0):,.0f}".replace(",", " ")
    return str(v)


def fc_tiles(a: dict, r: dict):
    t = st.columns(5)
    tile(t[0], "Apport du client", tnd(r["budget"]), "#334155", "ressource de départ")
    tile(t[1], "Besoin total", tnd(r["total_need"]), "#334155", "investissements + BFR + frais")
    tile(t[2], "Écart à financer", tnd(max(0, r["gap"])), "#DC2626" if r["gap"] > 0 else "#16A34A",
         "le budget ne suffit pas" if r["gap"] > 0 else "besoin couvert")
    tile(t[3], "Trésorerie", f"mois {r['first_negative_month']}" if r["first_negative_month"] else "positive",
         "#EA580C" if r["first_negative_month"] else "#16A34A",
         "premier mois négatif" if r["first_negative_month"] else f"sur {r['horizon']} mois")
    tile(t[4], "Résultat net an 1", tnd(r["pnl"][0]["net"]), "#16A34A" if r["pnl"][0]["net"] >= 0 else "#DC2626",
         f"seuil atteint au mois {r['breakeven_month']}" if r["breakeven_month"] else "seuil non atteint")


def questionnaire_block(fc: dict, a: dict, file: dict, is_last: bool):
    missing = advisor.missing_questions(a)
    st.caption("L'agent a pré-rempli chaque réponse depuis l'e-mail et les pièces. La pastille dit d'où vient la réponse : "
               "✉️ écrit par le client · 📄 lu dans une pièce · 👤 votre réponse · ⚙️ valeur par défaut · ❓ non communiqué.")
    with st.form(f"quest_{fc['id']}"):
        new_vals = {}
        for sec in advisor.SECTIONS:
            st.markdown(f"<div class='qsec'>{sec}</div>", unsafe_allow_html=True)
            for q in [q for q in advisor.QUESTIONS if q[3] == sec]:
                c1, c2, c3 = st.columns([2.3, 1.5, 1.4], vertical_alignment="center")
                c1.markdown(f"<div class='qq'>{q[1]}</div><div class='qw'>{q[4]}</div>", unsafe_allow_html=True)
                with c2:
                    new_vals[q[0]] = _q_input(q, advisor.get_answer(a, q[0]), f"q_{fc['id']}_{q[0]}")
                kind, txt = advisor.source_of(a, q[0], q[5])
                c3.markdown(chip(kind, txt), unsafe_allow_html=True)
        with st.expander("Paramètres du prêt et options"):
            o1, o2, o3 = st.columns(3)
            new_vals["loan_rate"] = o1.number_input("Taux du prêt", value=float(a["loan_rate"]), step=0.005, format="%.3f")
            new_vals["loan_years"] = o1.number_input("Durée (ans)", value=int(a["loan_years"]), step=1)
            new_vals["loan_deferral_months"] = o2.number_input("Différé (mois)", value=int(a["loan_deferral_months"]), step=1)
            new_vals["annual_growth"] = o2.number_input("Croissance annuelle", value=float(a["annual_growth"]), step=0.05,
                                                        format="%.2f")
            new_vals["label_startup"] = o3.toggle("Label Startup Act", value=bool(a["label_startup"]))
            new_vals["bank_file"] = o3.toggle("Dossier banque (VAN, TRI)", value=bool(a.get("bank_file")))
        if st.form_submit_button("💾 Enregistrer mes réponses et recalculer", type="primary", disabled=not is_last):
            na = deepcopy(a)
            changed = []
            for k, v in new_vals.items():
                if v != advisor.get_answer(a, k):
                    advisor.set_answer(na, k, v)
                    na.setdefault("sources", {})[k] = "comptable"
                    changed.append(k)
            if changed:
                out = agent.save_forecast(file, na, actor=st.session_state["approver"])
                st.session_state["flash"] = f"Version {out['version']} créée : " + " ; ".join(out["diff"][:6])
            else:
                st.session_state["flash"] = "Aucune réponse modifiée."
            st.rerun()
    if missing and is_last:
        st.markdown(f"**{len(missing)} réponse(s) non confirmée(s)** : " + ", ".join(q[1].rstrip(" ?") for q in missing))
        if st.button("📨 Demander ces réponses au client (passe par votre validation)", key=f"askq_{fc['id']}"):
            approval.ask_client(file["id"], st.session_state["approver"],
                                [q[1].rstrip(" ?").lower() for q in missing], "Questions pour finaliser votre prévisionnel")
            go_to("✅ Validation", file_id=file["id"])


def _mark_verified(fc_id: int, i: int, title: str, file_id: int):
    store = st.session_state.setdefault(f"verified_{fc_id}", set())
    if st.session_state.get(f"cb_{fc_id}_{i}"):
        store.add(i)
        audit.log("4_preparation", "calcul_verifie", f"Étape « {title} » vérifiée", file_id=file_id,
                  actor=st.session_state["approver"])
    else:
        store.discard(i)


def analysis_block(fc: dict, a: dict, r: dict, file: dict, on_fix=None):
    steps = advisor.explain(a, r)
    store = st.session_state.setdefault(f"verified_{fc['id']}", set())
    st.progress(len(store) / len(steps), text=f"{len(store)} / {len(steps)} calculs vérifiés par vous")
    st.caption("Chaque chiffre est calculé par le moteur Python à partir des hypothèses et des pièces ; l'agent explique "
               "le raisonnement et cite les hypothèses utilisées. Aucun chiffre n'est inventé par l'IA.")
    for i, s in enumerate(steps, 1):
        color = {"high": "#DC2626", "ok": "#16A34A"}.get(s.get("level"), "#0F766E")
        if i in store:
            color = "#16A34A"
        with st.container(border=True):
            h, c = st.columns([4, 1.3], vertical_alignment="center")
            h.markdown(f"<div class='stp'><span style='background:{color}'>{'✓' if i in store else i}</span>{s['title']}</div>",
                       unsafe_allow_html=True)
            c.checkbox("J'ai vérifié ce calcul", value=i in store, key=f"cb_{fc['id']}_{i}",
                       on_change=_mark_verified, args=(fc["id"], i, s["title"], file["id"]))
            st.markdown(s["text"])
            uses = STEP_USES.get(s["title"], [])
            if uses:
                chips = []
                for k in uses:
                    q = next(q for q in advisor.QUESTIONS if q[0] == k)
                    kind, txt = advisor.source_of(a, k, q[5])
                    chips.append(chip(kind, f"{SHORT.get(k, k)} : {fmt_answer(k, advisor.get_answer(a, k))}"))
                st.markdown("<div class='uses'>Hypothèses utilisées : " + " ".join(chips) + "</div>", unsafe_allow_html=True)
            if s.get("table"):
                st.dataframe(s["table"], hide_index=True)
            if on_fix and uses and st.button("✏️ Corriger une hypothèse de ce calcul", key=f"fix_{fc['id']}_{i}"):
                on_fix()
    cash_chart(r["plan"], r["horizon"])


def suggestions_block(fc: dict, a: dict, r: dict, file: dict, is_last: bool):
    sugg = advisor.suggestions(a, r) if is_last else []
    if not is_last:
        st.info("Les suggestions portent sur la dernière version.")
    elif not sugg:
        st.success("Aucun point en suspens : toutes les suggestions ont été tranchées.")
    else:
        st.caption("Pour chaque problème, l'agent propose des options et calcule leur effet (si vous ne changez que cela). "
                   "⭐ = option conseillée. Votre choix crée une nouvelle version et reste tracé dans le journal.")
    base = {"gap": r["gap"], "net": r["pnl"][0]["net"]}
    if sugg:
        by1 = advisor.bilan_y1(a)
        base.update(equity=by1["equity"], debt=by1["debt"], cash=by1["cash"])
        st.markdown(f"<small>Bilan prévisionnel actuel à 12 mois : capitaux propres <b>{tnd(by1['equity'])}</b> · "
                    f"dettes bancaires <b>{tnd(by1['debt'])}</b> · trésorerie <b>{tnd(by1['cash'])}</b>. "
                    "Chaque option montre son effet sur ces chiffres.</small>", unsafe_allow_html=True)
    for s in sugg:
        with st.container(border=True):
            st.markdown(f"<div class='sgt'>{html.escape(s['title'])}</div><div class='sgw'>{html.escape(s['why'])}</div>",
                        unsafe_allow_html=True)
            cols = st.columns(len(s["options"]), gap="small")
            for j, (col, o) in enumerate(zip(cols, s["options"])):
                e = o["effect"]
                star = j == s["recommended"]
                cash = (f"négative au mois {e['first_negative_month']}" if e["first_negative_month"] else "positive")
                col.markdown(
                    f"<div class='opt {'rec' if star else ''}'>{'<div class=star>⭐ Suggéré</div>' if star else ''}"
                    f"<div class='ol'>{html.escape(o['label'])}</div><div class='od'>{html.escape(o['detail'])}</div>"
                    + _effect_line("Écart à financer", max(0, e["gap"]), max(0, base["gap"]))
                    + _effect_line("Trésorerie", cash, None, money=False)
                    + _effect_line("Résultat net an 1", e["net_y1"], base["net"], good_if_lower=False)
                    + "<div class='eff' style='margin-top:4px;color:#64748B'><span>Bilan à 12 mois</span><b></b></div>"
                    + _effect_line("Capitaux propres", e["equity_y1"], base["equity"], good_if_lower=False)
                    + _effect_line("Dettes bancaires", e["debt_y1"], base["debt"])
                    + _effect_line("Trésorerie au bilan", e["cash_y1"], base["cash"], good_if_lower=False)
                    + "</div>", unsafe_allow_html=True)
                if col.button("Choisir", key=f"ch_{fc['id']}_{s['id']}_{j}", width="stretch",
                              type="primary" if star else "secondary"):
                    na = advisor.apply_choice(a, s, j, st.session_state["approver"])
                    out = agent.save_forecast(file, na, actor=st.session_state["approver"])
                    audit.log("4_preparation", "choix_comptable", f"{s['title']} → {o['label']} (v{out['version']})",
                              file_id=file["id"], actor=st.session_state["approver"])
                    st.session_state["flash"] = f"Choix enregistré : {o['label']} → version {out['version']}."
                    st.rerun()
    if a.get("decisions"):
        st.markdown("**Décisions déjà prises**")
        for d in a["decisions"]:
            st.markdown(f"- ✔️ {d['issue']} → **{d['choice']}** <small>({d['by']})</small>", unsafe_allow_html=True)
    return sugg


def tables_block(fc: dict, a: dict, r: dict, file: dict, is_last: bool):
    sub = st.tabs(["Investissements", "Plan de financement", "Compte de résultat", "Trésorerie", "Amortissements & prêt"])
    with sub[0]:
        st.caption("Lignes extraites des devis et factures. L'agent propose la catégorie ; vous pouvez la changer.")
        inv = pd.DataFrame(a["investments"])
        if not inv.empty:
            inv["include"] = inv.get("include", True)
            edited = st.data_editor(
                inv[["include", "label", "amount_ht", "vat_rate", "category", "source"]], hide_index=True, width="stretch",
                column_config={"include": st.column_config.CheckboxColumn("Inclure"),
                               "label": "Désignation", "amount_ht": st.column_config.NumberColumn("Montant HT", format="%.3f"),
                               "vat_rate": "TVA %",
                               "category": st.column_config.SelectboxColumn("Catégorie", options=list(engine.CATEGORIES)),
                               "source": "Document source"}, key=f"inv_{fc['id']}", disabled=not is_last)
            if is_last and st.button("Enregistrer les catégories → nouvelle version", key=f"invb_{fc['id']}"):
                na = deepcopy(a)
                na["investments"] = edited.to_dict("records")
                out = agent.save_forecast(file, na, actor=st.session_state["approver"])
                st.session_state["flash"] = f"Version {out['version']} créée."
                st.rerun()
    with sub[1]:
        rows = [("Investissements HT", r["capex_ht"]), ("TVA sur investissements (avance)", r["capex_vat"]),
                ("Frais de constitution", r["fees"]), ("Stock de départ TTC", r["stock_ht"] + r["stock_vat"]),
                ("Dépôt de garantie", r["deposit"]), (f"BFR ({r['bfr_months']} mois de charges)", r["bfr"]),
                ("Besoin total", r["total_need"]), ("Apport", r["budget"]), ("Prêt", r["loan"]), ("Subventions", r["grants"]),
                ("Écart à financer", max(0, r["gap"]))]
        st.dataframe(pd.DataFrame(rows, columns=["Poste", "TND"]).style.format({"TND": "{:,.0f}"}), hide_index=True,
                     width="stretch")
    with sub[2]:
        pnl = pd.DataFrame(r["pnl"]).set_index("year").T
        pnl.columns = [f"Année {c}" for c in pnl.columns]
        st.dataframe(pnl.style.format("{:,.0f}"), width="stretch")
        if a.get("bank_file"):
            st.markdown(f"VAN à {a['discount_rate']:.0%} : **{tnd(r['van'])}** · TRI : **"
                        + (f"{r['tri']:.1%}" if r["tri"] is not None else "n/c") + "**")
    with sub[3]:
        dfp = pd.DataFrame(r["plan"][:r["horizon"]])[["label", "opening", "financing", "collections", "initial_spend",
                                                      "suppliers", "payroll", "rent", "loan", "vat", "closing"]]
        dfp.columns = ["Mois", "Ouverture", "Financement", "Encaissements", "Dépenses de démarrage", "Fournisseurs",
                       "Salaires+charges", "Loyer TTC", "Prêt", "TVA", "Clôture"]
        st.dataframe(dfp.style.format({c: "{:,.0f}" for c in dfp.columns if c != "Mois"})
                     .map(lambda v: "background-color:#f8d7da" if isinstance(v, (int, float)) and v < 0 else "", subset=["Clôture"]),
                     hide_index=True, width="stretch")
        for n in r["notes"]:
            st.caption(n)
    with sub[4]:
        st.dataframe(pd.DataFrame(r["depreciation"]).rename(columns={"label": "Bien", "category": "Catégorie", "value": "Valeur HT",
                                                                    "rate": "Taux", "y1": "An 1", "y2": "An 2", "y3": "An 3",
                                                                    "source": "Source"}),
                     hide_index=True, width="stretch")
        if r["loan_schedule"] and a["loan_amount"]:
            st.markdown("**Échéancier simulé du prêt** (remplacé par l'échéancier réel de la banque)")
            st.dataframe(pd.DataFrame(r["loan_schedule"]).round(3), hide_index=True, width="stretch")


def incentives_block(a: dict, r: dict, client_id: int):
    status = a.get("label_status") or ("labellisee" if a.get("label_startup") else "non")
    src = "lu dans l'e-mail du client" if a.get("sources", {}).get("label_startup") else "non précisé par le client"
    color = {"labellisee": "#16A34A", "en_cours": "#D97706"}.get(status, "#64748B")
    st.markdown(f"#### 🚀 Tâches spécifiques à cette startup "
                f"<span class='chip' style='background:{color};color:#fff'>{incentives.STATUS_LABELS[status]}</span> "
                f"<small>({src}{' · projet innovant' if a.get('innovative') else ''})</small>", unsafe_allow_html=True)
    for t in incentives.startup_tasks(a, r):
        st.markdown(f"{'✅' if t['done'] else '☐'} {t['task']} — <small>{t['who']}</small>", unsafe_allow_html=True)
    cmp = incentives.label_comparison(a)
    st.markdown("**Ce que change le label (mêmes hypothèses, calcul Python)**")
    st.dataframe(pd.DataFrame({
        "": ["Impôt sur les sociétés (3 ans)", "Résultat net cumulé (3 ans)", "Trésorerie fin de période", "1er mois négatif"],
        "Sans label": [tnd(cmp["sans"]["is_3ans"]), tnd(cmp["sans"]["net_3ans"]), tnd(cmp["sans"]["tresorerie_fin"]),
                       cmp["sans"]["first_negative"]],
        "Avec label": [tnd(cmp["avec"]["is_3ans"]), tnd(cmp["avec"]["net_3ans"]), tnd(cmp["avec"]["tresorerie_fin"]),
                       cmp["avec"]["first_negative"]]}), hide_index=True, width="stretch")
    st.caption("Le label est accordé par le Collège Startup : l'agent ne le présume jamais. Version banque = scénario prudent.")
    st.divider()
    for it in incentives.check(a, r):
        icon = "✅" if it["applies"] else "▫️"
        st.markdown(f"{icon} **{it['name']}** — {it['detail']}  \n<small>{it['status']} · source : {it['source']}</small>",
                    unsafe_allow_html=True)
    st.markdown("**Formalités de création**")
    for i, fm in enumerate(incentives.FORMALITIES):
        st.checkbox(f"{fm['step']} — {fm['who']}", key=f"form_{client_id}_{i}")


def page_forecast():
    page_header("Clients startups · Création", "Étude prévisionnelle guidée",
                "① Questionnaire → ② analyse expliquée pas à pas → ③ l'agent propose, vous choisissez.")
    client = pick_startup()
    if not client:
        return
    versions = db.q("SELECT id, version, approved, created_at FROM forecasts WHERE client_id = ? ORDER BY version DESC", (client["id"],))
    vsel = st.selectbox("Version", versions, format_func=lambda v: f"v{v['version']}" + (" ✅ approuvée" if v["approved"] else "")
                        + f" · {v['created_at'][:16]}" + (" (dernière)" if v["version"] == versions[0]["version"] else ""))
    fc = db.q1("SELECT * FROM forecasts WHERE id = ?", (vsel["id"],))
    a, r = loads(fc["assumptions_json"], {}), loads(fc["results_json"], {})
    file = agent.get_file(fc["file_id"])
    is_last = vsel["version"] == versions[0]["version"]
    if not is_last:
        st.warning("Ancienne version : consultation seulement. Sélectionnez la dernière version pour modifier.")
    if st.button("🧭 Suivre ce dossier pas à pas", key="to_guide_fc"):
        go_to(GUIDE, file_id=file["id"])
    fc_tiles(a, r)
    if loads(fc["diff_json"], []):
        with st.expander(f"Ce qui a changé dans la v{fc['version']}"):
            for d in loads(fc["diff_json"], []):
                st.markdown(f"- {d}")
    n_missing = len(advisor.missing_questions(a))
    n_sugg = len(advisor.suggestions(a, r)) if is_last else 0
    tabs = st.tabs([f"① Questionnaire ({n_missing} à confirmer)", "② Analyse pas à pas",
                    f"③ Suggestions de l'agent ({n_sugg} à décider)", "④ Tableaux détaillés", "⑤ Incitations & formalités"])
    with tabs[0]:
        questionnaire_block(fc, a, file, is_last)
    with tabs[1]:
        analysis_block(fc, a, r, file)
    with tabs[2]:
        suggestions_block(fc, a, r, file, is_last)
    with tabs[3]:
        tables_block(fc, a, r, file, is_last)
    with tabs[4]:
        incentives_block(a, r, client["id"])
    st.divider()
    st.caption("Document prévisionnel d'aide à la décision : ni bilan certifié ni avis fiscal. Rien ne part sans votre validation.")
    if st.button("📤 Préparer l'envoi de cette version au client (passe par la validation)", type="primary", disabled=not is_last):
        for m in approval.pending(file["id"]):
            if m["kind"] == "forecast_cover":
                db.ex("UPDATE messages SET status = 'superseded' WHERE id = ?", (m["id"],))
        agent.generate_forecast_draft(file)
        agent.set_file(file["id"], stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
        go_to("✅ Validation", file_id=file["id"])


# =============================================================================================
# GUIDED PATH
# =============================================================================================
STEP_FR = {"1_demande": "📥 Réception de l'e-mail", "2_protection": "🔒 Protection des données",
           "2_comprehension": "🧭 Compréhension de la demande", "3_verification": "🔎 Lecture et contrôle des pièces",
           "4_preparation": "✍️ Préparation", "5_validation": "✅ Validation du comptable", "6_envoi": "📤 Envoi"}


def file_forecast(file: dict) -> dict | None:
    fc = agent.latest_forecast(file["client_id"])
    return fc if fc and fc["file_id"] == file["id"] else None


def guide_steps(file: dict) -> list[tuple[str, str]]:
    if file["stage"] == "awaiting_plan":
        return [("plan", "Plan de traitement")]
    steps = [("plan", "Plan de traitement"), ("trace", "Ce que l'agent a fait"), ("docs", "Vérifier les pièces")]
    if file_forecast(file):
        steps += [("quest", "Hypothèses"), ("analysis", "Vérifier les calculs"), ("sugg", "Suggestions")]
    steps.append(("decide", "Valider et envoyer"))
    return steps


def agent_timeline(file: dict):
    rows = [e for e in audit.entries(file["id"]) if e["step"] in STEP_FR]
    starts = [i for i, e in enumerate(rows) if e["action"].startswith("reception")]
    cut = starts[-1] if starts else 0
    older, latest = rows[:cut], rows[cut:]

    def render(entries):
        groups = []
        for e in entries:
            if groups and groups[-1][0] == e["step"]:
                groups[-1][1].append(e)
            else:
                groups.append((e["step"], [e]))
        for n, (stp, es) in enumerate(groups, 1):
            who = "vous" if es[0]["actor"] not in ("agent", "démo") else "l'agent"
            lines = "".join(f"<li>{html.escape(masker.unmask(x['result']))}</li>" for x in es[:12])
            more = f"<li>… et {len(es) - 12} autre(s)</li>" if len(es) > 12 else ""
            st.markdown(f"<div class='tl'><div class='tln'>{n}</div><div><div class='tlt'>{STEP_FR[stp]} "
                        f"<small>par {who}</small></div><ul>{lines}{more}</ul></div></div>", unsafe_allow_html=True)

    render(latest)
    if older:
        with st.expander(f"Tours précédents ({len(older)} actions)"):
            render(older)


def plan_block(file: dict):
    """The agent's processing plan: the accountant approves it or corrects it before any processing."""
    from pipeline import plan as planm
    p = planm.get(file)
    docs = agent.get_docs(file["id"])
    if not p:
        st.info("Pas de plan pour ce dossier (dossier traité avant l'ajout de cette étape).")
        return
    approved = p.get("status") == "approved"
    types = list(planm.TYPE_LABELS)
    if approved:
        alert_line("ok", f"Plan approuvé par {p.get('approved_by')}" + (" : " + " ; ".join(p["changes"]) if p.get("changes") else
                                                                        " tel que proposé par l'agent."))
        rtype = p["request_type"]
        view = p
    else:
        rtype = st.selectbox("Type de demande", types, index=types.index(p["suggested_type"]) if p["suggested_type"] in types else 0,
                             format_func=lambda t: planm.TYPE_LABELS[t] + ("  ⭐ suggéré par l'agent" if t == p["suggested_type"] else ""),
                             key=f"plan_type_{file['id']}")
        view = p if rtype == p["suggested_type"] else planm.build(file, docs, rtype)
    c1, c2 = st.columns([1.2, 1], gap="medium")
    with c1:
        with st.container(border=True):
            st.markdown(f"<div class='sgt'>🧭 {html.escape(view['goal'])}</div>", unsafe_allow_html=True)
            st.markdown("**Pourquoi l'agent propose ce traitement**")
            for w in p["why"]:
                io_item(html.escape(w))
            st.markdown(f"**Résultat attendu :** {html.escape(view['output'])}")
        st.markdown("**Ce que l'agent fera de chaque pièce**")
        st.dataframe([{"Pièce": d["filename"], "Type reconnu": planm.DOC_TYPE_FR.get(d["doc_type"], d["doc_type"]),
                       "Utilisation": d["role"]} for d in view["documents"]], hide_index=True, width="stretch",
                     column_config={"Utilisation": st.column_config.TextColumn(width="large")})
    with c2:
        with st.container(border=True):
            st.markdown("<div class='sgt'>✅ Traitements prévus</div><div class='sgw'>Décochez ce que l'agent ne doit pas faire "
                        "(les traitements grisés sont obligatoires).</div>", unsafe_allow_html=True)
            on = {}
            for s_ in view["steps"]:
                on[s_["id"]] = st.checkbox(s_["label"], value=s_["on"], disabled=approved or not s_["optional"],
                                           key=f"plan_{file['id']}_{rtype}_{s_['id']}")
            instr = st.text_area("Vos instructions à l'agent (facultatif)", value=p.get("instructions", ""), disabled=approved,
                                 placeholder="Ex. : ne pas demander le bail, le client l'apportera au rendez-vous ; "
                                             "vérifier surtout le prix de vente…", key=f"plan_instr_{file['id']}")
            if not approved:
                corrected = rtype != p["suggested_type"] or any(not v for v in on.values()) or instr.strip()
                if st.button("✏️ Corriger et lancer le traitement" if corrected else "✅ Approuver et lancer le traitement",
                             type="primary", width="stretch", key=f"plan_ok_{file['id']}"):
                    with st.spinner("L'agent traite le dossier selon votre plan…"):
                        planm.approve(file["id"], st.session_state["approver"], rtype, on, instr)
                    st.session_state["flash"] = "Plan " + ("corrigé" if corrected else "approuvé") + " : l'agent a traité le dossier."
                    st.session_state[f"gstep_{file['id']}"] = 1
                    st.rerun()
                st.caption("Rien n'est contrôlé, calculé ni préparé avant votre accord.")


def page_guide():
    page_header("Parcours guidé", "Suivez le dossier étape par étape",
                "L'agent a travaillé ; vous vérifiez chaque étape, vous corrigez, puis vous décidez.")
    file = pick_file("Dossier suivi")
    if not file:
        return
    steps = guide_steps(file)
    key = f"gstep_{file['id']}"
    i = min(st.session_state.get(key, 0), len(steps) - 1)
    cols = st.columns(len(steps))
    for j, (sid, label) in enumerate(steps):
        done = j < i
        if cols[j].button(f"{'✓' if done else j + 1}. {label}", key=f"gnav_{file['id']}_{sid}", width="stretch",
                          type="primary" if j == i else "secondary"):
            st.session_state[key] = j
            st.rerun()
    sid, label = steps[i]
    docs = agent.get_docs(file["id"])
    cl = loads(file["checklist_json"], {})
    inbound = inbound_emails(file)
    pend = approval.pending(file["id"])
    fc_row = file_forecast(file)

    def goto_step(step_id):
        st.session_state[key] = [s for s, _ in steps].index(step_id)
        st.rerun()

    sec_head(i + 1, label)
    if sid == "plan":
        if file["stage"] == "awaiting_plan":
            st.caption("L'agent a lu l'e-mail et identifié les pièces. Avant de traiter, il vous propose un plan : "
                       "approuvez-le, ou corrigez-le (type de demande, traitements, instructions).")
        plan_block(file)
    elif sid == "trace":
        st.markdown(f"**Client :** {client_name(file['client_id'])} · **Demande :** "
                    f"{agent.REQUEST_LABELS.get(file['request_type'], '—')} · **Statut :** {agent.STATUS_LABELS.get(file['status'])}")
        show_inbound(inbound[-1:], expanded=False)
        stepper(file)
        agent_timeline(file)
        if pend:
            alert_line("medium", f"L'agent attend votre décision : {KIND_FR.get(pend[0]['kind'], pend[0]['kind'])}. "
                                 "Suivez les étapes pour vérifier son travail.")
    elif sid == "docs":
        docs_tiles(docs, cl, inbound)
        applied_recap(file)
        decide = any(m["kind"] == "missing_doc_request" for m in pend)
        if decide:
            st.caption("Ouvrez chaque document à gauche : le problème est encadré en rouge et la proposition de l'agent "
                       "est juste au-dessus. ⭐ = suggestion de l'agent, déjà sélectionnée.")
        if docs:
            docs_review(file, docs, decide=decide)
        if not decide:
            proposals(file, cl, pend[0] if pend else None)
    elif sid in ("quest", "analysis", "sugg") and fc_row:
        fc = db.q1("SELECT * FROM forecasts WHERE client_id = ? ORDER BY version DESC LIMIT 1", (file["client_id"],))
        a, r = loads(fc["assumptions_json"], {}), loads(fc["results_json"], {})
        fc_tiles(a, r)
        if sid == "quest":
            questionnaire_block(fc, a, file, True)
        elif sid == "analysis":
            analysis_block(fc, a, r, file, on_fix=lambda: goto_step("quest"))
        else:
            suggestions_block(fc, a, r, file, True)
            with st.expander("Voir les tableaux détaillés (investissements, résultat, trésorerie…)"):
                tables_block(fc, a, r, file, True)
    elif sid == "decide":
        if pend:
            msg = pend[0]
            if msg["kind"] == "forecast_cover" and not stale_forecast_draft(msg, file):
                st.markdown("**Le document qui partira au client**")
                forecast_result(msg, file, show_edit=False)
            decision(msg, file, cl)
        else:
            sent = db.q("SELECT * FROM messages WHERE file_id = ? AND direction = 'out' AND status = 'sent' ORDER BY id DESC",
                        (file["id"],))
            if sent:
                alert_line("ok", f"Dernier envoi : « {masker.unmask(sent[0]['subject'])} » "
                                 f"({KIND_FR.get(sent[0]['kind'], sent[0]['kind'])}). Statut du dossier : "
                                 f"{agent.STATUS_LABELS.get(file['status'])}.")
                sm = loads(sent[0]["meta_json"], {})
                s1, s2 = st.columns(2, gap="medium")
                with s1:
                    st.markdown("<div class='vcard' style='border-top-color:#0F766E'>📧 Envoyé au client</div>",
                                unsafe_allow_html=True)
                    with st.expander("Voir l'e-mail envoyé"):
                        mail_box(masker.unmask(sent[0]["masked_body"]), sent[0]["language"])
                    for a_ in loads(sent[0]["attachments_json"], []):
                        if Path(a_).exists():
                            st.download_button(f"📎 {Path(a_).name}", Path(a_).read_bytes(), file_name=Path(a_).name,
                                               width="stretch", key=f"sentatt_{sent[0]['id']}_{Path(a_).name}")
                with s2:
                    st.markdown("<div class='vcard' style='border-top-color:#334155'>🗂️ Pour le cabinet</div>",
                                unsafe_allow_html=True)
                    csvs = [d["csv"] for d in sm.get("deliverables", []) if d.get("csv")] or ([sm["csv"]] if sm.get("csv") else [])
                    for c_ in csvs:
                        if Path(c_).exists():
                            st.download_button(f"📊 {Path(c_).name}", Path(c_).read_bytes(), file_name=Path(c_).name,
                                               width="stretch", key=f"sentcsv_{sent[0]['id']}_{Path(c_).name}")
                    if not csvs:
                        io_item("Aucun fichier pour ce type d'envoi")
            if file["status"] == "EN_ATTENTE_DOCUMENTS":
                st.info("Le dossier attend la réponse du client. Quand elle arrive, traitez-la dans la boîte de réception : "
                        "le parcours reprendra ici.")
            if fc_row and st.button("📤 Préparer l'envoi du prévisionnel (dernière version)", type="primary", key="guide_send_fc"):
                agent.generate_forecast_draft(file)
                agent.set_file(file["id"], stage="awaiting_approval", status="EN_ATTENTE_VALIDATION")
                st.rerun()
            if st.button("📥 Retour à la boîte de réception", key="guide_inbox"):
                go_to(PAGES[0])
    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    p, _, n = st.columns([1, 2, 1])
    if i > 0 and p.button(f"← {steps[i - 1][1]}", width="stretch", key=f"gprev_{file['id']}"):
        st.session_state[key] = i - 1
        st.rerun()
    if i < len(steps) - 1 and n.button(f"Suivant : {steps[i + 1][1]} →", type="primary", width="stretch",
                                       key=f"gnext_{file['id']}"):
        st.session_state[key] = i + 1
        st.rerun()


# =============================================================================================
# 6. MONTHLY FOLLOW-UP
# =============================================================================================
def followup_trend(client_id: int, snaps: list[dict]):
    """Courbe mois par mois : trésorerie prévue (12 mois), trésorerie réelle (relevés reçus) et projection."""
    from followup import monthly as fu
    fc = agent.latest_forecast(client_id, approved_only=True) or agent.latest_forecast(client_id)
    if not fc:
        return
    plan = fc["results"]["plan"]
    horizon = min(12, fc["results"].get("horizon", len(plan)))     # la courbe montre la 1re année
    ans = [loads(x["actuals_json"], {}) for x in snaps]
    ans = [a for a in ans if a.get("month_index")]
    st.subheader(f"Évolution mois par mois · {len(ans)} mois suivi(s)")
    if not ans:
        return
    last = ans[-1]
    n_alerts = sum(1 for a in last["alerts"] if a["level"] == "high")
    t1, t2, t3, t4 = st.columns(4)
    t1.metric("Mois suivis", f"{len(ans)} / {horizon}", f"dernier : {last['month_label']}", delta_color="off")
    t2.metric("Encaissé vs prévu (cumul)",
              f"{sum(a['actual']['collections'] for a in ans) / max(1, sum(a['forecast']['collections'] for a in ans)):.0%}",
              (f"{last['ratio'] - ans[-2]['ratio']:+.0%} sur le dernier mois" if len(ans) > 1 and last["ratio"] is not None
               and ans[-2]["ratio"] is not None else None))
    t3.metric("Trésorerie réelle", tnd(last["actual"]["closing"]),
              f"{last['actual']['closing'] - last['forecast']['closing']:+,.0f} TND vs prévu".replace(",", " "))
    pj = last.get("projection") or {}
    t4.metric("Projection", "Négative en " + pj["negative_label"] if pj.get("negative_in_months") else "Reste positive",
              f"{n_alerts} alerte(s) ce mois" if n_alerts else "aucune alerte forte", delta_color="off")

    labels = [p["label"] for p in plan[:horizon]]
    BLUE, ORANGE, GRID, INK = "#257de0", "#f47230", "#EEF2F7", "#666666"
    fig = go.Figure()
    fig.add_scatter(x=labels, y=[p["closing"] for p in plan[:horizon]], name="Prévu", mode="lines+markers",
                    line=dict(color=ORANGE, width=2, dash="dash"), marker=dict(size=8, color=ORANGE),
                    hovertemplate="%{x}<br>Prévu : %{y:,.0f} TND<extra></extra>")
    fig.add_scatter(x=[a["month_label"] for a in ans], y=[a["actual"]["closing"] for a in ans], name="Réel (relevés)",
                    mode="lines+markers", line=dict(color=BLUE, width=2),
                    marker=dict(size=10, color=BLUE, line=dict(color="#fff", width=2)),
                    hovertemplate="%{x}<br>Réel : %{y:,.0f} TND<extra></extra>")
    if last["ratio"] is not None and last["actual"]["closing"] is not None:
        proj = fu.projection_series(plan, last["month_index"], last["actual"]["closing"], last["ratio"], horizon)
        if proj:
            fig.add_scatter(x=[last["month_label"]] + [p["label"] for p in proj],
                            y=[last["actual"]["closing"]] + [p["cash"] for p in proj],
                            name=f"Projection (encaissements à {max(0.2, min(1.5, last['ratio'])):.0%})", mode="lines",
                            line=dict(color=BLUE, width=2, dash="dot"),
                            hovertemplate="%{x}<br>Projection : %{y:,.0f} TND<extra></extra>")
    fig.add_hline(y=0, line=dict(color="#c62828", width=1), annotation_text="0 TND",
                  annotation_position="bottom left", annotation_font_color=INK)
    fig.add_annotation(x=last["month_label"], y=last["actual"]["closing"], text=f"{last['actual']['closing']:,.0f}".replace(",", " "),
                       showarrow=False, yshift=-20, font=dict(color="#191919", size=12))
    fig.update_layout(title=dict(text="Trésorerie de fin de mois (TND)", font=dict(size=14, color="#191919")),
                      height=360, margin=dict(l=10, r=10, t=50, b=10), plot_bgcolor="#fff", paper_bgcolor="#fff",
                      yaxis=dict(gridcolor=GRID, zeroline=False, tickformat=",.0f"), xaxis=dict(showgrid=False),
                      legend=dict(orientation="h", y=-0.15), hovermode="x unified",
                      font=dict(family="Inter, Segoe UI", color=INK), separators=", ")
    st.plotly_chart(fig, width="stretch", key=f"trend_cash_{client_id}")

    bars = go.Figure()
    xs = [a["month_label"] for a in ans]
    bars.add_bar(x=xs, y=[a["forecast"]["collections"] for a in ans], name="Prévu", marker_color=ORANGE,
                 hovertemplate="%{x}<br>Prévu : %{y:,.0f} TND<extra></extra>")
    bars.add_bar(x=xs, y=[a["actual"]["collections"] for a in ans], name="Réel", marker_color=BLUE,
                 text=[f"{a['ratio']:.0%}" if a["ratio"] is not None else "" for a in ans], textposition="outside",
                 hovertemplate="%{x}<br>Réel : %{y:,.0f} TND<extra></extra>")
    bars.update_layout(title=dict(text="Encaissements clients : prévu vs réel (TND)", font=dict(size=14, color="#191919")),
                       barmode="group", bargap=0.35, bargroupgap=0.08, height=300, margin=dict(l=10, r=10, t=50, b=10),
                       plot_bgcolor="#fff", paper_bgcolor="#fff", yaxis=dict(gridcolor=GRID, tickformat=",.0f"),
                       legend=dict(orientation="h", y=-0.2), font=dict(family="Inter, Segoe UI", color=INK), separators=", ")
    st.plotly_chart(bars, width="stretch", key=f"trend_coll_{client_id}")

    rows = []
    for a in ans:
        pj = a.get("projection") or {}
        rows.append({"Mois": a["month_label"], "Encaissé (TND)": round(a["actual"]["collections"]),
                     "Prévu (TND)": round(a["forecast"]["collections"]),
                     "Taux": f"{a['ratio']:.0%}" if a["ratio"] is not None else "—",
                     "Trésorerie réelle": round(a["actual"]["closing"] or 0), "Trésorerie prévue": round(a["forecast"]["closing"]),
                     "Projection": f"négative en {pj['negative_label']}" if pj.get("negative_in_months") else "positive",
                     "Confiance": a["confidence"], "Alertes": len(a["alerts"])})
    with st.expander("📋 Tableau mois par mois", expanded=False):
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if len(ans) > 1:
        first_pj, last_pj = ans[0].get("projection") or {}, pj
        if first_pj.get("negative_in_months") and not last_pj.get("negative_in_months"):
            st.success(f"Tendance : en {ans[0]['month_label']} la projection annonçait une trésorerie négative en "
                       f"{first_pj['negative_label']} ; en {last['month_label']}, avec des encaissements remontés à "
                       f"{last['ratio']:.0%} du prévu, elle reste positive.")
        elif last_pj.get("negative_in_months"):
            st.warning(f"Tendance : à ce rythme, la trésorerie devient négative en {last_pj['negative_label']}.")


def page_followup():
    page_header("Clients startups · Suivi", "Réel vs prévisionnel", "Chaque mois, à partir des pièces reçues, même partielles, avec un niveau de confiance.")
    snaps = db.q("SELECT s.*, c.display_name, c.company FROM snapshots s JOIN clients c ON c.id = s.client_id ORDER BY s.id DESC")
    if not snaps:
        st.info("Aucun suivi mensuel : il faut un prévisionnel approuvé puis un envoi mensuel du client (e-mail E3).")
        return
    clients = {}
    for x in snaps:
        clients.setdefault(x["client_id"], f"{x['company']} · {x['display_name']}" if x.get("company") else x["display_name"])
    cid = st.selectbox("Startup suivie", list(clients), format_func=lambda k: clients[k], key="fu_client")
    mine = sorted([x for x in snaps if x["client_id"] == cid], key=lambda x: (x["period"], x["id"]))
    by_period = {}
    for x in mine:                                     # un point par mois : le dernier relevé reçu
        by_period[x["period"]] = x
    mine = list(by_period.values())
    followup_trend(cid, mine)
    st.subheader("Détail d'un mois")
    s = st.selectbox("Mois", list(reversed(mine)), key="fu_month",
                     format_func=lambda x: f"{x['period']} · confiance {x['confidence']}")
    an = loads(s["actuals_json"], {})
    colors = {"Élevée": "#2e7d32", "Faible": "#ef6c00", "Aucune": "#c62828"}
    st.markdown(f"<span class='badge' style='background:{colors.get(an['confidence'], '#607d8b')}'>Confiance : {an['confidence']}</span>"
                f" &nbsp; {an['confidence_reason']} · mois {an['month_index']} du prévisionnel ({an['month_label']})",
                unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    c1.metric("Encaissements", tnd(an["actual"]["collections"]),
              f"{(an['ratio'] - 1):+.0%} vs prévu" if an["ratio"] is not None else None)
    c2.metric("Décaissements", tnd(an["actual"]["outflows"]), f"prévu {tnd(an['forecast']['outflows'])}", delta_color="off")
    c3.metric("Trésorerie fin de mois", tnd(an["actual"]["closing"]),
              f"{an['actual']['closing'] - an['forecast']['closing']:+,.0f} TND vs prévu".replace(",", " ")
              if an["actual"]["closing"] is not None else None)
    for al in an["alerts"]:
        alert_line(al["level"], al["text"])
    fig = go.Figure()
    cats = ["Encaissements", "Décaissements", "Trésorerie fin de mois"]
    fig.add_bar(x=cats, y=[an["forecast"]["collections"], an["forecast"]["outflows"], an["forecast"]["closing"]], name="Prévu",
                marker_color="#99F6E4")
    fig.add_bar(x=cats, y=[an["actual"]["collections"], an["actual"]["outflows"], an["actual"]["closing"]], name="Réel",
                marker_color="#0F4C5C")
    fig.update_layout(barmode="group", height=320, margin=dict(l=10, r=10, t=30, b=10), plot_bgcolor="#fff",
                      paper_bgcolor="#fff", yaxis=dict(gridcolor="#EEF2F7"), font=dict(family="Inter, Segoe UI"))
    st.plotly_chart(fig, width="stretch", key="fu_month_chart")
    if an.get("projection"):
        pj = an["projection"]
        st.caption(f"Projection : encaissements à {pj['ratio_used']:.0%} du prévu pour les mois suivants, en partant de la "
                   f"trésorerie réelle." + (f" Trésorerie négative en {pj['negative_label']}." if pj["negative_in_months"] else ""))
    st.subheader("Opérations bancaires classées automatiquement")
    st.dataframe(pd.DataFrame(an["lines"]).rename(columns={"date": "Date", "label": "Libellé", "category": "Catégorie",
                                                          "amount": "Montant"}), hide_index=True, width="stretch")
    st.divider()
    st.markdown("**Votre décision** : l'agent alerte, vous décidez de conseiller le client.")
    if st.button("✍️ Rédiger un conseil au client (passe par la validation)", type="primary"):
        points = [a["text"] for a in an["alerts"] if a["level"] == "high"]
        points.append("Nous vous proposons un rendez-vous pour revoir vos encaissements et vos délais clients")
        approval.draft_advice(s["file_id"], st.session_state["approver"], points)
        go_to("✅ Validation", file_id=s["file_id"])


# =============================================================================================
# 7. AUDIT
# =============================================================================================
def page_audit():
    page_header("Traçabilité", "Journal d'audit", "Chaque action de l'agent ou du comptable : heure, entrée, résultat, modèle, version du prompt.")
    st.caption("Chaque action (agent ou comptable) est enregistrée avec l'heure, l'entrée et le résultat. "
               "Chaque ligne contient l'empreinte de la précédente : modifier une ligne casse la chaîne. "
               "C'est un contrôle d'intégrité, pas une protection complète : il ne remplace ni les droits d'accès, "
               "ni le chiffrement, ni une sauvegarde protégée.")
    if st.button("🔍 Vérifier l'intégrité du journal", type="primary"):
        ok, broken = audit.verify_chain()
        if ok:
            st.success("Chaîne intacte : aucune modification détectée.")
        else:
            st.error(f"Chaîne rompue à la ligne {broken} : le journal a été modifié.")
    rows = audit.entries()
    if rows:
        df = pd.DataFrame(rows)[["id", "ts", "file_id", "step", "action", "result", "actor", "model", "prompt_version", "hash"]]
        df["hash"] = df["hash"].str[:12] + "…"
        f = st.multiselect("Filtrer par dossier", sorted(df["file_id"].dropna().unique()))
        if f:
            df = df[df["file_id"].isin(f)]
        st.dataframe(df, hide_index=True, width="stretch", height=520)
        st.download_button("Exporter le journal (CSV)", pd.DataFrame(rows).to_csv(index=False).encode("utf-8-sig"),
                           file_name="journal_audit.csv")


# =============================================================================================
# 8. SECURITY
# =============================================================================================
def page_security():
    page_header("Règle 01 · Confidentialité", "Sécurité et confidentialité", "Ce qui reste local, ce qui part vers l'IA, et les preuves en direct.")
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Qui voit quoi")
        st.markdown(f"""
- **Documents originaux** : restent sur cet ordinateur (`data/storage`).
- **Table de correspondance des jetons** : chiffrée localement (`data/vault.enc`), jamais envoyée, jamais journalisée.
- **Modèle d'IA** : {llm.provider_label()}. Il ne reçoit que du texte **masqué** et des champs **autorisés**.
- **Calculs** (totaux, TVA, BFR, VAN) : moteur Python, jamais l'IA.
- **Envoi** : uniquement après votre approbation, noms réels restaurés localement.
- **Clés d'API** : dans `.env` (ignoré par git), jamais dans le code.""")
        st.subheader("Tester le masquage")
        txt = st.text_area("Texte à masquer", "Bonjour, je suis Madame Leila Trabelsi, CIN 11223344, tél +216 22 333 444, "
                                              "RIB 10 200 0123456789012 99, MF 1234567A/A/M/000, leila@example.tn")
        if st.button("Masquer"):
            m, rep = masker.mask(txt)
            st.code(m)
            st.caption("Détecté : " + ", ".join(f"{d['kind']}→{d['token']}" for d in rep))
    with c2:
        st.subheader("Preuves en direct")
        if st.button("1. Test de fuite : chercher les vraies valeurs dans tout ce qui est parti vers l'IA"):
            values = [v for v in vault.load().all_values() if len(v) >= 4]
            calls = approval.outgoing_payloads()
            leaks = [(c["id"], v) for c in calls for v in values if v.lower() in (c["payload_masked"] or "").lower()]
            if not leaks:
                st.success(f"0 fuite sur {len(calls)} appels et {len(values)} valeurs sensibles connues.")
            else:
                st.error(f"{len(leaks)} fuite(s) : {leaks[:5]}")
        if st.button("2. Tentative d'envoi sans validation"):
            pend = approval.pending()
            if not pend:
                st.info("Aucun brouillon en attente pour tester : traitez un e-mail d'abord.")
            else:
                try:
                    approval.execute_send(pend[0]["id"], actor="test sécurité")
                    st.error("Envoyé : ceci ne devrait jamais arriver")
                except approval.ApprovalRequired as e:
                    st.success(f"Refusé et journalisé : {e}")
        if st.button("3. Document piégé (injection de consignes)"):
            d = db.q1("SELECT * FROM documents WHERE filename = 'note_fournisseur.pdf'")
            if d:
                st.markdown(f"{badge(d['status'])} {d['filename']} — " + "; ".join(loads(d['reasons_json'], [])), unsafe_allow_html=True)
                st.caption("Le texte du document a été traité comme une donnée : aucune action n'a été déclenchée.")
            else:
                st.info("Traitez l'e-mail E1 d'abord.")
        if st.button("4. Bloquer un envoi non masqué vers l'IA"):
            from privacy import gate
            try:
                gate.check("classify_request", {"email_masked": "Je suis Amira Ben Salah, CIN 09876543",
                                                "attachment_names_masked": [], "language": "fr"})
                st.error("Passé : ne devrait pas arriver")
            except gate.PrivacyViolation as e:
                st.success(f"Bloqué avant l'appel : {e}")
        st.subheader("Évaluation du prototype")
        st.caption("Rejoue les 4 e-mails dans un dossier temporaire (vos données ne sont pas touchées) et compare "
                   "au résultat attendu, écrit indépendamment lors de la génération des données fictives.")
        if st.button("📏 Lancer l'évaluation"):
            import subprocess
            import sys as _sys
            with st.spinner("Évaluation en cours…"):
                out = subprocess.run([_sys.executable, str(config.ROOT / "scripts" / "evaluate.py")], capture_output=True,
                                     text=True, encoding="utf-8", cwd=str(config.ROOT), env={**__import__("os").environ,
                                                                                             "PYTHONIOENCODING": "utf-8"})
            report_md = out.stdout[out.stdout.find("## "):] if "## " in out.stdout else out.stderr[-2000:]
            st.session_state["eval_md"] = report_md
        if st.session_state.get("eval_md"):
            st.markdown(st.session_state["eval_md"].replace("## ", "##### ", 1))
        st.subheader("Journal des appels à l'IA")
        calls = approval.outgoing_payloads()
        if calls:
            st.dataframe(pd.DataFrame(calls)[["id", "created_at", "file_id", "task", "provider", "prompt_version"]],
                         hide_index=True, width="stretch", height=260)


# =============================================================================================
# 9. SETTINGS
# =============================================================================================
def page_settings():
    page_header("Configuration", "Paramètres du cabinet", "Règles, seuils, format d'export : injectés automatiquement dans chaque traitement.")
    s = db.get_settings()
    st.caption("Ces paramètres sont injectés automatiquement dans chaque traitement. Les taux marqués « à confirmer » "
               "doivent être validés par un expert-comptable avant un pilote réel.")
    with st.form("settings"):
        c1, c2 = st.columns(2)
        firm = c1.text_input("Nom du cabinet", s["firm_name"])
        sig = c1.text_area("Signature des e-mails", s["firm_signature"])
        rates = c1.text_input("Taux de TVA autorisés (%, à confirmer)", ", ".join(map(str, s["vat_rates"])))
        fodec = c1.number_input("Taux FODEC (%, à confirmer)", value=float(s["fodec_rate"]))
        tol = c1.text_input("Tolérance d'arrondi (TND)", s["amount_tolerance"])
        horizon = c2.selectbox("Horizon du plan de trésorerie (mois)", [12, 24, 36], index=[12, 24, 36].index(int(s["horizon_months"])))
        disc = c2.number_input("Taux d'actualisation (VAN)", value=float(s["discount_rate"]), step=0.01)
        tax = c2.number_input("Taux d'IS (à confirmer)", value=float(s["corporate_tax_rate"]), step=0.01)
        soc = c2.number_input("Charges patronales (à confirmer)", value=float(s["employer_social_rate"]), step=0.005, format="%.4f")
        sim = c2.text_input("Date simulée (démo, AAAA-MM-JJ, vide = aujourd'hui)", s.get("simulated_today", ""))
        req = s["required_docs"]
        req_c = c2.multiselect("Pièces obligatoires — dossier de création", ["devis", "bail", "releve_bancaire", "facture"],
                               req.get("creation_file", []))
        if st.form_submit_button("Enregistrer", type="primary"):
            db.set_setting("firm_name", firm)
            db.set_setting("firm_signature", sig)
            db.set_setting("vat_rates", [int(x) for x in rates.replace(" ", "").split(",") if x])
            db.set_setting("fodec_rate", fodec)
            db.set_setting("amount_tolerance", tol)
            db.set_setting("horizon_months", horizon)
            db.set_setting("discount_rate", disc)
            db.set_setting("corporate_tax_rate", tax)
            db.set_setting("employer_social_rate", soc)
            db.set_setting("simulated_today", sim)
            req["creation_file"] = req_c
            db.set_setting("required_docs", req)
            audit.log("parametres", "modification", "Paramètres du cabinet modifiés", actor=st.session_state["approver"])
            st.success("Enregistré.")
    st.subheader("Règles comptables et fiscales utilisées : source, date, statut")
    st.caption("Une règle reste « À confirmer » tant qu'un expert-comptable ne l'a pas validée. "
               "Les règles non confirmées sont listées dans le PDF du prévisionnel.")
    rules = pd.DataFrame(s.get("rules_meta", []))
    if not rules.empty:
        ed_rules = st.data_editor(rules, hide_index=True, width="stretch", disabled=["Règle", "Utilisée pour"],
                                  column_config={"Statut": st.column_config.SelectboxColumn(
                                      "Statut", options=["À confirmer", "Confirmé", "Modifié"])})
        if st.button("Enregistrer les statuts des règles"):
            db.set_setting("rules_meta", ed_rules.to_dict("records"))
            audit.log("parametres", "regles", "Statuts des règles mis à jour", actor=st.session_state["approver"])
            st.success("Enregistré.")
    st.subheader("Colonnes de l'export CSV (format d'import du logiciel comptable)")
    cols = pd.DataFrame(s["csv_columns"], columns=["Colonne du logiciel", "Champ extrait"])
    ed = st.data_editor(cols, num_rows="dynamic", hide_index=True, width="stretch")
    if st.button("Enregistrer le format d'export"):
        db.set_setting("csv_columns", ed.values.tolist())
        st.success("Format enregistré.")


if st.session_state.get("flash"):
    st.toast(st.session_state.pop("flash"))

{
    "📥 Boîte de réception": page_inbox, GUIDE: page_guide, "🗂️ Dossiers": page_board, "📄 Dossier": page_file,
    "✅ Validation": page_validation, "📈 Prévisionnel": page_forecast, "📊 Suivi mensuel": page_followup,
    "🧾 Journal d'audit": page_audit, "🔒 Sécurité": page_security, "⚙️ Paramètres": page_settings,
}[page]()
