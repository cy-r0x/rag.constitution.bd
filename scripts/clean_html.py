#!/usr/bin/env python3
"""Collapse print-template whitespace in the saved constitution HTML."""

from __future__ import annotations

import re
from pathlib import Path

from bs4 import BeautifulSoup, NavigableString, Tag

ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "sources" / "html"
CLEAN_DIR = ROOT / "sources" / "html" / "cleaned"

SOURCES = (
    "act-print-367.en.html",
    "act-print-957.bn.html",
)

SPACE_RE = re.compile(r"[ \t\r\f\v\u00a0]+")
ZW_RE = re.compile(r"[\u200b\u200c\u200d]+")


def normalize_text(value: str, strip_zw: bool = False) -> str:
    value = value.replace("\xa0", " ")
    if strip_zw:
        value = ZW_RE.sub("", value)
    else:
        value = re.sub(r"[\u200b\u200c\u200d]+", " ", value)
    value = SPACE_RE.sub(" ", value)
    return value


def is_spacer(tag: Tag) -> bool:
    classes = tag.get("class") or []
    if tag.name in {"div", "p"} and any(c in classes for c in ("clbr", "na")):
        text = tag.get_text(" ", strip=True)
        return text == ""
    if tag.name == "p" and tag.get_text(" ", strip=True) == "":
        return True
    return False


def clean_tree(soup: BeautifulSoup, strip_zw: bool = False) -> None:
    for junk in soup.select("style, link, script, .no-print, #printh, .copy-right"):
        junk.decompose()

    for tag in list(soup.find_all(True)):
        if is_spacer(tag):
            tag.replace_with(NavigableString("\n"))

    for node in list(soup.find_all(string=True)):
        if not isinstance(node, NavigableString):
            continue
        cleaned = normalize_text(str(node), strip_zw=strip_zw)
        if cleaned.strip() == "":
            node.replace_with(NavigableString("\n" if "\n" in str(node) else " "))
        else:
            node.replace_with(NavigableString(cleaned))

    # Drop leftover empty wrappers that only contain whitespace.
    for tag in list(soup.find_all(["div", "span", "p"])):
        if tag.get("class") or tag.get("id") or tag.find(["img", "br", "hr", "table"]):
            continue
        if tag.get_text(strip=True) == "" and not tag.find(True):
            tag.decompose()


def serialize(soup: BeautifulSoup) -> str:
    html = soup.decode(formatter="minimal")
    lines = [raw.strip() for raw in html.splitlines() if raw.strip()]
    return "\n".join(lines) + "\n"


def clean_file(src: Path, dest: Path) -> None:
    soup = BeautifulSoup(src.read_text(encoding="utf-8", errors="replace"), "lxml")
    clean_tree(soup, strip_zw=src.name.endswith(".en.html"))
    dest.write_text(serialize(soup), encoding="utf-8")


def main() -> None:
    CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    for name in SOURCES:
        src = RAW_DIR / name
        dest = CLEAN_DIR / name
        clean_file(src, dest)
        raw_lines = src.read_text(encoding="utf-8", errors="replace").splitlines()
        clean_lines = dest.read_text(encoding="utf-8").splitlines()
        print(
            f"{name}: {len(raw_lines)} -> {len(clean_lines)} lines, "
            f"{src.stat().st_size} -> {dest.stat().st_size} bytes"
        )


if __name__ == "__main__":
    main()
