"""Encrypted credential storage (Fernet). The key lives in the user data dir with 0600 permissions.

Secrets are never returned by any API endpoint.
"""
from __future__ import annotations

import os

from cryptography.fernet import Fernet, InvalidToken

from ..config import SECRET_KEY_PATH, ensure_dirs


def _key() -> bytes:
    ensure_dirs()
    if SECRET_KEY_PATH.exists():
        return SECRET_KEY_PATH.read_bytes()
    k = Fernet.generate_key()
    fd = os.open(SECRET_KEY_PATH, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(k)
    return k


def encrypt(value: str) -> str:
    return Fernet(_key()).encrypt(value.encode()).decode()


def decrypt(token: str | None) -> str | None:
    if not token:
        return None
    try:
        return Fernet(_key()).decrypt(token.encode()).decode()
    except InvalidToken:
        return None
