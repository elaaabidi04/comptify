#!/usr/bin/env bash
# Hsebha - one-command launch on macOS / Linux
set -e
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt
[ -f .env ] || cp .env.example .env
python scripts/generate_demo_data.py
streamlit run app.py --browser.gatherUsageStats false
