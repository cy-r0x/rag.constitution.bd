#!/usr/bin/env python3
"""Build Bengali parent-child chunks from the parsed constitution tree."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_IN = ROOT / "data" / "parsed" / "bn.json"
DEFAULT_OUT = ROOT / "data" / "chunks" / "bn.json"
FOOTNOTE_MARK_RE = re.compile(r"\[fn:(\d+)\]")
SLUG_RE = re.compile(r"[^\w\u0980-\u09FF]+", re.UNICODE)


def footnote_ids_in(text: str) -> list[str]:
    seen: list[str] = []
    for match in FOOTNOTE_MARK_RE.finditer(text or ""):
        fid = match.group(1)
        if fid not in seen:
            seen.append(fid)
    return seen


def join_text(parts: list[str]) -> str:
    return " ".join(part.strip() for part in parts if part and part.strip())


def slug(value: str) -> str:
    return SLUG_RE.sub("-", value).strip("-") or "unit"


def render_items(items: list[dict[str, Any]]) -> list[str]:
    return [f"({item['label']}) {item['text']}" for item in items]


def render_provisos(provisos: list[dict[str, Any]]) -> list[str]:
    parts: list[str] = []
    for proviso in provisos:
        parts.append(proviso["text"])
        parts.extend(render_subclauses(proviso.get("subclauses") or []))
        parts.extend(render_items(proviso.get("items") or []))
        if proviso.get("continuation"):
            parts.append(proviso["continuation"])
    return parts


def render_subclauses(subclauses: list[dict[str, Any]]) -> list[str]:
    parts: list[str] = []
    for subclause in subclauses:
        parts.append(f"({subclause['label']}) {subclause['text']}")
        parts.extend(render_items(subclause.get("items") or []))
        for omitted in subclause.get("omitted") or []:
            parts.append(omitted["text"])
        parts.extend(render_provisos(subclause.get("provisos") or []))
    return parts


def render_definition(definition: dict[str, Any]) -> str:
    parts = [definition["text"]]
    parts.extend(render_subclauses(definition.get("subclauses") or []))
    return join_text(parts)


def render_clause(clause: dict[str, Any]) -> str:
    lead = clause.get("text") or ""
    parts = [f"({clause['clause_no']}) {lead}".strip()]
    parts.extend(render_subclauses(clause.get("subclauses") or []))
    parts.extend(render_items(clause.get("items") or []))
    parts.extend(render_provisos(clause.get("provisos") or []))
    for omitted in clause.get("omitted") or []:
        parts.append(omitted["text"])
    if clause.get("continuation"):
        parts.append(clause["continuation"])
    return join_text(parts)


def base_meta(doc: dict[str, Any], article: dict[str, Any] | None = None) -> dict[str, Any]:
    meta = {
        "language": doc["language"],
        "doc_id": doc["doc_id"],
        "source_url": doc["source_url"],
        "part_no": None,
        "part_name": None,
        "chapter_no": None,
        "chapter_name": None,
        "article_no": None,
        "article_title": None,
        "citation": None,
        "clause_no": None,
        "subclause": None,
        "term": None,
    }
    if article:
        meta.update(
            {
                "part_no": article.get("part_no"),
                "part_name": article.get("part_name"),
                "chapter_no": article.get("chapter_no"),
                "chapter_name": article.get("chapter_name"),
                "article_no": article.get("article_no"),
                "article_title": article.get("article_title"),
                "citation": article.get("citation"),
                "source_url": article.get("source_url") or doc["source_url"],
            }
        )
    return meta


def make_chunk(
    *,
    chunk_id: str,
    parent_id: str | None,
    role: str,
    kind: str,
    text: str,
    meta: dict[str, Any],
    footnote_ids: list[str] | None = None,
    is_omitted: bool = False,
    child_ids: list[str] | None = None,
) -> dict[str, Any]:
    chunk = {
        "chunk_id": chunk_id,
        "parent_id": parent_id,
        "role": role,
        "kind": kind,
        **meta,
        "text": text,
        "footnote_ids": footnote_ids if footnote_ids is not None else footnote_ids_in(text),
        "is_omitted": is_omitted,
    }
    if role == "parent":
        chunk["child_ids"] = child_ids or []
    return chunk


def definition_id(parent_id: str, clause_no: str | None, definition: dict[str, Any], index: int) -> str:
    prefix = f"{parent_id}:cl-{clause_no}" if clause_no else parent_id
    if definition.get("is_omitted"):
        fid = (definition.get("footnote_ids") or [str(index)])[0]
        return f"{prefix}:def-omitted-{fid}"
    return f"{prefix}:def-{slug(definition.get('term') or f'unit-{index}')}"


def chunk_preamble(doc: dict[str, Any]) -> list[dict[str, Any]]:
    preamble = doc["preamble"]
    parent_id = preamble["id"]
    meta = base_meta(doc)
    meta["citation"] = "প্রস্তাবনা"
    meta["article_title"] = "প্রস্তাবনা"
    children: list[dict[str, Any]] = []

    invocation = "\n".join(preamble.get("invocation") or [])
    if invocation:
        children.append(
            make_chunk(
                chunk_id=f"{parent_id}:invocation",
                parent_id=parent_id,
                role="child",
                kind="invocation",
                text=invocation,
                meta=meta,
                footnote_ids=footnote_ids_in(invocation),
            )
        )
    for index, paragraph in enumerate(preamble.get("paragraphs") or [], start=1):
        children.append(
            make_chunk(
                chunk_id=f"{parent_id}:p{index}",
                parent_id=parent_id,
                role="child",
                kind="paragraph",
                text=paragraph,
                meta=meta,
            )
        )

    parent = make_chunk(
        chunk_id=parent_id,
        parent_id=None,
        role="parent",
        kind="preamble",
        text=preamble["text"],
        meta=meta,
        footnote_ids=preamble.get("footnote_ids") or [],
        child_ids=[child["chunk_id"] for child in children],
    )
    return [parent, *children]


def add_definition_children(
    children: list[dict[str, Any]],
    *,
    parent_id: str,
    clause_no: str | None,
    definitions: list[dict[str, Any]],
    meta: dict[str, Any],
) -> None:
    for index, definition in enumerate(definitions, start=1):
        child_meta = dict(meta)
        child_meta["clause_no"] = clause_no
        child_meta["term"] = definition.get("term")
        children.append(
            make_chunk(
                chunk_id=definition_id(parent_id, clause_no, definition, index),
                parent_id=parent_id,
                role="child",
                kind="definition",
                text=render_definition(definition),
                meta=child_meta,
                footnote_ids=definition.get("footnote_ids") or [],
                is_omitted=bool(definition.get("is_omitted")),
            )
        )


def chunk_article(doc: dict[str, Any], article: dict[str, Any]) -> list[dict[str, Any]]:
    parent_id = article["id"]
    meta = base_meta(doc, article)
    children: list[dict[str, Any]] = []

    clauses = article.get("clauses") or []
    article_subclauses = article.get("subclauses") or []
    article_provisos = article.get("provisos") or []
    article_definitions = article.get("definitions") or []

    if clauses:
        if article.get("intro"):
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:intro",
                    parent_id=parent_id,
                    role="child",
                    kind="intro",
                    text=article["intro"],
                    meta=meta,
                )
            )
        for clause in clauses:
            child_meta = dict(meta)
            child_meta["clause_no"] = clause["clause_no"]
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:cl-{clause['clause_no']}",
                    parent_id=parent_id,
                    role="child",
                    kind="clause",
                    text=render_clause(clause),
                    meta=child_meta,
                    is_omitted=False,
                )
            )
            add_definition_children(
                children,
                parent_id=parent_id,
                clause_no=clause["clause_no"],
                definitions=clause.get("definitions") or [],
                meta=meta,
            )
        if article.get("continuation"):
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:continuation",
                    parent_id=parent_id,
                    role="child",
                    kind="continuation",
                    text=article["continuation"],
                    meta=meta,
                )
            )
    else:
        if article.get("intro") and (article_subclauses or article_provisos or article_definitions):
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:intro",
                    parent_id=parent_id,
                    role="child",
                    kind="intro",
                    text=article["intro"],
                    meta=meta,
                )
            )
        for subclause in article_subclauses:
            child_meta = dict(meta)
            child_meta["subclause"] = subclause["label"]
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:sub-{subclause['label']}",
                    parent_id=parent_id,
                    role="child",
                    kind="subclause",
                    text=join_text(render_subclauses([subclause])),
                    meta=child_meta,
                )
            )
        for index, proviso in enumerate(article_provisos, start=1):
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:proviso-{index}",
                    parent_id=parent_id,
                    role="child",
                    kind="proviso",
                    text=join_text(render_provisos([proviso])),
                    meta=meta,
                    is_omitted=bool(proviso.get("is_omitted")),
                )
            )
        add_definition_children(
            children,
            parent_id=parent_id,
            clause_no=None,
            definitions=article_definitions,
            meta=meta,
        )
        if article.get("continuation"):
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:continuation",
                    parent_id=parent_id,
                    role="child",
                    kind="continuation",
                    text=article["continuation"],
                    meta=meta,
                )
            )
        if not children:
            children.append(
                make_chunk(
                    chunk_id=f"{parent_id}:body",
                    parent_id=parent_id,
                    role="child",
                    kind="body",
                    text=article["text"],
                    meta=meta,
                    footnote_ids=article.get("footnote_ids") or [],
                    is_omitted=bool(article.get("is_omitted")),
                )
            )

    parent_text = join_text(
        [
            article.get("citation") or "",
            article.get("article_title") or "",
            article.get("text") or "",
        ]
    )
    parent = make_chunk(
        chunk_id=parent_id,
        parent_id=None,
        role="parent",
        kind=article.get("kind") or "article",
        text=parent_text,
        meta=meta,
        footnote_ids=article.get("footnote_ids") or [],
        is_omitted=bool(article.get("is_omitted")),
        child_ids=[child["chunk_id"] for child in children],
    )
    return [parent, *children]


CLAUSE_MARK_RE = re.compile(r"\[fn:(\d+)\]\s*\[?\s*\(([^)]+)\)")


def inherit_parent_footnotes(chunks: list[dict[str, Any]]) -> None:
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    for parent in chunks:
        if parent["role"] != "parent":
            continue
        children = [by_id[child_id] for child_id in parent.get("child_ids") or [] if child_id in by_id]
        owned = {fid for child in children for fid in child.get("footnote_ids") or []}
        parent_text = parent.get("text") or ""
        for fid in parent.get("footnote_ids") or []:
            if fid in owned:
                continue
            targets: list[dict[str, Any]] = []
            for match in CLAUSE_MARK_RE.finditer(parent_text):
                if match.group(1) != fid:
                    continue
                label = match.group(2)
                targets = [
                    child
                    for child in children
                    if str(child.get("clause_no") or "") == label
                    or str(child.get("subclause") or "") == label
                ]
                break
            if not targets:
                targets = children
            for child in targets:
                ids = list(child.get("footnote_ids") or [])
                if fid not in ids:
                    ids.append(fid)
                    child["footnote_ids"] = ids


def attach_footnotes(chunks: list[dict[str, Any]], notes: dict[str, str]) -> None:
    for chunk in chunks:
        chunk["footnotes"] = {
            fid: notes[fid]
            for fid in chunk.get("footnote_ids") or []
            if fid in notes
        }


def chunk_bengali(doc: dict[str, Any]) -> dict[str, Any]:
    chunks = chunk_preamble(doc)
    for article in doc["articles"]:
        chunks.extend(chunk_article(doc, article))
    inherit_parent_footnotes(chunks)
    attach_footnotes(chunks, doc.get("footnotes") or {})

    parents = [chunk for chunk in chunks if chunk["role"] == "parent"]
    children = [chunk for chunk in chunks if chunk["role"] == "child"]
    return {
        "doc_id": doc["doc_id"],
        "language": doc["language"],
        "title": doc["title"],
        "source_url": doc["source_url"],
        "source_file": "data/parsed/bn.json",
        "chunks": chunks,
        "stats": {
            "parent_count": len(parents),
            "child_count": len(children),
            "chunk_count": len(chunks),
            "clause_child_count": sum(1 for chunk in children if chunk["kind"] == "clause"),
            "definition_child_count": sum(1 for chunk in children if chunk["kind"] == "definition"),
            "subclause_child_count": sum(1 for chunk in children if chunk["kind"] == "subclause"),
        },
    }


def validate(parsed: dict[str, Any], chunked: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    chunks = chunked["chunks"]
    by_id = {chunk["chunk_id"]: chunk for chunk in chunks}
    if len(by_id) != len(chunks):
        errors.append("duplicate chunk ids")

    parents = [chunk for chunk in chunks if chunk["role"] == "parent"]
    children = [chunk for chunk in chunks if chunk["role"] == "child"]
    if len(parents) != 1 + len(parsed["articles"]):
        errors.append(f"expected {1 + len(parsed['articles'])} parents, got {len(parents)}")

    for parent in parents:
        if parent["parent_id"] is not None:
            errors.append(f"parent {parent['chunk_id']} has a parent_id")
        if not parent.get("text"):
            errors.append(f"empty parent text: {parent['chunk_id']}")
        for child_id in parent.get("child_ids") or []:
            child = by_id.get(child_id)
            if child is None:
                errors.append(f"missing child {child_id} of {parent['chunk_id']}")
            elif child.get("parent_id") != parent["chunk_id"]:
                errors.append(f"child {child_id} parent_id mismatch")
        if not parent.get("child_ids"):
            errors.append(f"parent {parent['chunk_id']} has no children")

    notes = parsed.get("footnotes") or {}
    for chunk in chunks:
        missing = [fid for fid in chunk.get("footnote_ids") or [] if fid not in notes]
        if missing:
            errors.append(f"{chunk['chunk_id']} missing footnote notes {missing}")
        if chunk.get("footnotes") != {
            fid: notes[fid] for fid in chunk.get("footnote_ids") or [] if fid in notes
        }:
            errors.append(f"{chunk['chunk_id']} footnote notes do not match ids")
    for parent in parents:
        child_ids = {
            fid
            for child_id in parent.get("child_ids") or []
            for fid in (by_id.get(child_id) or {}).get("footnote_ids") or []
        }
        lost = [fid for fid in parent.get("footnote_ids") or [] if fid not in child_ids]
        if lost:
            errors.append(f"{parent['chunk_id']} footnote ids missing from children {lost}")

    for child in children:
        if child["parent_id"] not in by_id:
            errors.append(f"child {child['chunk_id']} missing parent")
        if not child.get("text"):
            errors.append(f"empty child text: {child['chunk_id']}")

    clause_ids = {
        f"{article['id']}:cl-{clause['clause_no']}"
        for article in parsed["articles"]
        for clause in article.get("clauses") or []
    }
    missing_clauses = sorted(clause_ids - set(by_id))
    if missing_clauses:
        errors.append(f"missing clause children: {missing_clauses[:8]}")

    def_count = sum(
        len(article.get("definitions") or [])
        + sum(len(clause.get("definitions") or []) for clause in article.get("clauses") or [])
        for article in parsed["articles"]
    )
    got_defs = sum(1 for chunk in children if chunk["kind"] == "definition")
    if got_defs != def_count:
        errors.append(f"expected {def_count} definition children, got {got_defs}")

    for chunk_id in (
        "bn:art-১৫২:cl-১:def-অধিবেশন",
        "bn:art-১৫২:cl-১:def-বৈঠক",
        "bn:art-৮১:cl-১:def-অর্থবিল",
        "bn:art-৫৮:cl-৫:def-মন্ত্রী",
        "bn:art-৯৫:cl-৩:def-সুপ্রীম-কোর্ট",
        "bn:art-১০২:cl-৫:def-ব্যক্তি",
        "bn:art-৭ক:cl-১",
        "bn:art-১:body",
        "bn:preamble:p1",
        "bn:art-১৪৮:cl-২ক",
    ):
        if chunk_id not in by_id:
            errors.append(f"missing expected chunk {chunk_id}")

    art_58a = by_id.get("bn:art-৫৮ক:body")
    if art_58a and "পঞ্চদশ সংশোধন" not in (art_58a.get("footnotes") or {}).get("31", ""):
        errors.append("Article ৫৮ক child lost its omission footnote")
    art_7a = by_id.get("bn:art-৭ক:cl-১")
    if art_7a and "রাষ্ট্রদ্রোহিতা" not in art_7a["text"]:
        errors.append("Article ৭ক clause (১) child lost its continuation")
    money_bill = by_id.get("bn:art-৮১:cl-১:def-অর্থবিল")
    if money_bill and "(ক)" not in money_bill["text"]:
        errors.append("অর্থবিল definition child lost its subclauses")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Chunk the parsed Bengali constitution")
    parser.add_argument("--parsed", type=Path, default=DEFAULT_IN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    parsed = json.loads(args.parsed.read_text(encoding="utf-8"))
    chunked = chunk_bengali(parsed)
    errors = validate(parsed, chunked)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(chunked, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    stats = chunked["stats"]
    print(f"wrote {args.out}")
    print(
        "parents={parent_count} children={child_count} chunks={chunk_count} "
        "clauses={clause_child_count} definitions={definition_child_count} "
        "subclauses={subclause_child_count}".format(**stats)
    )
    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)
    print("validation ok")


if __name__ == "__main__":
    main()
