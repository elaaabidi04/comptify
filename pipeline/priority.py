"""Inbox priority: a transparent score, every point explained to the accountant.

Criteria (points):
  1. Legal deadline  — VAT / monthly bookkeeping: the monthly tax return is due on the 20th (e-filing companies).
                       ≤ 5 days left: +35 · ≤ 10 days: +20 · otherwise +5
  2. Urgency stated  — "urgent", "au plus vite", "demain", "عاجل", a date mentioned in the e-mail…   +25
  3. Money at stake  — bank loan / BFPME / investor file                                            +15
  4. Blocked file    — the client answers a request: the file can move again                          +15
  5. Waiting time    — received > 48 h: +15 · > 24 h: +8
  6. Risk            — a startup client already in follow-up (cash alerts)                            +10
  7. Simple question — no attachment, only a question                                               −10
Bands: ≥ 50 high · 25–49 medium · < 25 low.
"""
from __future__ import annotations

import re
from datetime import date, datetime

from ai import offline
from core import config, db

URGENT = r"urgent|au plus vite|rapidement|dès que possible|asap|demain|aujourd'hui|avant le|délai|عاجل|في أقرب وقت|بسرعة|غدوة|غدا|قبل"
MONEY = r"prêt|bfpme|investisseur|financement|crédit bancaire|قرض|تمويل"


def _deadline(today: date) -> date:
    """Next monthly tax return deadline (20th, e-filing companies)."""
    if today.day <= 20:
        return today.replace(day=20)
    return (today.replace(day=1).replace(month=today.month % 12 + 1, year=today.year + (today.month == 12))).replace(day=20)


def score(email: dict) -> dict:
    body = (email.get("subject", "") + "\n" + email.get("body", ""))
    low = body.lower()
    today = config.today_from(db.get_settings())
    rtype = offline.classify(body, email.get("attachments", [])).get("request_type")
    pts, why = 0, []
    if rtype in ("invoice_batch", "monthly_documents") or re.search(r"déclaration de tva|\btva\b|التصريح", low):
        dl = _deadline(today)
        left = (dl - today).days
        p = 35 if left <= 5 else 20 if left <= 10 else 5
        pts += p
        why.append(f"Échéance fiscale : déclaration mensuelle le {dl.strftime('%d/%m')} (J-{left}) · +{p}")
    if re.search(URGENT, low):
        pts += 25
        m = re.search(URGENT, low)
        why.append(f"Urgence exprimée par le client (« {m.group(0)} ») · +25")
    if re.search(MONEY, low):
        pts += 15
        why.append("Financement en jeu (prêt, banque, investisseur) · +15")
    client = db.q1("SELECT * FROM clients WHERE email = ?", (email.get("from", ""),))
    if client and db.q1("SELECT id FROM files WHERE client_id = ? AND status = 'EN_ATTENTE_DOCUMENTS'", (client["id"],)):
        pts += 15
        why.append("Réponse à une demande en cours : le dossier peut avancer · +15")
    try:
        received = datetime.fromisoformat(email.get("received_at", "")[:19])
        hours = (datetime.combine(today, datetime.now().time()) - received).total_seconds() / 3600
    except ValueError:
        hours = 0
    if hours > 48:
        pts += 15
        why.append(f"En attente depuis {int(hours // 24)} jours · +15")
    elif hours > 24:
        pts += 8
        why.append("En attente depuis plus de 24 h · +8")
    if client and client["kind"] == "startup" and db.q1("SELECT id FROM forecasts WHERE client_id = ?", (client["id"],)):
        pts += 10
        why.append("Startup en suivi : un écart de trésorerie se traite vite · +10")
    if rtype == "question" and not email.get("attachments"):
        pts -= 10
        why.append("Simple question sans pièce jointe · −10")
    level = "haute" if pts >= 50 else "moyenne" if pts >= 25 else "basse"
    return {"score": pts, "level": level, "reasons": why or ["Aucun critère d'urgence"], "rank": {"haute": 1, "moyenne": 2, "basse": 3}[level]}
