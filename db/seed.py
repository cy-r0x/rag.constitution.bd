#!/usr/bin/env python3
"""Create the Neon schema and load parent-child chunks with child embeddings."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import numpy as np
import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
SCHEMA_PATH = ROOT / "db" / "schema.sql"
DEFAULT_EN = ROOT / "data" / "chunks" / "en.json"
DEFAULT_BN = ROOT / "data" / "chunks" / "bn.json"
DEFAULT_RECORDS = ROOT / "data" / "embeddings" / "children.json"
DEFAULT_VECTORS = ROOT / "data" / "embeddings" / "vectors.npy"


def require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise SystemExit(f"missing {name} in .env")
    return value


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def connect() -> psycopg.Connection:
    conn = psycopg.connect(require_env("DATABASE_URL"), connect_timeout=20)
    register_vector(conn)
    return conn


def apply_schema(conn: psycopg.Connection) -> None:
    conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


def chunk_row(chunk: dict[str, Any], embed_text: str | None, embedding: np.ndarray | None) -> tuple[Any, ...]:
    return (
        chunk["chunk_id"],
        chunk.get("parent_id"),
        chunk["role"],
        chunk["kind"],
        chunk["language"],
        chunk["doc_id"],
        chunk.get("source_url"),
        chunk.get("part_no"),
        chunk.get("part_name"),
        chunk.get("chapter_no"),
        chunk.get("chapter_name"),
        chunk.get("article_no"),
        chunk.get("article_title"),
        chunk.get("citation"),
        chunk.get("clause_no"),
        chunk.get("subclause"),
        chunk.get("term"),
        chunk.get("text") or "",
        Jsonb(chunk.get("footnote_ids") or []),
        Jsonb(chunk.get("footnotes") or {}),
        bool(chunk.get("is_omitted")),
        Jsonb(chunk["child_ids"]) if chunk.get("child_ids") is not None else None,
        embed_text,
        embedding,
    )


INSERT_SQL = """
INSERT INTO chunks (
  chunk_id, parent_id, role, kind, language, doc_id, source_url,
  part_no, part_name, chapter_no, chapter_name, article_no, article_title,
  citation, clause_no, subclause, term, text, footnote_ids, footnotes, is_omitted,
  child_ids, embed_text, embedding
) VALUES (
  %s, %s, %s, %s, %s, %s, %s,
  %s, %s, %s, %s, %s, %s,
  %s, %s, %s, %s, %s, %s, %s,
  %s, %s, %s, %s
)
"""


def seed(conn: psycopg.Connection) -> dict[str, int]:
    dim = int(require_env("EMBEDDER_MODEL_DIM"))
    en_doc = load_json(DEFAULT_EN)
    bn_doc = load_json(DEFAULT_BN)
    records = load_json(DEFAULT_RECORDS)
    vectors = np.load(DEFAULT_VECTORS)
    if vectors.shape != (len(records), dim):
        raise SystemExit(f"expected {(len(records), dim)} vectors, got {vectors.shape}")

    chunks = en_doc["chunks"] + bn_doc["chunks"]
    parents = [chunk for chunk in chunks if chunk["role"] == "parent"]
    children = [chunk for chunk in chunks if chunk["role"] == "child"]
    by_id = {record["chunk_id"]: (record, vectors[index]) for index, record in enumerate(records)}
    missing = [chunk["chunk_id"] for chunk in children if chunk["chunk_id"] not in by_id]
    if missing:
        raise SystemExit(f"missing embeddings for {missing[:8]}")

    with conn.cursor() as cur:
        cur.execute("TRUNCATE chunks")
        cur.executemany(INSERT_SQL, [chunk_row(chunk, None, None) for chunk in parents])
        child_rows = []
        for chunk in children:
            record, vector = by_id[chunk["chunk_id"]]
            child_rows.append(chunk_row(chunk, record.get("embed_text"), vector))
        cur.executemany(INSERT_SQL, child_rows)
        cur.execute(
            """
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
        )
    conn.commit()
    return {
        "parents": len(parents),
        "children": len(children),
        "en_children": sum(1 for chunk in children if chunk["language"] == "en"),
        "bn_children": sum(1 for chunk in children if chunk["language"] == "bn"),
    }


def validate(conn: psycopg.Connection, expected: dict[str, int]) -> list[str]:
    errors: list[str] = []
    with conn.cursor() as cur:
        cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        row = cur.fetchone()
        if row is None:
            errors.append("vector extension is not installed")
        cur.execute("SELECT COUNT(*) FROM chunks WHERE role = 'parent'")
        parents = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM chunks WHERE role = 'child'")
        children = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM chunks WHERE role = 'child' AND embedding IS NULL")
        missing_vectors = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM chunks WHERE role = 'parent' AND embedding IS NOT NULL")
        parent_vectors = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM chunks WHERE language = 'en' AND role = 'child'")
        en_children = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM chunks WHERE language = 'bn' AND role = 'child'")
        bn_children = cur.fetchone()[0]
        if parents != expected["parents"]:
            errors.append(f"expected {expected['parents']} parents, got {parents}")
        if children != expected["children"]:
            errors.append(f"expected {expected['children']} children, got {children}")
        if en_children != expected["en_children"] or bn_children != expected["bn_children"]:
            errors.append(f"child language counts en={en_children} bn={bn_children}")
        if missing_vectors:
            errors.append(f"{missing_vectors} children have no embedding")
        if parent_vectors:
            errors.append("a parent chunk has an embedding")
        cur.execute(
            """
            SELECT c.chunk_id, p.chunk_id
            FROM chunks c
            JOIN chunks p ON p.chunk_id = 'en:art-5:cl-1'
            WHERE c.role = 'child' AND c.embedding IS NOT NULL
            ORDER BY c.embedding <=> p.embedding
            LIMIT 1
            """
        )
        nearest = cur.fetchone()
        if nearest is None or nearest[0] != "en:art-5:cl-1":
            errors.append(f"nearest neighbor of Article 5 clause 1 was {nearest}")
        cur.execute(
            """
            SELECT parent.chunk_id, parent.citation
            FROM chunks child
            JOIN chunks parent ON parent.chunk_id = child.parent_id
            WHERE child.chunk_id = 'en:art-5:cl-1'
            """
        )
        parent = cur.fetchone()
        if parent != ("en:art-5", "Article 5"):
            errors.append(f"parent expansion for Article 5 clause 1 was {parent}")
    return errors


def main() -> None:
    with connect() as conn:
        apply_schema(conn)
        counts = seed(conn)
        errors = validate(conn, counts)
    print(
        f"seeded parents={counts['parents']} children={counts['children']} "
        f"en={counts['en_children']} bn={counts['bn_children']}"
    )
    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)
    print("validation ok")


if __name__ == "__main__":
    main()
