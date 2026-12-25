# Flow

## Current parse and chunk flow

1. Keep the official print HTML in `sources/html/`.
2. Clean it:

```bash
.venv/bin/python scripts/clean_html.py
```

3. Parse English:

```bash
.venv/bin/python parser/en.py
```

Reads `sources/html/cleaned/act-print-367.en.html`. Writes `data/parsed/en.json`. Exits non-zero if validation fails.

4. Chunk English:

```bash
.venv/bin/python chunker/en.py
```

Reads `data/parsed/en.json`. Writes `data/chunks/en.json`. Exits non-zero if validation fails.

5. Parse Bengali:

```bash
.venv/bin/python parser/bn.py
```

Reads `sources/html/cleaned/act-print-957.bn.html`. Writes `data/parsed/bn.json`. Exits non-zero if validation fails.

6. Chunk Bengali:

```bash
.venv/bin/python chunker/bn.py
```

Reads `data/parsed/bn.json`. Writes `data/chunks/bn.json`. Exits non-zero if validation fails.

7. Copy `.env.example` to `.env` if needed, then embed child chunks:

```bash
.venv/bin/python embedder/embed.py
```

Reads `data/chunks/en.json` and `data/chunks/bn.json`, plus model settings from `.env`. Writes `data/embeddings/children.json`, `vectors.npy`, and `manifest.json`. Exits non-zero if validation fails.

8. Seed Neon:

```bash
.venv/bin/python db/seed.py
```

Reads chunk JSON, embedding artifacts, and `DATABASE_URL` from `.env`. Creates `chunks` if needed, replaces table rows, and exits non-zero if validation fails.

9. Retrieve:

```bash
.venv/bin/python retrieve/retrieve.py "What is the capital of Bangladesh?"
```

Simple questions extract extra search phrases. Multi-sentence cases are split into fact sentences, and the instruct model may add legal search phrases from those facts. Each phrase uses dense plus keyword search in Neon, then the lists are fused. A local multilingual reranker rescores the candidates. The CLI prints each hit with its parent article. Add `--answer` to generate a cited reply with the local instruct model. With `--answer`, the instruct model first classifies the message and retrieves only when the question needs the Constitution. Use `--no-paraphrase`, `--no-decompose`, or `--no-rerank` to turn those steps off.

The Flask chat app is:

```bash
.venv/bin/python app.py
```

It serves `http://127.0.0.1:5000`. Each chat message is classified first. Greetings and unrelated questions skip retrieval. Constitution questions retrieve, then stream the answer.

## Parse walk

From `docs/html-patterns.md`:

```text
title
preamble
for each .row.lineremoves:
    if .act-part-group: start/replace current part
    if .act-chapter-group: start/replace current chapter
    read .txt-head as title
    read .txt-details as body
    extract footnotes
    extract article number from body, or from omitted markers
    split body into clauses / sub-clauses / provisos / definitions
footnotes list
```

The article number lives in `.txt-details`, not `.txt-head`. Part and chapter headers carry forward until the next header.

## Chunk walk

1. Emit a preamble parent, then invocation and paragraph children.
2. For each article row, emit one parent with citation, title, and full article text.
3. Emit children:
   - clauses, with nested subclauses, items, provisos, omitted stubs, and continuation kept in the clause text
   - definitions as separate children, including Article 152 / ১৫২ and inline definitions in 58, 73A, 81, 95, and 102 / ৫৮, ৭৩ক, ৮১, ৯৫, and ১০২
   - article-level subclauses when the article has no numbered clauses
   - article-level provisos
   - intro / continuation children when those units exist beside children
   - one body child when the article has no smaller units

## Answer flow

`--answer` and the Flask chat first ask the instruct model to classify the message as greeting, constitution, or other. Greetings get a short reply with no retrieval. Other questions skip retrieval and the instruct model writes a refusal. Constitution questions retrieve, then send the top child and parent excerpts to the Ollama instruct model named in `OLLAMA_MODEL`. The reply must name the article, state the rule and its limits, apply it to the question, and end with a source citation. If the top hit is omitted, the instruct model is asked to say that the provision was omitted and to use the amendment note when the source has one. If reranking finds no relevant excerpt, the instruct model is told the question is outside the Constitution and writes a refusal. The CLI does not print a hardcoded refusal string.

## Verification habit

A flattened text match is not enough. After parse or chunk changes, check both:

- legal text against the cleaned and raw HTML
- structure: clauses, definitions, omitted stubs, continuations, parent-child links
