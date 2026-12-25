#!/usr/bin/env python3
"""Embed English and Bengali child chunks with a local multilingual model."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from retrieve.common import footnote_text

import numpy as np
from dotenv import load_dotenv
from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

load_dotenv(ROOT / ".env")
DEFAULT_EN = ROOT / "data" / "chunks" / "en.json"
DEFAULT_BN = ROOT / "data" / "chunks" / "bn.json"
DEFAULT_OUT = ROOT / "data" / "embeddings"


def require_env(name: str) -> str:
    value = os.getenv(name)
    if value is None or value == "":
        raise SystemExit(f"missing {name} in .env")
    return value


MODEL_NAME = require_env("EMBEDDER_MODEL_NAME")
MODEL_DIM = int(require_env("EMBEDDER_MODEL_DIM"))
PASSAGE_PREFIX = require_env("PASSAGE_PREFIX")
QUERY_PREFIX = require_env("QUERY_PREFIX")
FOOTNOTE_MARK_RE = re.compile(r"\[fn:\d+\]")
SPACE_RE = re.compile(r"\s+")


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def clean_embed_text(text: str) -> str:
    text = FOOTNOTE_MARK_RE.sub("", text or "")
    return SPACE_RE.sub(" ", text).strip()


def passage_text(chunk: dict[str, Any]) -> str:
    corpus = (
        "Constitution of Bangladesh"
        if chunk.get("language") == "en"
        else "বাংলাদেশের সংবিধান"
    )
    parts = [
        corpus,
        chunk.get("citation") or "",
        chunk.get("article_title") or "",
    ]
    if chunk.get("clause_no"):
        label = "clause" if chunk.get("language") == "en" else "দফা"
        parts.append(f"{label} {chunk['clause_no']}")
    if chunk.get("subclause"):
        parts.append(f"({chunk['subclause']})")
    if chunk.get("term"):
        parts.append(str(chunk["term"]))
    parts.append(clean_embed_text(chunk.get("text") or ""))
    parts.append(footnote_text(chunk.get("footnotes")))
    body = " ".join(part for part in parts if part)
    return f"{PASSAGE_PREFIX}{body}"


def child_chunks(doc: dict[str, Any]) -> list[dict[str, Any]]:
    return [chunk for chunk in doc["chunks"] if chunk.get("role") == "child"]


_MODEL: TextEmbedding | None = None


def load_model() -> TextEmbedding:
    global _MODEL
    if _MODEL is None:
        TextEmbedding.add_custom_model(
            model=MODEL_NAME,
            pooling=PoolingType.MEAN,
            normalization=True,
            sources=ModelSource(hf=MODEL_NAME),
            dim=MODEL_DIM,
            model_file="onnx/model.onnx",
        )
        _MODEL = TextEmbedding(model_name=MODEL_NAME)
    return _MODEL


def embed_passages(model: TextEmbedding, texts: list[str]) -> np.ndarray:
    vectors = [np.asarray(vector, dtype=np.float32) for vector in model.embed(texts)]
    matrix = np.vstack(vectors)
    if matrix.shape != (len(texts), MODEL_DIM):
        raise ValueError(f"unexpected embedding shape {matrix.shape}")
    return matrix


def record_from_chunk(chunk: dict[str, Any], embed_text: str) -> dict[str, Any]:
    return {
        "chunk_id": chunk["chunk_id"],
        "parent_id": chunk["parent_id"],
        "kind": chunk["kind"],
        "language": chunk["language"],
        "doc_id": chunk["doc_id"],
        "citation": chunk.get("citation"),
        "article_no": chunk.get("article_no"),
        "article_title": chunk.get("article_title"),
        "clause_no": chunk.get("clause_no"),
        "subclause": chunk.get("subclause"),
        "term": chunk.get("term"),
        "part_no": chunk.get("part_no"),
        "chapter_no": chunk.get("chapter_no"),
        "is_omitted": bool(chunk.get("is_omitted")),
        "text": chunk.get("text") or "",
        "embed_text": embed_text,
    }


def cosine_search(query_vec: np.ndarray, matrix: np.ndarray, top_k: int = 5) -> list[tuple[int, float]]:
    scores = matrix @ query_vec
    order = np.argsort(-scores)[:top_k]
    return [(int(index), float(scores[index])) for index in order]


def validate(
    records: list[dict[str, Any]],
    vectors: np.ndarray,
    expected_ids: set[str],
) -> list[str]:
    errors: list[str] = []
    ids = [record["chunk_id"] for record in records]
    if len(ids) != len(set(ids)):
        errors.append("duplicate embedding ids")
    if set(ids) != expected_ids:
        missing = sorted(expected_ids - set(ids))
        extra = sorted(set(ids) - expected_ids)
        if missing:
            errors.append(f"missing child embeddings: {missing[:8]}")
        if extra:
            errors.append(f"unexpected embedding ids: {extra[:8]}")
    if vectors.shape != (len(records), MODEL_DIM):
        errors.append(f"expected {(len(records), MODEL_DIM)} vectors, got {vectors.shape}")
    if not np.isfinite(vectors).all():
        errors.append("embedding matrix contains non-finite values")
    norms = np.linalg.norm(vectors, axis=1)
    if np.any(np.abs(norms - 1.0) > 1e-3):
        errors.append("embedding vectors are not L2-normalized")
    if any(record.get("parent_id") is None for record in records):
        errors.append("a parent chunk was embedded")
    return errors


def sanity_retrieve(
    model: TextEmbedding,
    records: list[dict[str, Any]],
    vectors: np.ndarray,
) -> list[str]:
    errors: list[str] = []
    checks = [
        (f"{QUERY_PREFIX}What is the capital of Bangladesh?", "en", {"5"}, "Article 5"),
        (f"{QUERY_PREFIX}বাংলাদেশের রাজধানী কোথায়?", "bn", {"৫"}, "অনুচ্ছেদ ৫"),
        (f"{QUERY_PREFIX}definition of session in relation to Parliament", "en", {"152"}, "session"),
        (f"{QUERY_PREFIX}সংসদ প্রসঙ্গে অধিবেশন অর্থ কী?", "bn", {"১৫২"}, "অধিবেশন"),
        (f"{QUERY_PREFIX}What is a Money Bill?", "en", {"81"}, "Money Bill"),
        (f"{QUERY_PREFIX}অর্থবিল কী?", "bn", {"৮১"}, "অর্থবিল"),
    ]
    for query, language, article_nos, label in checks:
        query_vec = np.asarray(next(model.embed([query])), dtype=np.float32)
        hits = cosine_search(query_vec, vectors, top_k=8)
        matched = False
        preview = []
        for index, score in hits:
            record = records[index]
            preview.append(f"{record['chunk_id']} ({score:.3f})")
            if record["language"] == language and record.get("article_no") in article_nos:
                matched = True
        if not matched:
            errors.append(f"sanity query {label!r} missed {language} articles {sorted(article_nos)}: {preview}")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed English and Bengali child chunks")
    parser.add_argument("--en", type=Path, default=DEFAULT_EN)
    parser.add_argument("--bn", type=Path, default=DEFAULT_BN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    en_doc = load_json(args.en)
    bn_doc = load_json(args.bn)
    children = child_chunks(en_doc) + child_chunks(bn_doc)
    records = []
    texts = []
    for chunk in children:
        embed_text = passage_text(chunk)
        records.append(record_from_chunk(chunk, embed_text))
        texts.append(embed_text)

    model = load_model()
    vectors = embed_passages(model, texts)
    expected_ids = {chunk["chunk_id"] for chunk in children}
    errors = validate(records, vectors, expected_ids)
    errors.extend(sanity_retrieve(model, records, vectors))

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "children.json").write_text(
        json.dumps(records, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    np.save(args.out / "vectors.npy", vectors)
    manifest = {
        "model": MODEL_NAME,
        "dim": MODEL_DIM,
        "passage_prefix": PASSAGE_PREFIX,
        "query_prefix": QUERY_PREFIX,
        "child_count": len(records),
        "en_child_count": sum(1 for record in records if record["language"] == "en"),
        "bn_child_count": sum(1 for record in records if record["language"] == "bn"),
        "vector_file": "data/embeddings/vectors.npy",
        "record_file": "data/embeddings/children.json",
        "source_files": [
            str(args.en.relative_to(ROOT)),
            str(args.bn.relative_to(ROOT)),
        ],
    }
    (args.out / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"wrote {args.out}")
    print(
        f"model={MODEL_NAME} dim={MODEL_DIM} children={len(records)} "
        f"en={manifest['en_child_count']} bn={manifest['bn_child_count']}"
    )
    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)
    print("validation ok")


if __name__ == "__main__":
    main()
