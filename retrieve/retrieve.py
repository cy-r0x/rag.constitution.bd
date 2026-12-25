#!/usr/bin/env python3
"""Paraphrase a question, retrieve constitution children, and answer from the hits."""

from __future__ import annotations

import argparse
import json
import os
import re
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
RRF_K = 60
JSON_RE = re.compile(r"\{.*\}", re.DOTALL)


def require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise SystemExit(f"missing {name} in .env")
    return value


def connect() -> psycopg.Connection:
    conn = psycopg.connect(require_env("DATABASE_URL"), connect_timeout=20)
    register_vector(conn)
    return conn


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
        "options": {"temperature": 0.2},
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


def unique_keep_order(items: list[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for item in items:
        text = " ".join(item.split()).strip()
        key = text.casefold()
        if not text or key in seen:
            continue
        seen.add(key)
        unique.append(text)
    return unique


def parse_paraphrases(raw: str) -> list[str]:
    match = JSON_RE.search(raw)
    if match:
        try:
            payload = json.loads(match.group(0))
        except json.JSONDecodeError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("paraphrases"), list):
            return [str(item) for item in payload["paraphrases"]]
        if isinstance(payload, list):
            return [str(item) for item in payload]
    lines = []
    for line in raw.splitlines():
        cleaned = re.sub(r"^[\s\-\*\d\.\)\(]+", "", line).strip().strip('"')
        if cleaned:
            lines.append(cleaned)
    return lines


def usable_paraphrase(text: str) -> bool:
    if len(text) < 3 or len(text) > 160:
        return False
    lowered = text.casefold()
    blocked = ("{", "}", "paraphrases", "u.s.", "first amendment", "united states")
    return not any(token in lowered for token in blocked)


def paraphrase_query(query: str, count: int) -> list[str]:
    raw = ollama_chat(
        [
            {
                "role": "system",
                "content": (
                    "Extract short search phrases for the Constitution of Bangladesh.\n"
                    "Map the question to legal terms such as rights, duties, offices, and procedures.\n"
                    "Write one phrase per line. No numbering. No JSON. No explanation. Do not answer the question."
                ),
            },
            {
                "role": "user",
                "content": f"Question: {query}\nWrite {count} search phrases.",
            },
        ]
    )
    paraphrases = [item for item in parse_paraphrases(raw) if usable_paraphrase(item)]
    return unique_keep_order([query, *paraphrases])[: count + 1]


def embed_queries(queries: list[str]) -> list[np.ndarray]:
    model = load_model()
    vectors = []
    for vector in model.embed([f"{QUERY_PREFIX}{query}" for query in queries]):
        vectors.append(np.asarray(vector, dtype=np.float32))
    return vectors


def search_children(conn: psycopg.Connection, query_vec: np.ndarray, limit: int) -> list[dict[str, Any]]:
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
    with conn.cursor() as cur:
        cur.execute(sql, (query_vec, query_vec, limit))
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


def fuse_hits(ranked_lists: list[list[dict[str, Any]]], top_k: int) -> list[dict[str, Any]]:
    fused: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}
    for hits in ranked_lists:
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["chunk_id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (RRF_K + rank)
            if chunk_id not in fused:
                fused[chunk_id] = dict(hit)
    ordered = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)[:top_k]
    results = []
    for chunk_id in ordered:
        hit = fused[chunk_id]
        hit["score"] = scores[chunk_id]
        results.append(hit)
    return results


def retrieve(query: str, top_k: int, paraphrase: bool = True) -> tuple[list[str], list[dict[str, Any]]]:
    queries = paraphrase_query(query, int(require_env("PARAPHRASE_COUNT"))) if paraphrase else [query]
    candidate_k = max(top_k * 2, 8)
    vectors = embed_queries(queries)
    ranked_lists = []
    with connect() as conn:
        for vector in vectors:
            ranked_lists.append(search_children(conn, vector, candidate_k))
    return queries, fuse_hits(ranked_lists, top_k)


def answer_with_ollama(query: str, hits: list[dict[str, Any]]) -> str:
    context_parts = []
    seen_parents: set[str] = set()
    for index, hit in enumerate(hits[:3], start=1):
        context_parts.append(
            f"[{index}] {hit['citation']} | {hit['chunk_id']}\n{hit['text']}"
        )
        if hit["parent_id"] not in seen_parents:
            seen_parents.add(hit["parent_id"])
            context_parts.append(
                f"[parent {hit['parent_citation']}] {hit['parent_title']}\n{hit['parent_text']}"
            )
    return ollama_chat(
        [
            {
                "role": "system",
                "content": (
                    "You answer questions about the Constitution of Bangladesh.\n"
                    "The excerpts are ranked. Prefer the earliest excerpts that answer the question.\n"
                    "Use only the retrieved excerpts that answer the question.\n"
                    "Ignore excerpts about a different right, duty, or office.\n"
                    "Write plain paragraphs. Do not number the answer. Do not write labels such as Answer or Limitation.\n"
                    "First name the article and clause, then state the right or rule.\n"
                    "Then state every limit, proviso, or condition named in the excerpt. Do not drop any of them.\n"
                    "Then apply that rule to the question in one or two sentences.\n"
                    "End with: Source: <citation>, Constitution of Bangladesh.\n"
                    "Do not add rights, exceptions, or facts that are not in the excerpts.\n"
                    "If the excerpts do not contain the answer, say you cannot find it.\n"
                    "If the question is in Bengali, answer in Bengali. If the question is in English, answer in English.\n\n"
                    "Example:\n"
                    "Question: What is the capital of Bangladesh?\n"
                    "Article 5(1) states that the capital of the Republic is Dhaka.\n"
                    "Article 5(2) states that the boundaries of the capital shall be determined by law.\n"
                    "The capital of Bangladesh is Dhaka.\n"
                    "Source: Article 5, Constitution of Bangladesh."
                ),
            },
            {
                "role": "user",
                "content": f"Question:\n{query}\n\nRetrieved excerpts:\n\n" + "\n\n".join(context_parts),
            },
        ]
    )


def has_bengali(text: str) -> bool:
    return any("\u0980" <= char <= "\u09ff" for char in text)


def ensure_source(answer: str, hits: list[dict[str, Any]], query: str) -> str:
    citation = hits[0]["parent_citation"] or hits[0]["citation"]
    if has_bengali(query):
        cleaned = re.sub(r"\n?(Source:|উৎস:).*", "", answer).rstrip()
        return cleaned + f"\nউৎস: {citation}, বাংলাদেশের সংবিধান।"
    if "Source:" in answer:
        return answer
    return answer.rstrip() + f"\nSource: {citation}, Constitution of Bangladesh."


def print_hits(queries: list[str], hits: list[dict[str, Any]]) -> None:
    print("search queries:")
    for query in queries:
        print(f" - {query}")
    print()
    for index, hit in enumerate(hits, start=1):
        print(f"{index}. {hit['chunk_id']}  {hit['citation']}  score={hit['score']:.4f}")
        print(f"   child: {hit['text']}")
        print(f"   parent: {hit['parent_id']} | {hit['parent_citation']} | {hit['parent_title']}")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Retrieve constitution chunks from Neon pgvector")
    parser.add_argument("query", help="English or Bengali question")
    parser.add_argument("--top-k", type=int, default=int(require_env("RETRIEVE_TOP_K")))
    parser.add_argument("--answer", action="store_true", help="Answer with the local instruct model")
    parser.add_argument("--json", action="store_true", help="Print hits as JSON")
    parser.add_argument("--no-paraphrase", action="store_true", help="Search with the original query only")
    args = parser.parse_args()

    queries, hits = retrieve(args.query, args.top_k, paraphrase=not args.no_paraphrase)
    if not hits:
        raise SystemExit("no retrieval hits")
    if args.json:
        print(json.dumps({"queries": queries, "hits": hits}, ensure_ascii=False, indent=2))
    else:
        print_hits(queries, hits)
    if args.answer:
        answer = answer_with_ollama(args.query, hits)
        if has_bengali(args.query) and not has_bengali(answer):
            answer = answer_with_ollama(
                args.query + "\nAnswer in Bengali.",
                hits,
            )
        print(ensure_source(answer, hits, args.query))


if __name__ == "__main__":
    main()
