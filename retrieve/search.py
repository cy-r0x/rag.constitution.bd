"""Hybrid dense and keyword search over constitution child chunks."""

from __future__ import annotations

import re
from typing import Any

import numpy as np
import psycopg

from retrieve.common import (
    ARTICLE_NO_RE,
    MIN_CHILD_CHARS,
    OMITTED_QUERY_RE,
    RRF_K,
    STOPWORDS,
    TOKEN_RE,
    footnote_text,
    has_bengali,
    normalize_bn,
    unique_keep_order,
)
from retrieve.query import overlaps_query
from embedder.embed import QUERY_PREFIX, load_model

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
          parent.text,
          child.is_omitted,
          child.chapter_name,
          child.part_name,
          child.footnotes,
          parent.footnotes
"""
SEARCH_VECTOR_SQL = """
            UPDATE chunks AS child
            SET search_vector = CASE
              WHEN child.language = 'en' THEN to_tsvector(
                'english',
                replace(
                  concat_ws(
                    ' ',
                    child.citation,
                    child.article_title,
                    child.term,
                    child.text,
                    child.chapter_name,
                    child.part_name,
                    (SELECT string_agg(value, ' ') FROM jsonb_each_text(child.footnotes)),
                    CASE WHEN child.is_omitted THEN parent.text ELSE NULL END,
                    CASE WHEN child.is_omitted THEN (SELECT string_agg(value, ' ') FROM jsonb_each_text(parent.footnotes)) ELSE NULL END
                  ),
                  'CARE TAKER',
                  'CARE TAKER caretaker'
                )
              )
              ELSE to_tsvector(
                'simple',
                concat_ws(
                  ' ',
                  child.citation,
                  child.article_title,
                  child.term,
                  child.text,
                  child.chapter_name,
                  child.part_name,
                  (SELECT string_agg(value, ' ') FROM jsonb_each_text(child.footnotes)),
                  CASE WHEN child.is_omitted THEN parent.text ELSE NULL END,
                  CASE WHEN child.is_omitted THEN (SELECT string_agg(value, ' ') FROM jsonb_each_text(parent.footnotes)) ELSE NULL END
                )
              )
            END
            FROM chunks AS parent
            WHERE child.role = 'child'
              AND parent.chunk_id = child.parent_id
"""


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
        "is_omitted": bool(row[13]),
        "chapter_name": row[14],
        "part_name": row[15],
        "footnotes": row[16] or {},
        "parent_footnotes": row[17] or {},
        "score": float(row[18]),
    }


def ensure_search_index(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS footnotes JSONB NOT NULL DEFAULT '{}'::jsonb")
        cur.execute("ALTER TABLE chunks ADD COLUMN IF NOT EXISTS search_vector tsvector")
        cur.execute(SEARCH_VECTOR_SQL)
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
    text = normalize_bn(text)
    for token in TOKEN_RE.findall(text):
        key = token.casefold()
        if key in STOPWORDS or len(token) < 2 or key in seen:
            continue
        seen.add(key)
        tokens.append(token)
        if len(tokens) >= 24:
            break
    compact = re.sub(r"\s+", "", text.casefold())
    if "caretaker" in compact and "caretaker" not in seen:
        tokens.append("caretaker")
    if not tokens:
        return None
    return " | ".join(f"{token}:*" for token in tokens[:24])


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
          AND (
            child.is_omitted = TRUE
            OR char_length(child.text) >= {MIN_CHILD_CHARS}
          )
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
          AND (
            child.is_omitted = TRUE
            OR char_length(child.text) >= {MIN_CHILD_CHARS}
          )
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


def named_articles(query: str) -> list[str]:
    found = []
    for match in ARTICLE_NO_RE.finditer(query):
        value = next((group for group in match.groups() if group), "")
        if value:
            found.append(value)
    return unique_keep_order(found)


def search_named_articles(
    conn: psycopg.Connection,
    query: str,
    language: str,
) -> list[dict[str, Any]]:
    numbers = [item.casefold() for item in named_articles(query)]
    if not numbers:
        return []
    sql = f"""
        SELECT
          {HIT_SQL},
          1.0 AS score
        FROM chunks child
        JOIN chunks parent ON parent.chunk_id = child.parent_id
        WHERE child.role = 'child'
          AND child.language = %s
          AND lower(child.article_no) = ANY(%s)
        ORDER BY child.chunk_id
    """
    with conn.cursor() as cur:
        cur.execute(sql, (language, numbers))
        return [hit_from_row(row) for row in cur.fetchall()]


def search_omitted_children(
    conn: psycopg.Connection,
    language: str,
) -> list[dict[str, Any]]:
    sql = f"""
        SELECT
          {HIT_SQL},
          1.0 AS score
        FROM chunks child
        JOIN chunks parent ON parent.chunk_id = child.parent_id
        WHERE child.role = 'child'
          AND child.language = %s
          AND child.is_omitted = TRUE
        ORDER BY child.chunk_id
    """
    with conn.cursor() as cur:
        cur.execute(sql, (language,))
        return [hit_from_row(row) for row in cur.fetchall()]


def omitted_hit_relevant(query: str, hit: dict[str, Any]) -> bool:
    if not hit.get("is_omitted"):
        return True
    if OMITTED_QUERY_RE.search(query):
        return True
    article = str(hit.get("article_no") or "")
    if article and article.casefold() in query.casefold():
        return True
    fields = ["chapter_name", "part_name", "article_title", "citation", "text"]
    title = str(hit.get("article_title") or "")
    parent_text = str(hit.get("parent_text") or "")
    if (
        not hit.get("article_no")
        or "OMIT" in title.upper()
        or "বিলুপ্ত" in title
        or "বিলুপ্ত" in parent_text[:48]
        or "OMIT" in parent_text[:48].upper()
    ):
        fields.append("parent_text")
    haystack = normalize_bn(
        " ".join(
            [
                *[str(hit.get(field) or "") for field in fields],
                footnote_text(hit.get("footnotes")),
                footnote_text(hit.get("parent_footnotes")),
            ]
        )
    )
    query = normalize_bn(query)
    compact_query = re.sub(r"\s+", "", query.casefold())
    compact_haystack = re.sub(r"\s+", "", haystack.casefold())
    if "caretaker" in compact_query:
        return "caretaker" in compact_haystack
    if "তত্ত্বাবধায়ক" in query:
        return "তত্ত্বাবধায়ক" in haystack
    return overlaps_query(query, haystack)


def filter_hits_for_query(query: str, hits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [hit for hit in hits if omitted_hit_relevant(query, hit)]


def merge_named_hits(
    named_hits: list[dict[str, Any]],
    hits: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    merged = []
    seen: set[str] = set()
    for hit in [*named_hits, *hits]:
        if hit["chunk_id"] in seen:
            continue
        seen.add(hit["chunk_id"])
        merged.append(hit)
    return merged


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
