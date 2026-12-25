# Architecture

RAG corpus for the Constitution of Bangladesh. English and Bengali parse, chunking, child embeddings, Neon pgvector storage, and retrieval exist.

## Sources

| Language | Official print page | Raw HTML | Cleaned HTML |
|---|---|---|---|
| English | https://bdlaws.minlaw.gov.bd/act-print-367.html | `sources/html/act-print-367.en.html` | `sources/html/cleaned/act-print-367.en.html` |
| Bengali | https://bdlaws.minlaw.gov.bd/act-print-957.html | `sources/html/act-print-957.bn.html` | `sources/html/cleaned/act-print-957.bn.html` |

The print pages share one skeleton: title, preamble, 13 parts, 14 chapters, 170 article rows. Schedule bodies are not on these pages.

## Pipeline stages

```text
raw HTML
  -> scripts/clean_html.py
  -> cleaned HTML
  -> parser/{lang}.py
  -> data/parsed/{lang}.json
  -> chunker/{lang}.py
  -> data/chunks/{lang}.json
  -> embedder/embed.py
  -> data/embeddings/
  -> db/seed.py
  -> Neon Postgres + pgvector
  -> retrieve/retrieve.py
  -> query classification, then optional retrieval and answer with local Ollama instruct model
  -> Flask chat client in `app.py`
```

English and Bengali are implemented through retrieval over Neon child embeddings.

## Code layout

| Path | Role |
|---|---|
| `scripts/clean_html.py` | Collapse print-template whitespace. English also strips ZW chars. |
| `parser/en.py` | Walk cleaned English HTML into a document tree. |
| `parser/bn.py` | Walk cleaned Bengali HTML into a document tree. |
| `chunker/en.py` | Turn the English tree into parent-child chunks. |
| `chunker/bn.py` | Turn the Bengali tree into parent-child chunks. |
| `embedder/embed.py` | Embed English and Bengali child chunks locally. |
| `db/schema.sql` | Neon table for parent-child chunks and 384-d vectors. |
| `db/seed.py` | Create the schema and load chunks plus child embeddings. |
| `retrieve/retrieve.py` | CLI and retrieval orchestration. |
| `retrieve/query.py` | Classify the message, paraphrase simple questions, and split cases into search phrases. |
| `retrieve/search.py` | Hybrid dense and keyword search, named-article lookup, and omitted-record lookup. |
| `retrieve/rerank.py` | Rerank hybrid hits with the local cross-encoder. |
| `retrieve/answer.py` | Cited answers, omitted-provision answers, greetings, and refusals. |
| `app.py` | Flask chat client with streamed answers. |
| `templates/index.html` | Notion-like chat page. |
| `retrieve/ollama.py` | Call the local Ollama instruct model. |
| `retrieve/common.py` | Shared settings, database access, and text helpers. |
| `.env.example` | Embedding, Neon, Ollama, and retrieval settings template. |
| `docs/html-patterns.md` | HTML contract for parsing and chunking. |
| `requirements.txt` | Python dependencies for parse, chunk, embed, and Postgres. |
| `data/parsed/en.json` | Parsed English constitution. |
| `data/parsed/bn.json` | Parsed Bengali constitution. |
| `data/chunks/en.json` | English parent-child chunks. |
| `data/chunks/bn.json` | Bengali parent-child chunks. |
| `data/embeddings/` | Child records, vectors, and embedding manifest. |

## Parsed English tree

`data/parsed/en.json` holds:

- document title, source URL, footnotes
- preamble
- parts and chapters
- 170 article rows

Each article keeps full `text` plus structure: `intro`, `clauses`, `subclauses`, `items`, `provisos`, `definitions`, `omitted`, `continuation`.

Current English parse stats: 13 parts, 14 chapters, 170 articles, 4 omitted rows, 277 clauses, 49 definitions, 11 omitted stubs, 106 footnotes.

## Parsed Bengali tree

`data/parsed/bn.json` uses the same tree shape as English. Article numbers, clause numbers, and labels stay in Bengali: `১৫২`, `২ক`, `(ক)`, `(অ)`.

Current Bengali parse stats: 13 parts, 14 chapters, 170 articles, 4 omitted rows, 277 clauses, 50 definitions, 10 omitted stubs, 107 footnotes.

## Chunk model

Parent-child RAG:

- parent = preamble or article, with full context text
- child = clause, definition, article-level subclause, proviso, intro, continuation, preamble paragraph, or a single body unit

Every chunk carries `chunk_id`, `parent_id`, `role`, `kind`, part/chapter/article metadata, `citation`, `text`, `footnote_ids`, `footnotes`, and `is_omitted`. Parents also list `child_ids`. Footnote note text stays metadata. It is not merged into legal `text`.

Current English chunk stats: 171 parents, 472 children, 643 chunks, 277 clause children, 49 definition children, 48 article-level subclause children.

Current Bengali chunk stats: 171 parents, 474 children, 645 chunks, 277 clause children, 50 definition children, 48 article-level subclause children.

## Embeddings

Only child chunks are embedded. Parents stay as expansion context.

- Model: `intfloat/multilingual-e5-small`, local FastEmbed ONNX, 384 dimensions
- 946 child vectors: 472 English, 474 Bengali
- Passage text prefixes the constitution name, citation, title, legal text, and footnote notes
- `[fn:N]` markers are stripped only from embed text
- Query text uses the `QUERY_PREFIX` from `.env`; passages use `PASSAGE_PREFIX`

## Database

Neon Postgres stores the corpus. `DATABASE_URL` lives in `.env`.

- Extension: `vector` 0.8.7
- Table: `chunks`
- Parents are stored without embeddings. Children keep the 384-d vector.
- HNSW cosine index on child embeddings
- `search_vector` plus GIN index for keyword search: `english` for English rows, `simple` for Bengali rows
- Current rows: 342 parents, 946 children

## Retrieval

- Simple questions keep the original query first. The instruct model may add extra search phrases that stay in the same language and overlap the question.
- A multi-sentence case is split into fact sentences. The instruct model may add extra legal search phrases from those facts.
- Each search string uses hybrid retrieval: dense pgvector search plus Postgres keyword search, fused with weighted Reciprocal Rank Fusion.
- Case hits are merged issue by issue so more than one article can appear.
- After hybrid search, `BAAI/bge-reranker-v2-m3-int8` rescores the candidate children. Simple questions are reranked against the original query. Case issues are reranked against that issue.
- Hits below the rerank cutoff are dropped. If nothing remains, the instruct model refuses the question.
- Search stays in the query language. Very short live fragments are skipped. Omitted children stay searchable so questions about omitted articles, chapters, or parts can retrieve those records.
- Answer generation uses local Ollama model `qwen2.5:1.5b-instruct` and must cite the article.
- `OLLAMA_MODEL` must be an instruct model.

## Runtime

Use the project venv: `.venv/bin/python`. System pip is blocked by PEP 668.

Git remote: `git@github-cyrox:cy-r0x/rag.constitution.bd.git`.
