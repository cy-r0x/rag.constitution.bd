#!/usr/bin/env python3
"""Flask chat client for the Constitution RAG pipeline."""

from __future__ import annotations

import json
import os
import signal
import sys
from pathlib import Path

from flask import Flask, Response, render_template, request, stream_with_context

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retrieve.answer import answer_messages, ensure_source
from retrieve.common import require_env
from retrieve.ollama import ollama_chat_stream
from retrieve.query import understand_query
from retrieve.retrieve import retrieve

REQUIRED_ENV = (
    "EMBEDDER_MODEL_NAME",
    "EMBEDDER_MODEL_DIM",
    "PASSAGE_PREFIX",
    "QUERY_PREFIX",
    "DATABASE_URL",
    "OLLAMA_HOST",
    "OLLAMA_MODEL",
    "RETRIEVE_TOP_K",
    "PARAPHRASE_COUNT",
    "RERANKER_MODEL_NAME",
)


def require_env_settings() -> None:
    missing = [name for name in REQUIRED_ENV if not (os.getenv(name) or "").strip()]
    if not missing:
        return
    message = "missing .env values: " + ", ".join(missing)
    print(message, file=sys.stderr)
    os.kill(os.getpid(), signal.SIGTERM)
    raise RuntimeError(message)


require_env_settings()

app = Flask(__name__)


def sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/chat")
def chat():
    payload = request.get_json(silent=True) or {}
    query = str(payload.get("query") or "").strip()
    if not query:
        return {"error": "query is required"}, 400

    def generate():
        try:
            yield sse("status", "Reading the question...")
            understood = understand_query(query)
            hits = []
            if understood["needs_retrieval"]:
                yield sse("status", "Searching the Constitution...")
                _, hits = retrieve(query, int(require_env("RETRIEVE_TOP_K")))
            yield sse("status", "Writing the answer...")
            answer = ""
            for token in ollama_chat_stream(
                answer_messages(query, hits, str(understood["intent"]))
            ):
                answer += token
                yield sse("token", token)
            if hits:
                answer = ensure_source(answer, hits, query)
            yield sse("done", answer)
        except SystemExit as exc:
            yield sse("error", str(exc))
        except Exception as exc:
            yield sse("error", str(exc))

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
