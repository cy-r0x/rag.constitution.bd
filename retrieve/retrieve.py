#!/usr/bin/env python3
"""Retrieve constitution children from Neon pgvector and expand to parents."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from embedder.embed import QUERY_PREFIX, load_model  # noqa: E402

load_dotenv(ROOT / ".env")


def require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise SystemExit(f"missing {name} in .env")
    return value


def connect() -> psycopg.Connection:
    conn = psycopg.connect(require_env("DATABASE_URL"), connect_timeout=20)
    register_vector(conn)
    return conn


def embed_query(query: str) -> np.ndarray:
    model = load_model()
    vector = np.asarray(next(model.embed([f"{QUERY_PREFIX}{query}"])), dtype=np.float32)
    return vector


def retrieve(query: str, top_k: int) -> list[dict[str, Any]]:
    query_vec = embed_query(query)
    sql = """
        SELECT
          child.chunk_id,
          child.language,
          child.kind,
          child.citation,
          child.article_no,
          child.article_title,
          child.clause_no,
          child.term,
          child.text,
          parent.chunk_id,
          parent.citation,
          parent.article_title,
          parent.text,
          1 - (child.embedding <=> %s) AS score
        FROM chunks child
        JOIN chunks parent ON parent.chunk_id = child.parent_id
        WHERE child.role = 'child' AND child.embedding IS NOT NULL
        ORDER BY child.embedding <=> %s
        LIMIT %s
    """
    hits: list[dict[str, Any]] = []
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (query_vec, query_vec, top_k))
            for row in cur.fetchall():
                hits.append(
                    {
                        "chunk_id": row[0],
                        "language": row[1],
                        "kind": row[2],
                        "citation": row[3],
                        "article_no": row[4],
                        "article_title": row[5],
                        "clause_no": row[6],
                        "term": row[7],
                        "text": row[8],
                        "parent_id": row[9],
                        "parent_citation": row[10],
                        "parent_title": row[11],
                        "parent_text": row[12],
                        "score": float(row[13]),
                    }
                )
    return hits


def require_instruct_model(model_name: str) -> None:
    if "instruct" not in model_name.lower():
        raise SystemExit(f"OLLAMA_MODEL must be an instruct model, got {model_name}")


def answer_with_ollama(query: str, hits: list[dict[str, Any]]) -> str:
    model_name = require_env("OLLAMA_MODEL")
    require_instruct_model(model_name)
    host = require_env("OLLAMA_HOST").rstrip("/")
    context_parts = []
    seen_parents: set[str] = set()
    for index, hit in enumerate(hits, start=1):
        context_parts.append(
            f"[{index}] {hit['citation']} | {hit['chunk_id']}\n{hit['text']}"
        )
        if hit["parent_id"] not in seen_parents:
            seen_parents.add(hit["parent_id"])
            context_parts.append(
                f"[parent {hit['parent_citation']}] {hit['parent_title']}\n{hit['parent_text']}"
            )
    payload = {
        "model": model_name,
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You answer questions about the Constitution of Bangladesh. "
                    "Use only the retrieved excerpts. Cite the article or preamble. "
                    "If the excerpts do not contain the answer, say you cannot find it. "
                    "Reply in the same language as the question."
                ),
            },
            {
                "role": "user",
                "content": f"Question:\n{query}\n\nRetrieved excerpts:\n\n" + "\n\n".join(context_parts),
            },
        ],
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


def print_hits(hits: list[dict[str, Any]]) -> None:
    for index, hit in enumerate(hits, start=1):
        print(f"{index}. {hit['chunk_id']}  {hit['citation']}  score={hit['score']:.3f}")
        print(f"   child: {hit['text']}")
        print(f"   parent: {hit['parent_id']} | {hit['parent_citation']} | {hit['parent_title']}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrieve constitution chunks from Neon pgvector")
    parser.add_argument("query", help="English or Bengali question")
    parser.add_argument("--top-k", type=int, default=int(require_env("RETRIEVE_TOP_K")))
    parser.add_argument("--answer", action="store_true", help="Answer with the local instruct model")
    parser.add_argument("--json", action="store_true", help="Print hits as JSON")
    args = parser.parse_args()

    hits = retrieve(args.query, args.top_k)
    if not hits:
        raise SystemExit("no retrieval hits")
    if args.json:
        print(json.dumps(hits, ensure_ascii=False, indent=2))
    else:
        print_hits(hits)
    if args.answer:
        print(answer_with_ollama(args.query, hits))


if __name__ == "__main__":
    main()
