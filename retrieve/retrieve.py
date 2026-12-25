#!/usr/bin/env python3
"""Decompose cases, hybrid-search constitution children, rerank, and answer from the hits."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retrieve.answer import answer_with_ollama, ensure_source  # noqa: E402
from retrieve.common import (  # noqa: E402
    OMITTED_QUERY_RE,
    connect,
    has_bengali,
    query_language,
    require_env,
)
from retrieve.query import (  # noqa: E402
    decompose_case,
    looks_like_case,
    paraphrase_query,
    understand_query,
)
from retrieve.rerank import rerank_hits  # noqa: E402
from retrieve.search import (  # noqa: E402
    embed_queries,
    ensure_search_index,
    filter_hits_for_query,
    fuse_hits,
    hybrid_search,
    merge_issue_hits,
    merge_named_hits,
    named_articles,
    omitted_hit_relevant,
    search_named_articles,
    search_omitted_children,
)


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
            named_hits = search_named_articles(conn, query, language)
            omitted_hits = [
                hit
                for hit in search_omitted_children(conn, language)
                if omitted_hit_relevant(query, hit)
            ]
            issue_lists = [
                hybrid_search(conn, query_text, vector, language, candidate_k)
                for query_text, vector in zip(queries, vectors)
            ]
        issue_lists = [
            merge_named_hits([*named_hits, *omitted_hits], hits)
            for hits in issue_lists
        ]
        if rerank:
            issue_lists = [
                rerank_hits(query_text, hits, candidate_k)
                for query_text, hits in zip(queries, issue_lists)
            ]
            issue_lists = [filter_hits_for_query(query, hits) for hits in issue_lists]
            if OMITTED_QUERY_RE.search(query):
                issue_lists = [
                    sorted(hits, key=lambda hit: not hit.get("is_omitted"))
                    for hits in issue_lists
                ]
            if not any(issue_lists):
                return queries, []
        else:
            issue_lists = [filter_hits_for_query(query, hits) for hits in issue_lists]
        return queries, merge_issue_hits(issue_lists, result_k)

    queries = [query]
    if paraphrase:
        queries = paraphrase_query(query, int(require_env("PARAPHRASE_COUNT")))
    candidate_k = max(top_k * 4, 16)
    vectors = embed_queries(queries)
    ranked_lists = []
    with connect() as conn:
        ensure_search_index(conn)
        named_hits = search_named_articles(conn, query, language)
        omitted_hits = [
            hit
            for hit in search_omitted_children(conn, language)
            if omitted_hit_relevant(query, hit)
        ]
        for query_text, vector in zip(queries, vectors):
            ranked_lists.append(
                hybrid_search(conn, query_text, vector, language, candidate_k)
            )
    hits = merge_named_hits(
        [*named_hits, *omitted_hits],
        fuse_hits(ranked_lists, candidate_k),
    )
    if rerank:
        hits = rerank_hits(
            query,
            hits,
            max(top_k, 12) if OMITTED_QUERY_RE.search(query) else top_k,
        )
    else:
        hits = hits[:top_k]
    hits = filter_hits_for_query(query, hits)
    if OMITTED_QUERY_RE.search(query):
        omitted_hits = [
            hit
            for hit in hits
            if hit.get("is_omitted")
            and (
                not hit.get("article_no")
                or "OMIT" in str(hit.get("article_title") or "").upper()
                or "বিলুপ্ত" in str(hit.get("article_title") or "")
            )
        ]
        if omitted_hits:
            hits = omitted_hits
    named = {item.casefold() for item in named_articles(query)}
    if named:
        hits = sorted(
            hits,
            key=lambda hit: str(hit.get("article_no") or "").casefold() not in named,
        )
    return queries, hits


def print_hits(queries: list[str], hits: list[dict[str, Any]]) -> None:
    print("search queries:")
    for query in queries:
        print(f" - {query}")
    print()
    for index, hit in enumerate(hits, start=1):
        print(f"{index}. {hit['chunk_id']}  {hit['citation']}  score={hit['score']:.4f}")
        print(f"   child: {hit['text']}")
        notes = hit.get("footnotes") or {}
        if notes:
            print(f"   footnotes: {' '.join(notes[fid] for fid in notes)}")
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

    intent = "constitution"
    if args.answer:
        understood = understand_query(args.query)
        intent = str(understood["intent"])
        if not understood["needs_retrieval"]:
            answer = answer_with_ollama(args.query, [], intent)
            if args.json:
                print(
                    json.dumps(
                        {"intent": intent, "queries": [], "hits": [], "answer": answer},
                        ensure_ascii=False,
                        indent=2,
                    )
                )
                return
            print(answer)
            return
    queries, hits = retrieve(
        args.query,
        args.top_k,
        paraphrase=not args.no_paraphrase,
        decompose=not args.no_decompose,
        rerank=not args.no_rerank,
    )
    if args.json:
        payload: dict[str, Any] = {"intent": intent, "queries": queries, "hits": hits}
        if not hits or args.answer:
            payload["answer"] = answer_with_ollama(args.query, hits, intent)
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return
    print_hits(queries, hits)
    if not hits or args.answer:
        answer = answer_with_ollama(args.query, hits, intent)
        if hits and has_bengali(args.query) and not has_bengali(answer):
            answer = answer_with_ollama(
                args.query + "\nAnswer in Bengali.",
                hits,
                intent,
            )
        if hits:
            answer = ensure_source(answer, hits, args.query)
        print(answer)


if __name__ == "__main__":
    main()
