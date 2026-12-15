"""Optional LLM assistance for unresolved migration items. Deterministic migration never depends on this.

Explicit user action only: the selected snippet is sent to the Anthropic API. Output is labelled AI-GENERATED and
must be reviewed and validated through compilation before use."""
from __future__ import annotations

import httpx

from ..database import db
from ..utils import secrets as sec

DEFAULT_MODEL = "claude-sonnet-5-5"


def configured() -> bool:
    return bool(db.get_setting("ai_api_key_enc"))


def suggest(snippet: str, api: str, explanation: str, profile_board: str) -> dict:
    key = sec.decrypt(db.get_setting("ai_api_key_enc"))
    if not key:
        raise PermissionError("AI assistance is not configured (Settings > AI assistance). The deterministic migration works without it.")
    model = db.get_setting("ai_model", DEFAULT_MODEL)
    prompt = (f"You are helping port embedded C/C++ to QNX Neutrino 8.0 (POSIX, native QNX APIs). Target board: {profile_board}.\n"
              f"Unresolved construct: {api}\nWhy it is unresolved: {explanation}\n\nSource snippet:\n```c\n{snippet}\n```\n"
              "Propose a replacement. Do not invent hardware drivers; if a driver is required say so and show the HAL call you would use. Keep it short.")
    r = httpx.post("https://api.anthropic.com/v1/messages", timeout=60,
                   headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                   json={"model": model, "max_tokens": 800, "messages": [{"role": "user", "content": prompt}]})
    if r.status_code != 200:
        raise RuntimeError(f"AI API returned HTTP {r.status_code}: {r.text[:200]}")
    text = "".join(b.get("text", "") for b in r.json().get("content", []))
    return {"label": "AI-GENERATED - not reviewed or validated. Compile and test before use.", "model": model, "suggestion": text}
