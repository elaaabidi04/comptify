"""Encrypted local token map (pseudonymization). Never sent to the LLM, never logged."""
from __future__ import annotations

import json
import os
import threading

from cryptography.fernet import Fernet

from core.config import VAULT_KEY_PATH, VAULT_PATH

_lock = threading.Lock()


def _key() -> bytes:
    env_key = os.getenv("VAULT_KEY")
    if env_key:
        return env_key.encode()
    if not VAULT_KEY_PATH.exists():
        VAULT_KEY_PATH.write_bytes(Fernet.generate_key())   # local only, git-ignored
    return VAULT_KEY_PATH.read_bytes().strip()


class Vault:
    def __init__(self):
        self.f = Fernet(_key())
        self.data = {"t2v": {}, "v2t": {}, "counters": {}, "known": []}
        if VAULT_PATH.exists():
            self.data = json.loads(self.f.decrypt(VAULT_PATH.read_bytes()))

    def save(self):
        VAULT_PATH.write_bytes(self.f.encrypt(json.dumps(self.data, ensure_ascii=False).encode()))

    def token_for(self, value: str, kind: str) -> str:
        key = f"{kind}|{value.strip().lower()}"
        if key in self.data["v2t"]:
            return self.data["v2t"][key]
        n = self.data["counters"].get(kind, 0) + 1
        self.data["counters"][kind] = n
        token = f"{kind}_{n:02d}"
        self.data["v2t"][key] = token
        self.data["t2v"][token] = value.strip()
        return token

    def value_of(self, token: str) -> str | None:
        return self.data["t2v"].get(token)

    def register_known(self, value: str, kind: str):
        value = (value or "").strip()
        if len(value) < 3:
            return
        entry = [value, kind]
        if entry not in self.data["known"]:
            self.data["known"].append(entry)

    def known(self) -> list[tuple[str, str]]:
        return [tuple(x) for x in self.data["known"]]

    def all_values(self) -> list[str]:
        return list(self.data["t2v"].values())


def load() -> Vault:
    with _lock:
        return Vault()


def reset():
    with _lock:
        if VAULT_PATH.exists():
            VAULT_PATH.unlink()
