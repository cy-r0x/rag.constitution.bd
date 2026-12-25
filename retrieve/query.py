"""Turn a question or case into search phrases."""

from __future__ import annotations

import json
import re

from retrieve.common import (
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
