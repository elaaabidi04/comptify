"""The only door to the LLM. Every call: privacy gate -> record masked payload -> call -> schema validation.

Offline provider runs the rule-based versions locally. If the API fails or returns invalid output,
the rule-based version is used and the fallback is logged (the agent never guesses).
"""
from __future__ import annotations

import json

from pydantic import ValidationError

from ai import offline, prompts
from ai.schemas import Classification, EmailDraft, ExtractedDoc, NextAction
from core import audit, config, db
from privacy import gate

_client = None


def _openai_client():
    global _client
    if _client is None:
        from openai import OpenAI
        _client = OpenAI(api_key=config.LLM_API_KEY or "not-needed", base_url=config.LLM_BASE_URL)
    return _client


def provider_label() -> str:
    if config.LLM_PROVIDER == "openai":
        where = config.LLM_BASE_URL or "api.openai.com"
        local = "local" if (config.LLM_BASE_URL or "").startswith(("http://localhost", "http://127.0.0.1")) else "externe"
        return f"{config.LLM_MODEL} via {where} ({local})"
    return "Mode hors ligne (règles locales, aucune donnée ne sort de l'ordinateur)"


def _record(file_id, task, payload, response, gate_result):
    db.ex("INSERT INTO llm_calls(file_id, task, provider, prompt_version, payload_masked, response, gate_result, created_at)"
          " VALUES (?,?,?,?,?,?,?,?)",
          (file_id, task, config.LLM_PROVIDER, config.PROMPT_VERSIONS.get(task, task),
           json.dumps(payload, ensure_ascii=False), json.dumps(response, ensure_ascii=False)[:20000],
           json.dumps(gate_result, ensure_ascii=False), db.now()))


def _parse_json(text: str) -> dict:
    """Accept plain JSON, JSON in ```code fences```, or JSON after a <think>...</think> block (reasoning models)."""
    import re
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


_json_mode_ok = True


def _chat(user_prompt: str) -> dict:
    """OpenAI-compatible call (OpenAI, NVIDIA NIM, Groq, Ollama...). Falls back to plain mode if JSON mode is refused."""
    global _json_mode_ok
    system = prompts.SYSTEM + (" /no_think" if "nemotron" in config.LLM_MODEL.lower() else "")
    kwargs = dict(model=config.LLM_MODEL, temperature=config.LLM_TEMPERATURE, max_tokens=2048, timeout=60,
                  messages=[{"role": "system", "content": system}, {"role": "user", "content": user_prompt}])
    if _json_mode_ok:
        try:
            resp = _openai_client().chat.completions.create(response_format={"type": "json_object"}, **kwargs)
            return _parse_json(resp.choices[0].message.content)
        except Exception as e:  # some providers/models do not support JSON mode
            if "response_format" not in str(e) and "json" not in str(e).lower() and "400" not in str(e):
                raise
            _json_mode_ok = False
    resp = _openai_client().chat.completions.create(**kwargs)
    return _parse_json(resp.choices[0].message.content)


def _run(task: str, file_id, payload: dict, build_prompt, offline_fn, schema):
    # 1. privacy gate (fails closed: no call at all)
    try:
        gate_result = gate.check(task, payload)
    except gate.PrivacyViolation as e:
        _record(file_id, task, {"blocked": True}, {}, {"ok": False, "reason": str(e)})
        audit.log("privacy_gate", task, f"BLOQUÉ: {e}", file_id=file_id)
        raise
    # 2. call
    used = config.LLM_PROVIDER
    raw = None
    if config.LLM_PROVIDER == "openai":
        try:
            raw = _chat(build_prompt(payload))
            result = schema.model_validate(raw).model_dump()
        except (ValidationError, json.JSONDecodeError) as e:
            audit.log("llm", task, f"Sortie invalide, repli sur les règles locales: {type(e).__name__}", file_id=file_id,
                      model=config.LLM_MODEL, prompt_version=config.PROMPT_VERSIONS.get(task, ""))
            result, used = schema.model_validate(offline_fn(payload)).model_dump(), "offline_fallback"
        except Exception as e:  # network, auth, timeout
            audit.log("llm", task, f"API indisponible, repli sur les règles locales: {type(e).__name__}", file_id=file_id)
            result, used = schema.model_validate(offline_fn(payload)).model_dump(), "offline_fallback"
    else:
        result = schema.model_validate(offline_fn(payload)).model_dump()
    _record(file_id, task, payload, {"provider": used, "result": result}, gate_result)
    return result, used


# ---- Tasks ------------------------------------------------------------------------------

def classify_request(file_id, email_masked: str, attachments_masked: list[str], language: str) -> tuple[dict, str]:
    payload = {"email_masked": email_masked, "attachment_names_masked": attachments_masked, "language": language}
    return _run("classify_request", file_id, payload,
                lambda p: prompts.CLASSIFY_REQUEST_V1.format(email=p["email_masked"], attachments=p["attachment_names_masked"]),
                lambda p: offline.classify(p["email_masked"], p["attachment_names_masked"]),
                Classification)


def extract_document(file_id, document_masked: str, language: str, expected_type: str | None) -> tuple[dict, str]:
    payload = {"document_masked": document_masked, "language": language, "expected_type": expected_type or "inconnu"}
    return _run("extract_document", file_id, payload,
                lambda p: prompts.EXTRACT_DOCUMENT_V2.format(document=p["document_masked"], expected_type=p["expected_type"]),
                lambda p: offline.extract(p["document_masked"], None),
                ExtractedDoc)


def choose_next_action(file_id, state: dict, allowed: list[str]) -> tuple[dict, str]:
    payload = {"state": state, "allowed_actions": allowed}
    return _run("choose_next_action", file_id, payload,
                lambda p: prompts.CHOOSE_NEXT_ACTION_V1.format(state=json.dumps(p["state"], ensure_ascii=False),
                                                              allowed=p["allowed_actions"]),
                lambda p: offline.choose_next_action(p["state"], p["allowed_actions"]),
                NextAction)


def draft_email(file_id, purpose: str, items: list[str], language: str, client_token: str, facts: dict) -> tuple[dict, str]:
    payload = {"purpose": purpose, "items": items, "language": language, "client_token": client_token, "facts": facts}
    return _run("draft_email", file_id, payload,
                lambda p: prompts.DRAFT_EMAIL_V1.format(purpose=prompts.PURPOSES.get(p["purpose"], p["purpose"]), language=p["language"], client=p["client_token"],
                                                       items=p["items"], facts=json.dumps(p["facts"], ensure_ascii=False)),
                lambda p: offline.draft_email(p["purpose"], p["items"], p["language"], p["client_token"], p["facts"]),
                EmailDraft)
