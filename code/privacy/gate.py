"""Privacy gate: last check before anything is sent to an external LLM. Fails closed."""
from __future__ import annotations

import json

from privacy import vault as vault_mod
from privacy.masker import detect

# Explicit allowlist of payload fields per task. Anything else is rejected.
ALLOWED_FIELDS = {
    "classify_request": {"email_masked", "attachment_names_masked", "language"},
    "extract_document": {"document_masked", "language", "expected_type"},
    "choose_next_action": {"state", "allowed_actions"},
    "draft_email": {"purpose", "items", "language", "client_token", "facts"},
    "categorize_bank_line": {"label_masked", "amount"},
}


class PrivacyViolation(Exception):
    pass


def check(task: str, payload: dict) -> dict:
    """Raises PrivacyViolation if the payload is not safe. Returns a small report (no content)."""
    allowed = ALLOWED_FIELDS.get(task)
    if allowed is None:
        raise PrivacyViolation(f"Tâche non autorisée: {task}")
    extra = set(payload) - allowed
    if extra:
        raise PrivacyViolation(f"Champs non autorisés: {sorted(extra)}")
    text = json.dumps(payload, ensure_ascii=False)
    if len(text) > 30000:
        raise PrivacyViolation("Payload trop volumineux")
    v = vault_mod.load()
    leftovers = [d["kind"] for d in detect(text, v)]
    if leftovers:
        raise PrivacyViolation(f"Données sensibles restantes: {sorted(set(leftovers))}")
    low = text.lower()
    for value in v.all_values():
        if len(value) >= 4 and value.lower() in low:
            raise PrivacyViolation("Une valeur réelle connue apparaît dans le payload")
    return {"ok": True, "fields": sorted(payload), "chars": len(text)}
