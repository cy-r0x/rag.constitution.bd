#!/usr/bin/env python3
"""Parse the Bengali constitution print HTML into a structured document tree."""

from __future__ import annotations

import argparse
import json
import re
from copy import deepcopy
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup, Tag

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HTML = ROOT / "sources" / "html" / "cleaned" / "act-print-957.bn.html"
DEFAULT_OUT = ROOT / "data" / "parsed" / "bn.json"
SOURCE_URL = "https://bdlaws.minlaw.gov.bd/act-print-957.html"

SPACE_RE = re.compile(r"[ \t\r\f\v\u00a0]+")
FOOTNOTE_MARK_RE = re.compile(r"\[fn:(\d+)\]")
BN_DIGITS = "০১২৩৪৫৬৭৮৯"
BN_ARTICLE_LETTER = "কখগ"
ARTICLE_NO_RE = re.compile(
    rf"^\s*(?:\[fn:\d+\]\s*)*\[?\s*([{BN_DIGITS}]+[{BN_ARTICLE_LETTER}]?)\s*[।৷]",
)
TITLE_ARTICLE_RE = re.compile(
    rf"^\s*([{BN_DIGITS}]+[{BN_ARTICLE_LETTER}]?)(?:\s|$|\[)",
)
PART_NO_RE = re.compile(r"(?:\[fn:\d+\]\s*)*(.+?)\s*ভাগ")
CHAPTER_NO_RE = re.compile(r"(?:\[fn:\d+\]\s*)*(.+?)\s*পরিচ্ছেদ")
CLAUSE_LINE_RE = re.compile(
    rf"^\s*(?:\[fn:\d+\]\s*)*\[?\s*\(([{BN_DIGITS}]+[{BN_ARTICLE_LETTER}]?)\)\s*"
)
CLAUSE_ANOMALY_RE = re.compile(
    rf"^\s*(?:\[fn:\d+\]\s*)*\[?\s*([{BN_DIGITS}]+)\(([{BN_ARTICLE_LETTER}])\)\s*"
)
PAREN_LABEL_RE = re.compile(
    r"^\s*(?:\[fn:\d+\]\s*)*\[?\s*\(([অ-ঔক-হ]{1,3})\)\s*"
)
PROVISO_LINE_RE = re.compile(
    r"^\s*(?:\[fn:\d+\]\s*)*\[?\s*(তবে(?:\s+আরও)?\s+শর্ত\s+থাকে\s+যে)"
)
QUOTE_TERM = r'(?:[“"]([^”"]+)[”"]|‘‘([^’]+)’’)'
DEFINITION_RE = re.compile(
    rf"^\s*(?:\[fn:\d+\]\s*)*\[?\s*{QUOTE_TERM}\s*(?:\([^)]*\))?\s*(অর্থ|বলিতে)"
)
INLINE_DEFINITION_RE = re.compile(
    rf"{QUOTE_TERM}\s*(অর্থ|বলিতে)"
)
TRAILING_OMISSION_RE = re.compile(
    r"^(.*[.;:।৷])((?:\s+\[fn:\d+\])*\s+\[\s*(?:\*\s*){3,}\])\s*$"
)
OMITTED_MARK_RE = re.compile(
    r"^\s*(?:\[fn:\d+\]\s*)*\[\s*(?:\*\s*){3,}\]\s*$"
)
OMITTED_TITLE_RE = re.compile(r"^\[?\s*বিলুপ্ত\s*\]?$")
ITEM_LABELS = {"অ", "আ", "ই", "ঈ", "উ", "ঊ", "ঋ", "এ", "ঐ", "ও", "ঔ"}
CLOSED_ENDINGS = ".;:,]–-।৷"
FINITE_VERB_RE = re.compile(
    r"(করিবেন|করিবে|হইবেন|হইবে|হইল|পারিবেন|পারিবে|যাইবেন|যাইবে|থাকিবেন|থাকিবে)"
)


def normalize_space(text: str) -> str:
    text = text.replace("\xa0", " ")
    text = SPACE_RE.sub(" ", text)
    return text.strip()


def footnote_ids_in(text: str) -> list[str]:
    seen: list[str] = []
    for match in FOOTNOTE_MARK_RE.finditer(text):
        fid = match.group(1)
        if fid not in seen:
            seen.append(fid)
    return seen


def replace_footnotes(tag: Tag) -> None:
    for footnote in tag.select("span.footnote"):
        number = normalize_space(footnote.get_text(" ", strip=True))
        footnote.replace_with(f" [fn:{number}] ")


def node_lines(tag: Tag) -> list[str]:
    clone = deepcopy(tag)
    replace_footnotes(clone)
    for block in clone.find_all(["p", "div", "br", "li"]):
        block.insert_before("\n")
        block.insert_after("\n")
    lines = [normalize_space(line) for line in clone.get_text(" ").splitlines()]
    merged: list[str] = []
    for line in lines:
        if not line:
            continue
        if merged and FOOTNOTE_MARK_RE.fullmatch(merged[-1]):
            merged[-1] = normalize_space(f"{merged[-1]} {line}")
        else:
            merged.append(line)
    return merged


def node_text(tag: Tag) -> str:
    return normalize_space(" ".join(node_lines(tag)))


def parse_endnotes(soup: BeautifulSoup) -> dict[str, str]:
    notes: dict[str, str] = {}
    for item in soup.select("li.footnoteList"):
        number_tag = item.find("sup")
        if number_tag is None:
            continue
        number = normalize_space(number_tag.get_text())
        number_tag.extract()
        notes[number] = normalize_space(item.get_text(" ", strip=True))
    return notes


def collect_inline_notes(tag: Tag) -> dict[str, str]:
    notes: dict[str, str] = {}
    for footnote in tag.select("span.footnote"):
        number = normalize_space(footnote.get_text(" ", strip=True))
        title = footnote.get("title")
        if number and title:
            notes[number] = normalize_space(title)
    return notes


def strip_footnote_prefix(text: str) -> str:
    return re.sub(r"^(?:\[fn:\d+\]\s*)+", "", text).strip()


def quoted_term(match: re.Match[str]) -> str:
    return match.group(1) or match.group(2)


def extract_article_no(body: str) -> str | None:
    match = ARTICLE_NO_RE.match(body)
    if match:
        return match.group(1)
    return None


def extract_title_article_no(title: str) -> str | None:
    match = TITLE_ARTICLE_RE.match(strip_footnote_prefix(title) or title)
    if match:
        return match.group(1)
    return None


def strip_article_heading(body: str, article_no: str | None) -> str:
    if not article_no:
        return body
    pattern = re.compile(
        rf"^\s*(?:\[fn:\d+\]\s*)*\[?\s*{re.escape(article_no)}\s*[।৷]\s*",
    )
    return pattern.sub("", body, count=1).strip()


def match_clause(line: str) -> tuple[str, str] | None:
    anomaly = CLAUSE_ANOMALY_RE.match(line)
    if anomaly:
        clause_no = f"{anomaly.group(1)}{anomaly.group(2)}"
        return clause_no, CLAUSE_ANOMALY_RE.sub("", line, count=1).strip()
    match = CLAUSE_LINE_RE.match(line)
    if match:
        return match.group(1), CLAUSE_LINE_RE.sub("", line, count=1).strip()
    return None


def parse_part_header(row: Tag) -> dict[str, Any] | None:
    group = row.select_one(".act-part-group")
    if group is None:
        return None
    number_text = node_text(group.select_one(".act-part-no"))
    name_text = node_text(group.select_one(".act-part-name"))
    match = PART_NO_RE.search(number_text)
    return {
        "part_no": match.group(1).strip() if match else number_text,
        "part_name": name_text,
        "part_label": number_text,
        "footnote_ids": footnote_ids_in(number_text + " " + name_text),
        "is_omitted": "বিলুপ্ত" in name_text,
    }


def parse_chapter_header(row: Tag) -> dict[str, Any] | None:
    group = row.select_one(".act-chapter-group")
    if group is None:
        return None
    number_text = node_text(group.select_one(".act-chapter-no"))
    name_text = node_text(group.select_one(".act-chapter-name"))
    match = CHAPTER_NO_RE.search(number_text)
    return {
        "chapter_no": match.group(1).strip() if match else number_text,
        "chapter_name": name_text,
        "chapter_label": number_text,
        "footnote_ids": footnote_ids_in(number_text + " " + name_text),
        "is_omitted": "বিলুপ্ত" in name_text,
    }


def new_clause(clause_no: str, text: str) -> dict[str, Any]:
    return {
        "clause_no": clause_no,
        "text": text,
        "subclauses": [],
        "items": [],
        "provisos": [],
        "definitions": [],
        "omitted": [],
        "continuation": "",
        "footnote_ids": footnote_ids_in(text),
    }


def new_subclause(label: str, text: str) -> dict[str, Any]:
    return {
        "label": label,
        "text": text,
        "items": [],
        "provisos": [],
        "omitted": [],
        "footnote_ids": footnote_ids_in(text),
    }


def new_omitted(text: str) -> dict[str, Any]:
    return {
        "text": text,
        "is_omitted": True,
        "footnote_ids": footnote_ids_in(text),
    }


def split_trailing_omission(text: str) -> tuple[str, str | None]:
    match = TRAILING_OMISSION_RE.match(text)
    if not match:
        return text, None
    return match.group(1).rstrip(), match.group(2).strip()


def new_item(label: str, text: str) -> dict[str, Any]:
    return {
        "label": label,
        "text": text,
        "footnote_ids": footnote_ids_in(text),
    }


def new_proviso(text: str, omitted: bool = False) -> dict[str, Any]:
    return {
        "text": text,
        "subclauses": [],
        "items": [],
        "continuation": "",
        "is_omitted": omitted,
        "footnote_ids": footnote_ids_in(text),
    }


def new_definition(term: str | None, text: str, omitted: bool = False) -> dict[str, Any]:
    return {
        "term": term,
        "text": text,
        "subclauses": [],
        "is_omitted": omitted,
        "footnote_ids": footnote_ids_in(text),
    }


def append_text(target: dict[str, Any], line: str) -> None:
    target["text"] = normalize_space(f"{target['text']} {line}")
    for fid in footnote_ids_in(line):
        if fid not in target["footnote_ids"]:
            target["footnote_ids"].append(fid)


def append_continuation(target: dict[str, Any], line: str) -> None:
    target["continuation"] = normalize_space(f"{target.get('continuation', '')} {line}")
    for fid in footnote_ids_in(line):
        if fid not in target["footnote_ids"]:
            target["footnote_ids"].append(fid)


def unit_is_open(text: str) -> bool:
    stripped = text.rstrip()
    if not stripped:
        return True
    if OMITTED_MARK_RE.match(stripped):
        return False
    return stripped[-1] not in CLOSED_ENDINGS


def is_same_unit_wrap(previous: str, line: str, current_kind: str | None = None) -> bool:
    if not unit_is_open(previous):
        return False
    # Bengali often puts the main verb after a list. If a subclause/item is
    # open only because the source omitted closing punctuation, a following
    # finite-verb line is the parent continuation, not a wrap of that unit.
    if current_kind in {"subclause", "item"} and FINITE_VERB_RE.search(line):
        return False
    return True


def classify_paren_label(label: str) -> str | None:
    if label in ITEM_LABELS:
        return "item"
    if re.fullmatch(r"[ক-হ]{1,3}", label):
        return "letter"
    return None


def split_body(lines: list[str], article_no: str | None) -> dict[str, Any]:
    empty = {
        "intro": "",
        "continuation": "",
        "clauses": [],
        "subclauses": [],
        "items": [],
        "provisos": [],
        "definitions": [],
        "omitted": [],
    }
    if not lines:
        return empty

    working = list(lines)
    working[0] = strip_article_heading(working[0], article_no)
    if working[0] == "":
        working = working[1:]

    intro_parts: list[str] = []
    clauses: list[dict[str, Any]] = []
    article_subclauses: list[dict[str, Any]] = []
    article_items: list[dict[str, Any]] = []
    article_provisos: list[dict[str, Any]] = []
    article_definitions: list[dict[str, Any]] = []
    article_omitted: list[dict[str, Any]] = []
    article_continuation = ""

    current_clause: dict[str, Any] | None = None
    current_subclause: dict[str, Any] | None = None
    current_item: dict[str, Any] | None = None
    current_proviso: dict[str, Any] | None = None
    current_definition: dict[str, Any] | None = None
    pending_omitted: dict[str, Any] | None = None
    pending_omitted_tail: str | None = None
    pending_omitted_as_proviso = False
    in_definitions = article_no == "১৫২"

    def letter_list() -> list[dict[str, Any]]:
        if current_definition is not None:
            return current_definition["subclauses"]
        if current_proviso is not None:
            return current_proviso["subclauses"]
        if current_clause is not None:
            return current_clause["subclauses"]
        return article_subclauses

    def item_list() -> list[dict[str, Any]]:
        if current_subclause is not None:
            return current_subclause["items"]
        if current_proviso is not None:
            return current_proviso["items"]
        if current_clause is not None:
            return current_clause["items"]
        return article_items

    def definition_list() -> list[dict[str, Any]]:
        if current_clause is not None:
            return current_clause["definitions"]
        return article_definitions

    def deepest() -> dict[str, Any] | None:
        if current_item is not None:
            return current_item
        if current_subclause is not None:
            return current_subclause
        if current_proviso is not None:
            return current_proviso
        if current_definition is not None:
            return current_definition
        if current_clause is not None:
            return current_clause
        return None

    def deepest_kind() -> str | None:
        if current_item is not None:
            return "item"
        if current_subclause is not None:
            return "subclause"
        if current_proviso is not None:
            return "proviso"
        if current_definition is not None:
            return "definition"
        if current_clause is not None:
            return "clause"
        return None

    def parent_for_continuation() -> dict[str, Any] | None:
        if current_item is not None and current_subclause is not None:
            return current_subclause
        if current_item is not None and current_proviso is not None:
            return current_proviso
        if current_item is not None and current_clause is not None:
            return current_clause
        if current_subclause is not None and current_proviso is not None:
            return current_proviso
        if current_subclause is not None and current_definition is not None:
            return current_definition
        if current_subclause is not None and current_clause is not None:
            return current_clause
        if current_proviso is not None and current_clause is not None:
            return current_clause
        return current_clause

    def reset_below_clause() -> None:
        nonlocal current_subclause, current_item, current_proviso, current_definition
        current_subclause = None
        current_item = None
        current_proviso = None
        current_definition = None

    def proviso_bucket() -> list[dict[str, Any]]:
        if current_subclause is not None:
            return current_subclause["provisos"]
        if current_clause is not None:
            return current_clause["provisos"]
        return article_provisos

    def flush_pending_omitted(as_proviso: bool) -> None:
        nonlocal pending_omitted, pending_omitted_tail, pending_omitted_as_proviso
        stub_text = pending_omitted_tail
        stub = pending_omitted
        pending_omitted = None
        pending_omitted_tail = None
        pending_omitted_as_proviso = False
        if stub is None and stub_text is None:
            return
        if stub is None:
            stub = new_omitted(stub_text or "")
        if as_proviso:
            proviso_bucket().append(new_proviso(stub["text"], omitted=True))
            return
        if current_subclause is not None:
            current_subclause["omitted"].append(stub)
        elif current_clause is not None:
            current_clause["omitted"].append(stub)
        else:
            article_omitted.append(stub)

    def attach_same_line_item(subclause: dict[str, Any]) -> None:
        nonlocal current_item
        rest = subclause["text"]
        item_match = PAREN_LABEL_RE.match(rest)
        if not item_match or classify_paren_label(item_match.group(1)) != "item":
            return
        subclause["text"] = ""
        subclause["footnote_ids"] = []
        current_item = new_item(
            item_match.group(1),
            PAREN_LABEL_RE.sub("", rest, count=1).strip(),
        )
        subclause["items"].append(current_item)

    for line in working:
        clause_parsed = match_clause(line)
        proviso_match = PROVISO_LINE_RE.match(line)
        definition_match = DEFINITION_RE.match(line)
        omitted_def = in_definitions and OMITTED_MARK_RE.match(line)
        paren_match = PAREN_LABEL_RE.match(line)
        paren_kind = None
        if paren_match and clause_parsed is None:
            paren_kind = classify_paren_label(paren_match.group(1))

        if pending_omitted is not None or pending_omitted_tail is not None:
            flush_pending_omitted(
                as_proviso=pending_omitted_as_proviso
                or (bool(proviso_match) and not omitted_def)
            )

        if clause_parsed:
            clause_no, clause_text = clause_parsed
            current_clause = new_clause(clause_no, clause_text)
            head, omitted_tail = split_trailing_omission(current_clause["text"])
            if omitted_tail:
                current_clause["text"] = head
                current_clause["footnote_ids"] = footnote_ids_in(head)
            clauses.append(current_clause)
            reset_below_clause()
            in_definitions = article_no == "১৫২" and current_clause["clause_no"] == "১"
            if omitted_tail:
                pending_omitted_tail = omitted_tail
            continue

        if proviso_match:
            current_proviso = new_proviso(line)
            current_item = None
            current_definition = None
            if current_subclause is not None:
                current_subclause["provisos"].append(current_proviso)
            elif current_clause is not None:
                current_clause["provisos"].append(current_proviso)
            else:
                article_provisos.append(current_proviso)
            current_subclause = None
            continue

        if definition_match or omitted_def:
            term = quoted_term(definition_match) if definition_match else None
            current_definition = new_definition(term, line, omitted=bool(omitted_def))
            definition_list().append(current_definition)
            current_subclause = None
            current_item = None
            in_definitions = True
            continue

        if OMITTED_MARK_RE.match(line):
            pending_omitted = new_omitted(line)
            pending_omitted_as_proviso = current_proviso is not None
            current_item = None
            current_proviso = None
            continue

        if paren_kind == "letter":
            new_label = paren_match.group(1)
            outer_letters = []
            if current_definition is not None:
                outer_letters = current_definition["subclauses"]
            elif current_clause is not None:
                outer_letters = current_clause["subclauses"]
            else:
                outer_letters = article_subclauses
            if (
                current_proviso is not None
                and outer_letters
                and new_label > outer_letters[-1]["label"]
            ):
                current_proviso = None
            current_subclause = new_subclause(
                new_label,
                PAREN_LABEL_RE.sub("", line, count=1).strip(),
            )
            head, omitted_tail = split_trailing_omission(current_subclause["text"])
            if omitted_tail:
                current_subclause["text"] = head
                current_subclause["footnote_ids"] = footnote_ids_in(head)
            letter_list().append(current_subclause)
            current_item = None
            attach_same_line_item(current_subclause)
            if omitted_tail:
                pending_omitted_tail = omitted_tail
            continue

        if paren_kind == "item":
            current_item = new_item(
                paren_match.group(1),
                PAREN_LABEL_RE.sub("", line, count=1).strip(),
            )
            item_list().append(current_item)
            continue

        current = deepest()
        if current is not None and is_same_unit_wrap(current["text"], line, deepest_kind()):
            append_text(current, line)
            continue

        parent = parent_for_continuation()
        if current is not None and parent is not None and current is not parent:
            append_continuation(parent, line)
            current_item = None
            current_subclause = None
            continue

        if current is not None and current_clause is None and (
            article_subclauses or article_items or article_provisos
        ):
            article_continuation = normalize_space(f"{article_continuation} {line}")
            current_item = None
            current_subclause = None
            continue

        if current_clause is not None:
            append_text(current_clause, line)
        else:
            intro_parts.append(line)

    flush_pending_omitted(as_proviso=False)

    intro = normalize_space(" ".join(intro_parts))
    structure = {
        "intro": intro,
        "continuation": article_continuation,
        "clauses": clauses,
        "subclauses": article_subclauses,
        "items": article_items,
        "provisos": article_provisos,
        "definitions": article_definitions,
        "omitted": article_omitted,
    }
    attach_inline_definitions(structure, article_no)
    return structure


def attach_inline_definitions(structure: dict[str, Any], article_no: str | None) -> None:
    if article_no == "১৫২":
        return
    for clause in structure["clauses"]:
        match = INLINE_DEFINITION_RE.search(clause["text"])
        if not match or clause["definitions"]:
            continue
        lead = clause["text"][: match.start()].strip()
        definition = new_definition(quoted_term(match), clause["text"][match.start() :].strip())
        definition["subclauses"] = clause["subclauses"]
        clause["text"] = lead
        clause["subclauses"] = []
        clause["definitions"].append(definition)
        clause["footnote_ids"] = footnote_ids_in(lead)


def recover_omitted_article_no(
    title: str,
    body: str,
    chapter: dict[str, Any] | None,
    part: dict[str, Any] | None,
) -> tuple[str | None, str]:
    article_no = extract_article_no(body)
    if article_no:
        return article_no, "article"

    title_no = extract_title_article_no(title)
    if title_no:
        return title_no, "article"

    omitted_title = bool(OMITTED_TITLE_RE.match(strip_footnote_prefix(title) or title))
    if chapter and (chapter.get("is_omitted") or omitted_title):
        return None, "omitted_chapter"
    if part and (part.get("is_omitted") or omitted_title):
        return None, "omitted_part"
    if omitted_title:
        return None, "omitted"
    return None, "article"


def parse_preamble(soup: BeautifulSoup) -> dict[str, Any]:
    section = None
    for candidate in soup.select("section"):
        if "প্রস্তাবনা" in candidate.get_text(" ", strip=True):
            section = candidate
            break
    if section is None:
        raise ValueError("Preamble section not found")

    lines = node_lines(section)
    invocation: list[str] = []
    paragraphs: list[str] = []
    seen_preamble = False
    for line in lines:
        if line.startswith("প্রস্তাবনা"):
            seen_preamble = True
            continue
        if seen_preamble:
            paragraphs.append(line)
        else:
            invocation.append(line)

    text_parts = invocation + paragraphs
    text = "\n".join(text_parts)
    notes = collect_inline_notes(section)
    return {
        "id": "bn:preamble",
        "kind": "preamble",
        "invocation": invocation,
        "paragraphs": paragraphs,
        "text": text,
        "footnote_ids": footnote_ids_in(text),
        "footnotes": notes,
    }


def parse_articles(soup: BeautifulSoup) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    parts: list[dict[str, Any]] = []
    articles: list[dict[str, Any]] = []
    current_part: dict[str, Any] | None = None
    current_chapter: dict[str, Any] | None = None

    for row in soup.select("div.row.lineremoves"):
        part = parse_part_header(row)
        if part:
            current_part = part
            current_chapter = None
            parts.append(
                {
                    "part_no": part["part_no"],
                    "part_name": part["part_name"],
                    "is_omitted": part["is_omitted"],
                    "footnote_ids": part["footnote_ids"],
                    "chapters": [],
                    "article_ids": [],
                }
            )

        chapter = parse_chapter_header(row)
        if chapter:
            current_chapter = chapter
            if parts:
                parts[-1]["chapters"].append(
                    {
                        "chapter_no": chapter["chapter_no"],
                        "chapter_name": chapter["chapter_name"],
                        "is_omitted": chapter["is_omitted"],
                        "footnote_ids": chapter["footnote_ids"],
                    }
                )

        head = row.select_one(".txt-head")
        body = row.select_one(".txt-details")
        if head is None or body is None:
            continue

        title = node_text(head)
        body_lines = node_lines(body)
        body_text = normalize_space(" ".join(body_lines))
        inline_notes = collect_inline_notes(head)
        inline_notes.update(collect_inline_notes(body))
        article_no, kind = recover_omitted_article_no(
            title, body_text, current_chapter, current_part
        )
        is_omitted = kind != "article" or (
            OMITTED_TITLE_RE.match(strip_footnote_prefix(title) or title) is not None
        )
        if "বিলুপ্ত" in title:
            is_omitted = True

        structure = split_body(body_lines, article_no)
        if article_no:
            article_id = f"bn:art-{article_no}"
        elif kind == "omitted_chapter" and current_chapter:
            article_id = f"bn:omitted-ch-{current_chapter['chapter_no']}"
        elif kind == "omitted_part" and current_part:
            article_id = f"bn:omitted-part-{current_part['part_no']}"
        else:
            article_id = f"bn:row-{len(articles) + 1}"
        citation = f"অনুচ্ছেদ {article_no}" if article_no else title

        record = {
            "id": article_id,
            "kind": kind if is_omitted else "article",
            "language": "bn",
            "part_no": current_part["part_no"] if current_part else None,
            "part_name": current_part["part_name"] if current_part else None,
            "chapter_no": current_chapter["chapter_no"] if current_chapter else None,
            "chapter_name": current_chapter["chapter_name"] if current_chapter else None,
            "article_no": article_no,
            "article_title": title,
            "citation": citation,
            "text": body_text,
            "intro": structure["intro"],
            "continuation": structure["continuation"],
            "clauses": structure["clauses"],
            "subclauses": structure["subclauses"],
            "items": structure["items"],
            "provisos": structure["provisos"],
            "definitions": structure["definitions"],
            "omitted": structure["omitted"],
            "footnote_ids": footnote_ids_in(title + " " + body_text),
            "footnotes": inline_notes,
            "is_omitted": is_omitted,
            "source_url": SOURCE_URL,
        }
        articles.append(record)
        if parts:
            parts[-1]["article_ids"].append(article_id)
            if current_chapter and kind == "omitted_chapter" and parts[-1]["chapters"]:
                parts[-1]["chapters"][-1]["is_omitted"] = True

    return parts, articles


def parse_bengali(html_path: Path) -> dict[str, Any]:
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8"), "lxml")
    title_tag = soup.find("h3")
    title = node_text(title_tag) if title_tag else ""
    endnotes = parse_endnotes(soup)
    preamble = parse_preamble(soup)
    parts, articles = parse_articles(soup)

    footnotes = dict(endnotes)
    footnotes.update(preamble.get("footnotes") or {})
    for article in articles:
        footnotes.update(article.get("footnotes") or {})

    return {
        "doc_id": "bd-constitution-bn",
        "language": "bn",
        "title": title,
        "source_url": SOURCE_URL,
        "source_file": str(html_path.relative_to(ROOT)),
        "preamble": preamble,
        "parts": parts,
        "articles": articles,
        "footnotes": footnotes,
        "stats": {
            "part_count": len(parts),
            "chapter_count": sum(len(part["chapters"]) for part in parts),
            "article_count": len(articles),
            "omitted_count": sum(1 for article in articles if article["is_omitted"]),
            "clause_count": sum(len(article["clauses"]) for article in articles),
            "definition_count": sum(
                len(article.get("definitions") or [])
                + sum(len(clause.get("definitions") or []) for clause in article["clauses"])
                for article in articles
            ),
            "omitted_stub_count": sum(
                len(article.get("omitted") or [])
                + sum(1 for proviso in article.get("provisos") or [] if proviso.get("is_omitted"))
                + sum(len(clause.get("omitted") or []) for clause in article["clauses"])
                + sum(
                    1
                    for clause in article["clauses"]
                    for proviso in clause.get("provisos") or []
                    if proviso.get("is_omitted")
                )
                + sum(len(sub.get("omitted") or []) for sub in article.get("subclauses") or [])
                + sum(
                    1
                    for sub in article.get("subclauses") or []
                    for proviso in sub.get("provisos") or []
                    if proviso.get("is_omitted")
                )
                + sum(
                    len(sub.get("omitted") or [])
                    for clause in article["clauses"]
                    for sub in clause.get("subclauses") or []
                )
                + sum(
                    1
                    for clause in article["clauses"]
                    for sub in clause.get("subclauses") or []
                    for proviso in sub.get("provisos") or []
                    if proviso.get("is_omitted")
                )
                for article in articles
            ),
            "footnote_count": len(endnotes),
        },
    }


def article_terms(article: dict[str, Any] | None) -> list[str | None]:
    terms: list[str | None] = []
    if not article:
        return terms
    terms.extend(d.get("term") for d in article.get("definitions") or [])
    for clause in article.get("clauses") or []:
        terms.extend(d.get("term") for d in clause.get("definitions") or [])
    return terms


def validate(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    stats = doc["stats"]
    if stats["part_count"] != 13:
        errors.append(f"expected 13 parts, got {stats['part_count']}")
    if stats["chapter_count"] != 14:
        errors.append(f"expected 14 chapters, got {stats['chapter_count']}")
    if stats["article_count"] != 170:
        errors.append(f"expected 170 article rows, got {stats['article_count']}")
    if stats["footnote_count"] != 107:
        errors.append(f"expected 107 footnotes, got {stats['footnote_count']}")

    numbered = [a["article_no"] for a in doc["articles"] if a["article_no"]]
    duplicates = sorted({n for n in numbered if numbered.count(n) > 1})
    if duplicates:
        errors.append(f"duplicate article numbers: {duplicates}")

    missing = [a["id"] for a in doc["articles"] if not a["is_omitted"] and not a["article_no"]]
    if missing:
        errors.append(f"live articles missing numbers: {missing}")

    expected = {"১", "২ক", "৭খ", "৩২", "৫৮ক", "৯২ক", "১৫২", "১৫৩"}
    found = set(numbered)
    absent = sorted(expected - found)
    if absent:
        errors.append(f"missing expected articles: {absent}")

    if len(doc["preamble"]["paragraphs"]) < 5:
        errors.append(
            f"expected at least 5 preamble paragraphs, got {len(doc['preamble']['paragraphs'])}"
        )

    art_7a = next((a for a in doc["articles"] if a["article_no"] == "৭ক"), None)
    if art_7a is None or [c["clause_no"] for c in art_7a["clauses"]] != ["১", "২", "৩"]:
        errors.append("Article ৭ক clauses were not parsed as (১), (২), (৩)")
    elif "রাষ্ট্রদ্রোহিতা" not in (art_7a["clauses"][0].get("continuation") or ""):
        errors.append("Article ৭ক clause (১) continuation was not recovered")

    art_39 = next((a for a in doc["articles"] if a["article_no"] == "৩৯"), None)
    if art_39 is None or "নিশ্চয়তা দান করা হইল" not in (art_39["clauses"][1].get("continuation") or ""):
        errors.append("Article ৩৯ clause (২) continuation was not recovered")
    elif "নিশ্চয়তা দান করা হইল" in (art_39["clauses"][1]["subclauses"][-1].get("text") or ""):
        errors.append("Article ৩৯ clause (২) continuation was glued to the last subclause")

    art_66 = next((a for a in doc["articles"] if a["article_no"] == "৬৬"), None)
    clause_2a = None
    if art_66:
        clause_2a = next((c for c in art_66["clauses"] if c["clause_no"] == "২ক"), None)
    if clause_2a is None or [s["label"] for s in clause_2a.get("subclauses") or []] != ["ক", "খ"]:
        errors.append("Article ৬৬ clause (২ক) subclauses were not nested")

    art_102 = next((a for a in doc["articles"] if a["article_no"] == "১০২"), None)
    try:
        item_a = art_102["clauses"][1]["subclauses"][0]["items"][0]["text"]
        item_aa = art_102["clauses"][1]["subclauses"][0]["items"][1]["text"]
        sub_102_k_cont = art_102["clauses"][1]["subclauses"][0].get("continuation") or ""
    except (TypeError, KeyError, IndexError):
        item_a = ""
        item_aa = ""
        sub_102_k_cont = ""
    if "বিরত রাখিবার" not in item_a:
        errors.append("Article ১০২ nested item (অ) was not recovered")
    elif "উক্ত বিভাগ আদেশদান করিতে পারিবেন" not in sub_102_k_cont:
        errors.append("Article ১০২ subclause (ক) continuation was not recovered")
    elif "উক্ত বিভাগ আদেশদান করিতে পারিবেন" in item_aa:
        errors.append("Article ১০২ continuation was glued to nested item (আ)")

    art_152 = next((a for a in doc["articles"] if a["article_no"] == "১৫২"), None)
    defs = []
    if art_152 and art_152["clauses"]:
        defs = art_152["clauses"][0].get("definitions") or []
    terms = [d.get("term") for d in defs if d.get("term")]
    if "অধিবেশন" not in terms or "বৈঠক" not in terms:
        errors.append("Article ১৫২ definitions অধিবেশন/বৈঠক were not split")
    elif "শৃঙ্খলা-বাহিনী" not in terms:
        errors.append("Article ১৫২ definitions were not split")
    elif "অধিবেশন" in (art_152["clauses"][0].get("text") or "") or "বৈঠক" in (
        art_152["clauses"][0].get("continuation") or ""
    ):
        errors.append("Article ১৫২ অধিবেশন/বৈঠক leaked into clause text or continuation")
    else:
        disciplined = next(d for d in defs if d.get("term") == "শৃঙ্খলা-বাহিনী")
        if [s["label"] for s in disciplined.get("subclauses") or []] != ["ক", "খ", "গ"]:
            errors.append("Article ১৫২ শৃঙ্খলা-বাহিনী subclauses were not nested")
        if any("জেলা-বিচারক" in (s.get("text") or "") for s in disciplined.get("subclauses") or []):
            errors.append("Article ১৫২ definition (গ) swallowed later definitions")

    omitted_ids = {a["id"] for a in doc["articles"] if a["is_omitted"]}
    if "bn:omitted-ch-২ক" not in omitted_ids or "bn:omitted-part-ষষ্ঠ ক" not in omitted_ids:
        errors.append("omitted chapter/part rows are missing stable ids")
    if "bn:art-৫৮ক" not in omitted_ids or "bn:art-৯২ক" not in omitted_ids:
        errors.append("omitted articles ৫৮ক/৯২ক are missing stable ids")

    live_omitted_chapters = [
        (part["part_no"], chapter["chapter_no"])
        for part in doc["parts"]
        for chapter in part["chapters"]
        if chapter["is_omitted"] and chapter["chapter_no"] != "২ক"
    ]
    if live_omitted_chapters:
        errors.append(f"live chapters marked omitted: {live_omitted_chapters}")

    art_67 = next((a for a in doc["articles"] if a["article_no"] == "৬৭"), None)
    clause_67 = art_67["clauses"][0] if art_67 and art_67["clauses"] else None
    if clause_67 is None or [s["label"] for s in clause_67["subclauses"]] != ["ক", "খ", "গ", "ঘ", "ঙ"]:
        errors.append("Article ৬৭ clause (১) subclauses were not kept after the proviso")
    elif not clause_67["subclauses"][0].get("provisos"):
        errors.append("Article ৬৭ subclause (ক) proviso was not attached")

    art_70 = next((a for a in doc["articles"] if a["article_no"] == "৭০"), None)
    if art_70 is None or "আসন শূন্য হইবে" not in (art_70.get("continuation") or ""):
        errors.append("Article ৭০ continuation was not recovered")
    elif "আসন শূন্য হইবে" in (art_70.get("intro") or ""):
        errors.append("Article ৭০ continuation leaked into the intro")

    art_7a_clause = art_7a["clauses"][0] if art_7a and art_7a["clauses"] else None
    if art_7a_clause and "রাষ্ট্রদ্রোহিতা" in (art_7a_clause.get("text") or ""):
        errors.append("Article ৭ক clause (১) continuation leaked into clause text")

    art_142 = next((a for a in doc["articles"] if a["article_no"] == "১৪২"), None)
    if art_142 is None or [s["label"] for s in art_142["subclauses"]] != ["ক", "খ"]:
        errors.append("Article ১৪২ subclauses (ক) and (খ) were not parsed at article level")
    elif not art_142["subclauses"][0].get("provisos"):
        errors.append("Article ১৪২ subclause (ক) proviso was not attached")
    else:
        proviso_items = art_142["subclauses"][0]["provisos"][0].get("items") or []
        if [item["label"] for item in proviso_items] != ["অ", "আ"]:
            errors.append("Article ১৪২ proviso items (অ) and (আ) were not nested")

    art_88 = next((a for a in doc["articles"] if a["article_no"] == "৮৮"), None)
    sub_88_b = None
    if art_88:
        sub_88_b = next((s for s in art_88.get("subclauses") or [] if s["label"] == "খ"), None)
    if sub_88_b is None or [item["label"] for item in sub_88_b.get("items") or []] != [
        "অ", "আ", "ই", "ঈ", "উ"
    ]:
        errors.append("Article ৮৮ subclause (খ) nested items were not recovered")

    if doc["title"] != "গণপ্রজাতন্ত্রী বাংলাদেশের সংবিধান":
        errors.append(f"title does not match the official wording: {doc['title']!r}")

    expected_defs = {
        "৫৮": "মন্ত্রী",
        "৭৩ক": "মন্ত্রী",
        "৮১": "অর্থবিল",
        "৯৫": "সুপ্রীম কোর্ট",
        "১০২": "ব্যক্তি",
        "১৫২": "অধিবেশন",
    }
    for article_no, term in expected_defs.items():
        art = next((a for a in doc["articles"] if a["article_no"] == article_no), None)
        if term not in article_terms(art):
            errors.append(f"Article {article_no} definition {term!r} was not split")

    art_81 = next((a for a in doc["articles"] if a["article_no"] == "৮১"), None)
    money_bill = None
    if art_81 and art_81["clauses"]:
        money_bill = next(
            (d for d in art_81["clauses"][0].get("definitions") or [] if d.get("term") == "অর্থবিল"),
            None,
        )
    if money_bill is None or [s["label"] for s in money_bill.get("subclauses") or []] != [
        "ক", "খ", "গ", "ঘ", "ঙ", "চ"
    ]:
        errors.append("Article ৮১ অর্থবিল definition subclauses were not nested")

    def glued_omission(text: str) -> bool:
        return bool(re.search(r"[.;:।৷]\s+(?:\[fn:\d+\]\s*)*\[\s*(?:\*\s*){3,}\]\s*$", text or ""))

    art_25 = next((a for a in doc["articles"] if a["article_no"] == "২৫"), None)
    if (
        art_25 is None
        or not art_25["subclauses"][-1].get("omitted")
        or glued_omission(art_25["subclauses"][-1]["text"])
    ):
        errors.append("Article ২৫ omitted stub was not kept as its own unit")

    art_63 = next((a for a in doc["articles"] if a["article_no"] == "৬৩"), None)
    if art_63 is None or not art_63["clauses"][0].get("omitted") or glued_omission(art_63["clauses"][0]["text"]):
        errors.append("Article ৬৩ omitted clauses were not kept as their own stub")

    art_66_clause_2 = next((c for c in (art_66 or {}).get("clauses") or [] if c["clause_no"] == "২"), None)
    sub_66_d = next((s for s in (art_66_clause_2 or {}).get("subclauses") or [] if s["label"] == "ঘ"), None)
    if sub_66_d is None or not sub_66_d.get("omitted") or glued_omission(sub_66_d["text"]):
        errors.append("Article ৬৬ omitted subclause stub was not kept as its own unit")

    art_148 = next((a for a in doc["articles"] if a["article_no"] == "১৪৮"), None)
    if art_148 is None or [c["clause_no"] for c in art_148.get("clauses") or []] != ["১", "২", "২ক", "৩"]:
        errors.append("Article ১৪৮ clauses, including the [২(ক) anomaly, were not parsed")
    elif not art_148["clauses"][0].get("omitted") or glued_omission(art_148["clauses"][0]["text"]):
        errors.append("Article ১৪৮ omitted clause stub was not kept as its own unit")

    art_141a = next((a for a in doc["articles"] if a["article_no"] == "১৪১ক"), None)
    provisos_141a = art_141a["clauses"][0].get("provisos") if art_141a and art_141a["clauses"] else []
    if [bool(p.get("is_omitted")) for p in provisos_141a] != [False, True]:
        errors.append("Article ১৪১ক live proviso and omitted proviso were not kept in source order")

    art_17 = next((a for a in doc["articles"] if a["article_no"] == "১৭"), None)
    if art_17 is None or "কার্যকর ব্যবস্থা গ্রহণ করিবেন" not in (art_17.get("continuation") or ""):
        errors.append("Article ১৭ continuation was not recovered")
    elif any("কার্যকর ব্যবস্থা গ্রহণ করিবেন" in s["text"] for s in art_17.get("subclauses") or []):
        errors.append("Article ১৭ continuation was glued to the last subclause")

    art_29 = next((a for a in doc["articles"] if a["article_no"] == "২৯"), None)
    clause_29 = art_29["clauses"][2] if art_29 and len(art_29.get("clauses") or []) > 2 else None
    if clause_29 is None or "রাষ্ট্রকে নিবৃত্ত করিবে না" not in (clause_29.get("continuation") or ""):
        errors.append("Article ২৯ clause (৩) continuation was not recovered")

    art_87 = next((a for a in doc["articles"] if a["article_no"] == "৮৭"), None)
    clause_87 = art_87["clauses"][1] if art_87 and len(art_87.get("clauses") or []) > 1 else None
    if clause_87 is None or "প্রদর্শিত হইবে" not in (clause_87.get("continuation") or ""):
        errors.append("Article ৮৭ clause (২) continuation was not recovered")
    return errors


def main() -> None:
    parser = argparse.ArgumentParser(description="Parse the Bengali constitution HTML")
    parser.add_argument("--html", type=Path, default=DEFAULT_HTML)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()

    doc = parse_bengali(args.html)
    errors = validate(doc)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    stats = doc["stats"]
    print(f"wrote {args.out}")
    print(
        "parts={part_count} chapters={chapter_count} articles={article_count} "
        "omitted={omitted_count} clauses={clause_count} definitions={definition_count} "
        "omitted_stubs={omitted_stub_count} footnotes={footnote_count}".format(**stats)
    )
    if errors:
        print("VALIDATION FAILED")
        for error in errors:
            print(" -", error)
        raise SystemExit(1)
    print("validation ok")


if __name__ == "__main__":
    main()
