"""Shared retrieval settings, database access, and text helpers."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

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
OMITTED_QUERY_RE = re.compile(r"omit|repeal|বিলুপ্ত", re.IGNORECASE)
ARTICLE_NO_RE = re.compile(
    r"(?:articles?|অনুচ্ছেদ)\s*([0-9]+[A-Za-z]?|[০-৯]+[ক-ৎ]?)"
    r"|\b(\d+[A-Za-z])\b"
    r"|([০-৯]+[ক-ৎ])",
    re.IGNORECASE,
)


def require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise SystemExit(f"missing {name} in .env")
    return value


def connect() -> psycopg.Connection:
    conn = psycopg.connect(require_env("DATABASE_URL"), connect_timeout=20)
    register_vector(conn)
    return conn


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


def has_bengali(text: str) -> bool:
    return any("\u0980" <= char <= "\u09ff" for char in text)


def normalize_bn(text: str) -> str:
    return text.replace("\u09af\u09bc", "\u09df")


def query_language(query: str) -> str:
    return "bn" if has_bengali(query) else "en"


def footnote_text(notes: dict[str, str] | None) -> str:
    if not notes:
        return ""
    def sort_key(fid: str) -> tuple[int, int | str]:
        return (0, int(fid)) if str(fid).isdigit() else (1, str(fid))
    return " ".join(str(notes[fid]) for fid in sorted(notes, key=sort_key) if notes[fid])
