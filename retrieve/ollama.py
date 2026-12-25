"""Call the local Ollama instruct model."""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from retrieve.common import require_env


def require_instruct_model(model_name: str) -> None:
    if "instruct" not in model_name.lower():
        raise SystemExit(f"OLLAMA_MODEL must be an instruct model, got {model_name}")


def ollama_chat(messages: list[dict[str, str]]) -> str:
    model_name = require_env("OLLAMA_MODEL")
    require_instruct_model(model_name)
    host = require_env("OLLAMA_HOST").rstrip("/")
    payload = {
        "model": model_name,
        "stream": False,
        "messages": messages,
        "options": {"temperature": 0},
    }
    request = urllib.request.Request(
        f"{host}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise SystemExit(f"ollama request failed: {exc}") from exc
    return (body.get("message") or {}).get("content") or ""


def ollama_chat_stream(messages: list[dict[str, str]]):
    model_name = require_env("OLLAMA_MODEL")
    require_instruct_model(model_name)
    host = require_env("OLLAMA_HOST").rstrip("/")
    payload = {
        "model": model_name,
        "stream": True,
        "messages": messages,
        "options": {"temperature": 0},
    }
    request = urllib.request.Request(
        f"{host}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                content = (chunk.get("message") or {}).get("content") or ""
                if content:
                    yield content
    except urllib.error.URLError as exc:
        raise SystemExit(f"ollama request failed: {exc}") from exc
