"""Central configuration. Secrets come from environment variables (.env), never from code."""
from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DATA_DIR = Path(os.getenv("HSEBHA_DATA_DIR", ROOT / "data"))
DB_PATH = DATA_DIR / "hsebha.db"
STORAGE_DIR = DATA_DIR / "storage"      # original client files (local only)
OUTBOX_DIR = DATA_DIR / "outbox"        # simulated sent emails
DEMO_DIR = DATA_DIR / "demo"            # fictitious demo data
INBOX_DIR = DEMO_DIR / "inbox"
VAULT_PATH = DATA_DIR / "vault.enc"     # encrypted token map
VAULT_KEY_PATH = DATA_DIR / ".vault_key"

for _d in (DATA_DIR, STORAGE_DIR, OUTBOX_DIR, DEMO_DIR, INBOX_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---- LLM -------------------------------------------------------------------
# LLM_PROVIDER = "offline" (rule-based, no data leaves the laptop)
#              | "openai"  (any OpenAI-compatible API: OpenAI, Groq, Mistral, or Ollama local)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "offline").lower()
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "") or None   # e.g. http://localhost:11434/v1 for Ollama
LLM_MODEL = os.getenv("LLM_MODEL", "gpt-4o-mini")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.1"))

# ---- Firm settings (defaults; editable in the Paramètres screen) ------------
DEFAULT_SETTINGS = {
    # Tunisian VAT rates and FODEC: TO CONFIRM with an accountant before a real pilot.
    "vat_rates": [19, 13, 7],
    "fodec_rate": 1,
    "amount_tolerance": "0.010",          # TND, 3 decimals (millimes)
    "min_text_chars": 40,                 # below this a page is considered unreadable
    "max_reminders": 3,
    "horizon_months": 24,
    "discount_rate": 0.12,
    "corporate_tax_rate": 0.15,           # TO CONFIRM
    "employer_social_rate": 0.1657,       # TO CONFIRM
    "simulated_today": "",                # demo mode: lets us jump to "month 3"
    "required_docs": {
        "creation_file": ["devis", "bail", "releve_bancaire"],
        "monthly_documents": ["releve_bancaire"],
        "invoice_batch": ["facture"],
    },
    "journal_accounts": {"achats": "607", "tva": "4366", "timbre": "66", "fournisseurs": "401",     # à confirmer
                         "ventes": "707", "tva_collectee": "4367", "timbre_collecte": "4368", "clients": "411",
                         "banque": "532", "attente": "471"},
    "csv_columns": [
        ["Date", "date"], ["Journal", "journal"], ["N° pièce", "doc_number"],
        ["Fournisseur", "supplier"], ["Matricule fiscal", "supplier_tax_id"],
        ["HT 19%", "ht_19"], ["TVA 19%", "vat_19"], ["HT 13%", "ht_13"], ["TVA 13%", "vat_13"],
        ["HT 7%", "ht_7"], ["TVA 7%", "vat_7"], ["FODEC", "fodec"], ["Timbre", "timbre"],
        ["TTC", "total_ttc"], ["Statut", "status"],
    ],
    "rules_meta": [
        {"Règle": "Taux de TVA autorisés (19 / 13 / 7 %)", "Utilisée pour": "Contrôle des factures",
         "Source": "Valeurs de démonstration", "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "FODEC 1 % (base de TVA : HT ou HT + FODEC, les deux acceptées)", "Utilisée pour": "Contrôle des factures",
         "Source": "Valeur de démonstration", "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Droit de timbre : présence contrôlée (montant de démo 1 TND)", "Utilisée pour": "Contrôle des factures",
         "Source": "Valeur de démonstration", "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Mentions obligatoires : fournisseur, matricule fiscal, numéro, date, total TTC",
         "Utilisée pour": "Contrôle des factures", "Source": "Hypothèse de l'équipe", "Date": "2026-12",
         "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Format du matricule fiscal (7 chiffres + lettre, /X/X/000)", "Utilisée pour": "Masquage, doublons",
         "Source": "Hypothèse de l'équipe", "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Taux d'amortissement (constructions 2–5 %, informatique 33,33 %, mobilier 20 %, industriel 12,5–15 %, transport 20 %)",
         "Utilisée pour": "Prévisionnel", "Source": "Cours « Lean Business et Faisabilité Financière » (code IRPP/IS)",
         "Date": "2026-11", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Frais de constitution (enregistrement 300 TND, RNE 50 TND, CNSS 10 TND, honoraires)",
         "Utilisée pour": "Prévisionnel", "Source": "Cours « Lean Business et Faisabilité Financière »",
         "Date": "2026-11", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Impôt sur les sociétés 15 %", "Utilisée pour": "Prévisionnel", "Source": "Valeur de démonstration",
         "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Charges patronales 16,57 %", "Utilisée pour": "Prévisionnel", "Source": "Valeur de démonstration",
         "Date": "2026-12", "Statut": "À confirmer", "Confirmé par": ""},
        {"Règle": "Incitations et financements (Startup Act, loi 2016-71, BFPME, Flywheel, prêts d'honneur)",
         "Utilisée pour": "Prévisionnel", "Source": "Cours « Lean Business… » + startup.gov.tn", "Date": "2026-11",
         "Statut": "À confirmer", "Confirmé par": ""},
    ],
    "firm_name": "Cabinet Démo Expertise Comptable",
    "firm_signature": "Le cabinet — Cabinet Démo Expertise Comptable, Monastir",
}

PROMPT_VERSIONS = {
    "classify_request": "classify_request_v1",
    "extract_document": "extract_document_v2",
    "choose_next_action": "choose_next_action_v1",
    "draft_email": "draft_email_v1",
}


def today_from(settings: dict) -> date:
    """Real date, or the simulated date used in demo mode."""
    sim = (settings or {}).get("simulated_today") or ""
    if sim:
        try:
            return date.fromisoformat(sim)
        except ValueError:
            pass
    return date.today()
