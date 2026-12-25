"""Generate cited answers, omitted-provision answers, and refusals."""

from __future__ import annotations

import re
from typing import Any

from retrieve.common import OMITTED_QUERY_RE, footnote_text, has_bengali
from retrieve.ollama import ollama_chat


def hit_citation(hit: dict[str, Any]) -> str:
    citation = hit["parent_citation"] or hit["citation"]
    if citation in {"[OMITTED]", "[Omitted]", "[ বিলুপ্ত]", "[বিলুপ্ত]"}:
        return hit.get("chapter_name") or hit.get("part_name") or citation
    return citation


def clean_omitted_text(text: str) -> str:
    text = re.sub(r"\[fn:\d+\]", "", text or "")
    text = text.replace("[***]", " ").replace("[* * *]", " ")
    return " ".join(text.split())


def omitted_excerpt(hit: dict[str, Any]) -> str:
    parts = [
        clean_omitted_text(hit.get("parent_text") or hit.get("text") or ""),
        footnote_text(hit.get("footnotes")),
        footnote_text(hit.get("parent_footnotes")),
    ]
    if hit.get("is_omitted") and not hit.get("article_no"):
        chapter = (hit.get("chapter_name") or "").split("[", 1)[0].strip()
        part = (hit.get("part_name") or "").split("[", 1)[0].strip() or (hit.get("part_name") or "")
        parts = [chapter, part, *parts]
    text = " ".join(part for part in parts if part)
    notes = " ".join(
        part
        for part in (
            footnote_text(hit.get("footnotes")),
            footnote_text(hit.get("parent_footnotes")),
        )
        if part
    )
    if notes:
        return notes
    note = re.search(
        r"(omitted by .+|[^।]{0,120}বিলুপ্ত)",
        text,
        re.IGNORECASE,
    )
    if note:
        return note.group(1).strip(" .]")
    if has_bengali(text) or has_bengali(hit_citation(hit)):
        return "বিলুপ্ত"
    return "omitted"


def omitted_messages(query: str, hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    excerpts = []
    for hit in hits:
        if not hit.get("is_omitted"):
            continue
        excerpts.append(f"{hit_citation(hit)}: {omitted_excerpt(hit)}")
    excerpt_text = "\n".join(excerpts) or omitted_excerpt(hits[0])
    if has_bengali(query):
        return [
            {
                "role": "system",
                "content": (
                    "The retrieved Constitution excerpt is an omitted provision.\n"
                    "Say that the provision is omitted.\n"
                    "If the excerpt names an amendment, include that amendment.\n"
                    "Do not say the provision is in force.\n"
                    "Do not invent other law.\n"
                    "Do not copy the excerpt. Write a short Bengali sentence.\n"
                    "One or two sentences in Bengali."
                ),
            },
            {
                "role": "user",
                "content": (
                    "উদাহরণ প্রশ্ন: অনুচ্ছেদ ৯২ক কী বলে?\n"
                    "উদাহরণ অংশ: অনুচ্ছেদ ৯২ক [বিলুপ্ত] সংবিধান (দ্বাদশ সংশোধন) আইন, ১৯৯১-এর ১০ ধারাবলে বিলুপ্ত।\n"
                    "উদাহরণ উত্তর: অনুচ্ছেদ ৯২ক বিলুপ্ত। এটি সংবিধান (দ্বাদশ সংশোধন) আইন, ১৯৯১-এর ১০ ধারাবলে বিলুপ্ত করা হয়েছে।\n\n"
                    f"প্রশ্ন: {query}\n"
                    f"অংশ: {excerpt_text}\n"
                    "উত্তর:"
                ),
            },
        ]
    return [
        {
            "role": "system",
            "content": (
                "The retrieved Constitution excerpt is an omitted provision.\n"
                "Say that the provision is omitted.\n"
                "If the excerpt names an amendment, include that amendment.\n"
                "Do not say the provision is in force, banned, or not allowed.\n"
                "Do not invent other law.\n"
                "If several omitted provisions are listed, name each one.\n"
                "Keep each amendment with the provision it belongs to.\n"
                "One or two sentences."
            ),
        },
        {
            "role": "user",
            "content": (
                "Example question: What does Article 92A say?\n"
                "Example excerpt: Article 92A [Omitted] omitted by section 10 of the Constitution (Twelfth Amendment) Act, 1991.\n"
                "Example answer: Article 92A is omitted by section 10 of the Constitution (Twelfth Amendment) Act, 1991.\n\n"
                f"Question: {query}\n"
                f"Excerpt: {excerpt_text}\n"
                "Answer:"
            ),
        },
    ]


def refusal_messages(query: str) -> list[dict[str, str]]:
    if has_bengali(query):
        return [
            {
                "role": "system",
                "content": (
                    "You answer only questions about the Constitution of Bangladesh.\n"
                    "No relevant excerpts from that Constitution were retrieved.\n"
                    "Refuse the question. Do not answer it.\n"
                    "Write one short refusal in Bengali."
                ),
            },
            {
                "role": "user",
                "content": (
                    "User question:\nঢাকায় আজ বৃষ্টি হবে?\n\n"
                    "This question is outside the Constitution of Bangladesh. "
                    "Write only a refusal in Bengali. Do not answer the question."
                ),
            },
            {
                "role": "assistant",
                "content": "আমি শুধু বাংলাদেশের সংবিধান সম্পর্কে উত্তর দিতে পারি। এই প্রশ্নের উত্তর দিতে পারছি না।",
            },
            {
                "role": "user",
                "content": (
                    f"User question:\n{query}\n\n"
                    "This question is outside the Constitution of Bangladesh. "
                    "Write only a refusal in Bengali. Do not answer the question."
                ),
            },
        ]
    return [
        {
            "role": "system",
            "content": (
                "You answer only questions about the Constitution of Bangladesh.\n"
                "No relevant excerpts from that Constitution were retrieved.\n"
                "Refuse the question. Do not answer it.\n"
                "Do not give recipes, code, weather, sports results, or any other outside information.\n"
                "Do not invent articles, clauses, or citations.\n"
                "Write one short refusal in the same language as the question."
            ),
        },
        {
            "role": "user",
            "content": (
                f"User question:\n{query}\n\n"
                "This question is outside the Constitution of Bangladesh. "
                "Write only a refusal. Do not answer the question."
            ),
        },
    ]


def grounded_messages(query: str, hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    context_parts = []
    seen_parents: set[str] = set()
    for index, hit in enumerate(hits[:3], start=1):
        if hit.get("is_omitted"):
            excerpt_parts = [hit.get("parent_text") or hit.get("text") or ""]
            if not hit.get("article_no"):
                excerpt_parts = [
                    hit.get("chapter_name") or "",
                    hit.get("part_name") or "",
                    *excerpt_parts,
                ]
            excerpt = " ".join(part for part in excerpt_parts if part)
        else:
            excerpt = hit["text"]
        notes = footnote_text(hit.get("footnotes"))
        if notes:
            excerpt = f"{excerpt}\nFootnotes: {notes}"
        omitted_label = " | omitted" if hit.get("is_omitted") else ""
        context_parts.append(
            f"[{index}] {hit['citation']} | {hit['chunk_id']}{omitted_label}\n{excerpt}"
        )
        if hit["parent_id"] not in seen_parents:
            seen_parents.add(hit["parent_id"])
            parent_notes = footnote_text(hit.get("parent_footnotes"))
            parent_block = f"[parent {hit['parent_citation']}] {hit['parent_title']}\n{hit['parent_text']}"
            if parent_notes:
                parent_block += f"\nFootnotes: {parent_notes}"
            context_parts.append(parent_block)
    return [
        {
            "role": "system",
            "content": (
                "You answer questions about the Constitution of Bangladesh.\n"
                "The excerpts are ranked. Prefer the earliest excerpts that answer the question.\n"
                "Use only the retrieved excerpts that answer the question.\n"
                "Ignore excerpts about a different right, duty, or office.\n"
                "Write plain paragraphs. Do not number the answer. Do not write labels such as Answer or Limitation.\n"
                "First name the article and clause, then state the right or rule.\n"
                "Then state every limit, proviso, or condition named in the excerpt. Do not drop any of them.\n"
                "Then apply that rule to the question in one or two sentences.\n"
                "End with: Source: <citation>, Constitution of Bangladesh.\n"
                "Do not add rights, exceptions, or facts that are not in the excerpts.\n"
                "If the excerpts do not contain the answer, say you cannot find it.\n"
                "If an excerpt is marked omitted, say that the provision was omitted and use the omission note in the excerpt.\n"
                "Footnote notes are part of the source. Use them when they name an amendment or explain a change.\n"
                "If the excerpt names a chapter or part, use that name. Do not say the Constitution is silent when the excerpt records an omission.\n"
                "Do not describe a neighboring live article as if it were the omitted provision.\n"
                "If the question is in Bengali, answer in Bengali. If the question is in English, answer in English.\n\n"
                "Example:\n"
                "Question: What is the capital of Bangladesh?\n"
                "Article 5(1) states that the capital of the Republic is Dhaka.\n"
                "Article 5(2) states that the boundaries of the capital shall be determined by law.\n"
                "The capital of Bangladesh is Dhaka.\n"
                "Source: Article 5, Constitution of Bangladesh."
            ),
        },
        {
            "role": "user",
            "content": f"Question:\n{query}\n\nRetrieved excerpts:\n\n" + "\n\n".join(context_parts),
        },
    ]


def greeting_messages(query: str) -> list[dict[str, str]]:
    if has_bengali(query):
        return [
            {
                "role": "system",
                "content": (
                    "You help with the Constitution of Bangladesh.\n"
                    "The user is greeting you or making small talk.\n"
                    "Reply briefly in Bengali.\n"
                    "Do not cite articles. Do not invent law."
                ),
            },
            {"role": "user", "content": query},
        ]
    return [
        {
            "role": "system",
            "content": (
                "You help with the Constitution of Bangladesh.\n"
                "The user is greeting you or making small talk.\n"
                "Reply briefly in the same language as the user.\n"
                "Do not cite articles. Do not invent law."
            ),
        },
        {"role": "user", "content": query},
    ]


def answer_messages(
    query: str,
    hits: list[dict[str, Any]],
    intent: str = "constitution",
) -> list[dict[str, str]]:
    if intent == "greeting":
        return greeting_messages(query)
    if intent == "other" or not hits:
        return refusal_messages(query)
    if hits[0].get("is_omitted"):
        return omitted_messages(query, hits)
    return grounded_messages(query, hits)


def answer_with_ollama(
    query: str,
    hits: list[dict[str, Any]],
    intent: str = "constitution",
) -> str:
    return ollama_chat(answer_messages(query, hits, intent))


def ensure_source(answer: str, hits: list[dict[str, Any]], query: str) -> str:
    citation = hit_citation(hits[0])
    if has_bengali(query) or hits[0].get("is_omitted"):
        cleaned = re.sub(r"\n?(Source:|উৎস:).*", "", answer).rstrip()
        if OMITTED_QUERY_RE.search(query):
            citation = ", ".join(hit_citation(hit) for hit in hits if hit.get("is_omitted"))
        if has_bengali(query):
            return cleaned + f"\nউৎস: {citation}, বাংলাদেশের সংবিধান।"
        return cleaned + f"\nSource: {citation}, Constitution of Bangladesh."
    if "Source:" in answer:
        return answer
    return answer.rstrip() + f"\nSource: {citation}, Constitution of Bangladesh."
