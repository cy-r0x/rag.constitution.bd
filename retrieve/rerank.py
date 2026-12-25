"""Rerank hybrid hits with the local cross-encoder."""

from __future__ import annotations

from typing import Any

from fastembed.rerank.cross_encoder import TextCrossEncoder

from retrieve.common import MIN_RERANK_SCORE, footnote_text, require_env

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
        footnote_text(hit.get("footnotes")),
    ]
    if hit.get("is_omitted"):
        parts.extend(
            [
                hit.get("chapter_name") or "",
                hit.get("part_name") or "",
                hit.get("parent_text") or "",
                footnote_text(hit.get("parent_footnotes")),
            ]
        )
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
