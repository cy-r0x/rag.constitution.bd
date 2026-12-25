"""Turn a question or case into search phrases."""

from __future__ import annotations

import json
import re

from retrieve.common import (
    ARTICLE_NO_RE,
    JSON_RE,
    META_SENTENCE_RE,
    STOPWORDS,
    TOKEN_RE,
    has_bengali,
    unique_keep_order,
)
from retrieve.ollama import ollama_chat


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


def parse_understanding(raw: str) -> dict[str, str]:
    match = JSON_RE.search(raw)
    if not match:
        return {}
    try:
        payload = json.loads(match.group(0))
    except json.JSONDecodeError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return {
        "intent": str(payload.get("intent") or "").strip().lower(),
        "search_query": str(payload.get("search_query") or "").strip(),
    }


def fallback_understanding(query: str) -> dict[str, str | bool]:
    if ARTICLE_NO_RE.search(query) or len(TOKEN_RE.findall(query)) >= 4:
        return {
            "intent": "constitution",
            "needs_retrieval": True,
            "search_query": query,
        }
    return {
        "intent": "other",
        "needs_retrieval": False,
        "search_query": "",
    }


def understand_query(query: str) -> dict[str, str | bool]:
    raw = ollama_chat(
        [
            {
                "role": "system",
                "content": (
                    "Classify a user message for a Constitution of Bangladesh assistant.\n"
                    "Return JSON only with keys intent and search_query.\n"
                    "intent must be greeting, constitution, or other.\n"
                    "greeting: hello, hi, thanks, small talk.\n"
                    "constitution: questions about the Constitution of Bangladesh, "
                    "articles, rights, duties, offices, cases, or omitted provisions.\n"
                    "other: anything else, including recipes, weather, sports, code, or general knowledge.\n"
                    "search_query: a short Constitution search question when intent is constitution, otherwise empty.\n"
                    "Do not answer the user."
                ),
            },
            {
                "role": "user",
                "content": (
                    "Examples:\n"
                    'hi -> {"intent":"greeting","search_query":""}\n'
                    'What is the capital of Bangladesh? -> {"intent":"constitution","search_query":"capital of Bangladesh"}\n'
                    'How do I bake cookies? -> {"intent":"other","search_query":""}\n'
                    'অনুচ্ছেদ ৫৮ক কী বলে? -> {"intent":"constitution","search_query":"অনুচ্ছেদ ৫৮ক"}\n\n'
                    f"Message: {query}\n"
                    "JSON:"
                ),
            },
        ]
    )
    parsed = parse_understanding(raw)
    intent = parsed.get("intent") or ""
    if intent not in {"greeting", "constitution", "other"}:
        return fallback_understanding(query)
    search_query = parsed.get("search_query") or query
    if intent != "constitution":
        return {"intent": intent, "needs_retrieval": False, "search_query": ""}
    if has_bengali(search_query) != has_bengali(query):
        search_query = query
    return {
        "intent": "constitution",
        "needs_retrieval": True,
        "search_query": search_query,
    }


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
