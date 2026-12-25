#!/usr/bin/env python3
"""Decompose cases, hybrid-search constitution children, rerank, and answer from the hits."""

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
from fastembed.rerank.cross_encoder import TextCrossEncoder  # noqa: E402

load_dotenv(ROOT / ".env")
RRF_K = 60
JSON_RE = re.compile(r"\{.*\}", re.DOTALL)
TOKEN_RE = re.compile(r"[A-Za-z0-9]+|[\u0980-\u09FF]+")
STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "for", "with", "by",
    "is", "are", "was", "were", "be", "been", "this", "that", "these", "those",
    "it", "its", "as", "at", "from", "using", "says", "said", "handle", "case",
    "constitution", "bangladesh", "article", "articles", "government", "law",
    "laws", "person", "state", "part", "right", "rights", "violated", "violation",
    "what", "where", "who", "when", "why", "how", "can", "could", "should",
    "does", "did", "do", "বাংলাদেশের", "বাংলাদেশ", "কোথায়", "কোথায়", "কি", "কী",
    "কোন", "এবং", "করে", "করেছে", "করেছেন", "একজন", "একটি", "সম্পর্কে",
    "দিয়েছে", "দিয়েছে", "they", "them", "their", "no", "তার", "তারা",
}
MIN_CHILD_CHARS = 24
MIN_RERANK_SCORE = -8.0
META_SENTENCE_RE = re.compile(
    r"handle this case|violated the constitution|using the constitution|"
    r"এই মামলা|সংবিধান লঙ্ঘন",
    re.IGNORECASE,
)
HIT_SQL = """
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
          parent.text
"""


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


def content_tokens(text: str) -> set[str]:
    return {
        token.casefold()
        for token in TOKEN_RE.findall(text)
        if token.casefold() not in STOPWORDS and len(token) >= 3
    }


def overlaps_query(query: str, phrase: str) -> bool:
    query_tokens = content_tokens(query)
    phrase_tokens = content_tokens(phrase)
    if not query_tokens or query_tokens & phrase_tokens:
        return True
    return any(
        left.startswith(right) or right.startswith(left)
        for left in query_tokens
        for right in phrase_tokens
    )


def usable_paraphrase(text: str) -> bool:
    if len(text) < 3 or len(text) > 160:
        return False
    lowered = text.casefold()
    blocked = ("{", "}", "paraphrases", "u.s.", "first amendment", "united states")
    if lowered.startswith(("yes,", "no,", "yes ", "no ")):
        return False
    return not any(token in lowered for token in blocked)


def content_sentences(query: str) -> list[str]:
    sentences = []
    for part in re.split(r"(?<=[.!?।])\s+", query):
        text = part.strip()
        if len(text) < 20 or META_SENTENCE_RE.search(text):
            continue
        sentences.append(text)
    return unique_keep_order(sentences)


def looks_like_case(query: str) -> bool:
    return len(content_sentences(query)) >= 2


def llm_case_phrases(query: str, limit: int) -> list[str]:
    raw = ollama_chat(
        [
            {
                "role": "system",
                "content": (
                    "Read a case about the Constitution of Bangladesh.\n"
                    "Write short search phrases for the legal issues raised by the facts.\n"
                    "One phrase per line. Use only the given facts. "
                    "No numbering. No explanation. Do not answer the case."
                ),
            },
            {
                "role": "user",
                "content": f"Case:\n{query}\nWrite {limit} search phrases.",
            },
        ]
    )
    phrases = []
    for item in parse_paraphrases(raw):
        if not usable_paraphrase(item):
            continue
        if has_bengali(item) != has_bengali(query):
            continue
        phrases.append(item)
    return unique_keep_order(phrases)[:limit]


def decompose_case(query: str) -> list[str]:
    sentences = content_sentences(query)
    if len(sentences) < 2:
        return [query]
    phrases = llm_case_phrases(query, max(len(sentences), 2))
    return unique_keep_order([*sentences, *phrases])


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
    paraphrases = [
        item
        for item in parse_paraphrases(raw)
        if usable_paraphrase(item)
        and has_bengali(item) == has_bengali(query)
        and overlaps_query(query, item)
    ]
    return unique_keep_order([query, *paraphrases])[: count + 1]


_RERANKER: TextCrossEncoder | None = None


def load_reranker() -> TextCrossEncoder:
    global _RERANKER
    if _RERANKER is None:
        _RERANKER = TextCrossEncoder(model_name=require_env("RERANKER_MODEL_NAME"))
    return _RERANKER


def rerank_document(hit: dict[str, Any]) -> str:
    parts = [
        hit.get("citation") or "",
        hit.get("article_title") or "",
        hit.get("text") or "",
    ]
    return " ".join(part for part in parts if part)


def rerank_hits(
    query: str,
    hits: list[dict[str, Any]],
    top_k: int,
) -> list[dict[str, Any]]:
    if not hits:
        return []
    scores = list(load_reranker().rerank(query, [rerank_document(hit) for hit in hits]))
    ranked = sorted(zip(scores, hits), key=lambda item: item[0], reverse=True)
    results = []
    for score, hit in ranked:
        if float(score) < MIN_RERANK_SCORE:
            continue
        item = dict(hit)
        item["score"] = float(score)
        results.append(item)
        if len(results) >= top_k:
            break
    return results


def embed_queries(queries: list[str]) -> list[np.ndarray]:
    model = load_model()
    vectors = []
    for vector in model.embed([f"{QUERY_PREFIX}{query}" for query in queries]):
        vectors.append(np.asarray(vector, dtype=np.float32))
    return vectors


def hit_from_row(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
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


def ensure_search_index(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_vector tsvector")
        cur.execute(
            """
            UPDATE chunks
            SET search_vector = CASE
              WHEN language = 'en' THEN to_tsvector(
                'english',
                concat_ws(' ', citation, article_title, term, text)
              )
              ELSE to_tsvector(
                'simple',
                concat_ws(' ', citation, article_title, term, text)
              )
            END
            WHERE search_vector IS NULL
            """
        )
        cur.execute(
            """
            CREATE INDEX IF NOT EXISTS chunks_search_vector_idx
            ON chunks USING gin (search_vector)
            """
        )
    conn.commit()


def keyword_tsquery(text: str) -> str | None:
    tokens = []
    seen: set[str] = set()
    for token in TOKEN_RE.findall(text):
        key = token.casefold()
        if key in STOPWORDS or len(token) < 2 or key in seen:
            continue
        seen.add(key)
        tokens.append(token)
        if len(tokens) >= 24:
            break
    if not tokens:
        return None
    return " | ".join(f"{token}:*" for token in tokens[:24])


def query_language(query: str) -> str:
    return "bn" if has_bengali(query) else "en"


def search_children(
    conn: psycopg.Connection,
    query_vec: np.ndarray,
    limit: int,
    language: str,
) -> list[dict[str, Any]]:
    sql = f"""
        SELECT
          {HIT_SQL},
          1 - (child.embedding <=> %s) AS score
        FROM chunks child
        JOIN chunks parent ON parent.chunk_id = child.parent_id
        WHERE child.role = 'child'
          AND child.embedding IS NOT NULL
          AND child.language = %s
          AND child.is_omitted = FALSE
          AND char_length(child.text) >= {MIN_CHILD_CHARS}
        ORDER BY child.embedding <=> %s
        LIMIT %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (query_vec, language, query_vec, limit))
        return [hit_from_row(row) for row in cur.fetchall()]


def search_keywords(
    conn: psycopg.Connection,
    query: str,
    limit: int,
    language: str,
) -> list[dict[str, Any]]:
    if len(query) > 240:
        return []
    tsquery = keyword_tsquery(query)
    if tsquery is None:
        return []
    config = "simple" if has_bengali(query) else "english"
    sql = f"""
        SELECT
          {HIT_SQL},
          ts_rank(child.search_vector, to_tsquery(%s, %s)) AS score
        FROM chunks child
        JOIN chunks parent ON parent.chunk_id = child.parent_id
        WHERE child.role = 'child'
          AND child.language = %s
          AND child.search_vector @@ to_tsquery(%s, %s)
          AND child.is_omitted = FALSE
          AND char_length(child.text) >= {MIN_CHILD_CHARS}
        ORDER BY score DESC, child.chunk_id
        LIMIT %s
    """
    with conn.cursor() as cur:
        cur.execute(sql, (config, tsquery, language, config, tsquery, limit))
        return [hit_from_row(row) for row in cur.fetchall()]


def fuse_hits(
    ranked_lists: list[list[dict[str, Any]]],
    top_k: int,
    weights: list[float] | None = None,
) -> list[dict[str, Any]]:
    fused: dict[str, dict[str, Any]] = {}
    scores: dict[str, float] = {}
    for index, hits in enumerate(ranked_lists):
        weight = 1.0 if weights is None else weights[index]
        for rank, hit in enumerate(hits, start=1):
            chunk_id = hit["chunk_id"]
            scores[chunk_id] = scores.get(chunk_id, 0.0) + weight / (RRF_K + rank)
            if chunk_id not in fused:
                fused[chunk_id] = dict(hit)
    ordered = sorted(scores, key=lambda chunk_id: scores[chunk_id], reverse=True)[:top_k]
    results = []
    for chunk_id in ordered:
        hit = fused[chunk_id]
        hit["score"] = scores[chunk_id]
        results.append(hit)
    return results


def hybrid_search(
    conn: psycopg.Connection,
    query_text: str,
    query_vec: np.ndarray,
    language: str,
    limit: int,
) -> list[dict[str, Any]]:
    dense_hits = search_children(conn, query_vec, limit, language)
    keyword_hits = search_keywords(conn, query_text, limit, language)
    return fuse_hits([dense_hits, keyword_hits], limit, weights=[1.0, 0.5])


def unique_article_hits(hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    unique: list[dict[str, Any]] = []
    for hit in hits:
        key = str(hit.get("article_no") or hit["chunk_id"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(hit)
    return unique


def merge_issue_hits(
    ranked_lists: list[list[dict[str, Any]]],
    top_k: int,
) -> list[dict[str, Any]]:
    issue_lists = [unique_article_hits(hits) for hits in ranked_lists]
    merged: list[dict[str, Any]] = []
    seen_chunks: set[str] = set()
    seen_articles: set[str] = set()
    max_len = max((len(hits) for hits in issue_lists), default=0)
    for rank in range(max_len):
        for hits in issue_lists:
            if rank >= len(hits):
                continue
            hit = hits[rank]
            article = str(hit.get("article_no") or hit["chunk_id"])
            if hit["chunk_id"] in seen_chunks or article in seen_articles:
                continue
            seen_chunks.add(hit["chunk_id"])
            seen_articles.add(article)
            merged.append(dict(hit))
            if len(merged) >= top_k:
                return merged
    return merged


def retrieve(
    query: str,
    top_k: int,
    paraphrase: bool = True,
    decompose: bool = True,
    rerank: bool = True,
) -> tuple[list[str], list[dict[str, Any]]]:
    language = query_language(query)
    case_issues = decompose_case(query) if decompose and looks_like_case(query) else []
    if case_issues:
        queries = case_issues
        result_k = max(top_k, 8)
        candidate_k = max(result_k * 2, 16)
        vectors = embed_queries(queries)
        with connect() as conn:
            ensure_search_index(conn)
            issue_lists = [
                hybrid_search(conn, query_text, vector, language, candidate_k)
                for query_text, vector in zip(queries, vectors)
            ]
        if rerank:
            issue_lists = [
                rerank_hits(query_text, hits, candidate_k)
                for query_text, hits in zip(queries, issue_lists)
            ]
            if not any(issue_lists):
                return queries, []
        return queries, merge_issue_hits(issue_lists, result_k)

    queries = [query]
    if paraphrase:
        queries = paraphrase_query(query, int(require_env("PARAPHRASE_COUNT")))
    candidate_k = max(top_k * 4, 16)
    vectors = embed_queries(queries)
    ranked_lists = []
    with connect() as conn:
        ensure_search_index(conn)
        for query_text, vector in zip(queries, vectors):
            ranked_lists.append(
                hybrid_search(conn, query_text, vector, language, candidate_k)
            )
    hits = fuse_hits(ranked_lists, candidate_k)
    if rerank:
        hits = rerank_hits(query, hits, top_k)
    else:
        hits = hits[:top_k]
    return queries, hits


def answer_with_ollama(query: str, hits: list[dict[str, Any]]) -> str:
    if not hits:
        if has_bengali(query):
            return ollama_chat(
                [
                    {
                        "role": "system",
                        "content": (
                            "You answer only questions about the Constitution of Bangladesh.\n"
                            "No relevant excerpts from that Constitution were retrieved.\n"
                            "Refuse the question. Do not answer it.\n"
                            "Write one short refusal in Bengali."
                        ),
                    },
                    {
                        "role": "user",
                        "content": (
                            "User question:\nঢাকায় আজ বৃষ্টি হবে?\n\n"
                            "This question is outside the Constitution of Bangladesh. "
                            "Write only a refusal in Bengali. Do not answer the question."
                        ),
                    },
                    {
                        "role": "assistant",
                        "content": "আমি শুধু বাংলাদেশের সংবিধান সম্পর্কে উত্তর দিতে পারি। এই প্রশ্নের উত্তর দিতে পারছি না।",
                    },
                    {
                        "role": "user",
                        "content": (
                            f"User question:\n{query}\n\n"
                            "This question is outside the Constitution of Bangladesh. "
                            "Write only a refusal in Bengali. Do not answer the question."
                        ),
                    },
                ]
            )
        return ollama_chat(
            [
                {
                    "role": "system",
                    "content": (
                        "You answer only questions about the Constitution of Bangladesh.\n"
                        "No relevant excerpts from that Constitution were retrieved.\n"
                        "Refuse the question. Do not answer it.\n"
                        "Do not give recipes, code, weather, sports results, or any other outside information.\n"
                        "Do not invent articles, clauses, or citations.\n"
                        "Write one short refusal in the same language as the question."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"User question:\n{query}\n\n"
                        "This question is outside the Constitution of Bangladesh. "
                        "Write only a refusal. Do not answer the question."
                    ),
                },
            ]
        )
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
    parser = argparse.ArgumentParser(description="Hybrid-search constitution chunks in Neon")
    parser.add_argument("query", help="English or Bengali question")
    parser.add_argument("--top-k", type=int, default=int(require_env("RETRIEVE_TOP_K")))
    parser.add_argument("--answer", action="store_true", help="Answer with the local instruct model")
    parser.add_argument("--json", action="store_true", help="Print hits as JSON")
    parser.add_argument("--no-paraphrase", action="store_true", help="Search with the original query only")
    parser.add_argument("--no-decompose", action="store_true", help="Do not split a case into issues")
    parser.add_argument("--no-rerank", action="store_true", help="Keep hybrid ranking without the reranker")
    args = parser.parse_args()

    queries, hits = retrieve(
        args.query,
        args.top_k,
        paraphrase=not args.no_paraphrase,
        decompose=not args.no_decompose,
        rerank=not args.no_rerank,
    )
    if args.json:
        payload: dict[str, Any] = {"queries": queries, "hits": hits}
        if not hits or args.answer:
            payload["answer"] = answer_with_ollama(args.query, hits)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print_hits(queries, hits)
    if not hits or args.answer:
        answer = answer_with_ollama(args.query, hits)
        if hits and has_bengali(args.query) and not has_bengali(answer):
            answer = answer_with_ollama(
                args.query + "\nAnswer in Bengali.",
                hits,
            )
        if hits:
            answer = ensure_source(answer, hits, args.query)
        print(answer)


if __name__ == "__main__":
    main()
