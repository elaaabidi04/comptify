@echo off
REM Hsebha - one-command launch on Windows
if not exist .venv (
    python -m venv .venv
)
call .venv\Scripts\activate
pip install -q -r requirements.txt
if not exist .env copy .env.example .env >nul
python scripts\generate_demo_data.py
streamlit run app.py --browser.gatherUsageStats false
