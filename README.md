# Constitution of Bangladesh RAG

Bilingual retrieval-augmented generation over the official Constitution of Bangladesh. The corpus keeps the ministry print text, including omitted provisions and amendment footnotes. Questions can be asked in English or Bengali. Answers are generated locally and cite the retrieved article.

Official sources:

- English: https://bdlaws.minlaw.gov.bd/act-print-367.html
- Bengali: https://bdlaws.minlaw.gov.bd/act-print-957.html

## Architecture

The system has two halves:

1. **Offline ingestion** turns the print HTML into parent-child chunks, embeds the children, and stores everything in Neon Postgres with pgvector.
2. **Online answering** classifies the question, retrieves only when the Constitution is needed, reranks the hits, and streams a cited answer.

```mermaid
flowchart LR
  subgraph sources [Official sources]
    EN["EN print HTML"]
    BN["BN print HTML"]
  end

  subgraph ingest [Offline ingestion]
    Clean["clean_html.py"]
    Parse["parser/en.py<br/>parser/bn.py"]
    Chunk["chunker/en.py<br/>chunker/bn.py"]
    Embed["embedder/embed.py"]
    Seed["db/seed.py"]
  end

  subgraph store [Neon Postgres]
    DB[("chunks<br/>parents + children<br/>384-d vectors<br/>keyword index")]
  end

  subgraph online [Online answering]
    UI["Flask chat / CLI"]
    Route["Classify query"]
    Retrieve["Hybrid retrieve + rerank"]
    LLM["Ollama instruct model"]
  end

  EN --> Clean
  BN --> Clean
  Clean --> Parse --> Chunk --> Embed --> Seed --> DB
  UI --> Route
  Route -->|constitution question| Retrieve
  Route -->|greeting or unrelated| LLM
  Retrieve --> DB
  Retrieve --> LLM
  LLM --> UI
```

| Layer | What it does |
|---|---|
| Sources | Saved print HTML for English and Bengali. Schedule bodies are not on these pages. |
| Parse | Walks the HTML into a document tree. Legal wording is not rewritten. |
| Chunk | Splits each article into a parent plus searchable children. |
| Embed | Local `intfloat/multilingual-e5-small` vectors for child chunks only. |
| Store | Neon `chunks` table: parents, children, embeddings, footnotes, keyword vectors. |
| Retrieve | Language-filtered hybrid search, named-article lookup, omitted-record lookup, rerank. |
| Answer | Local `qwen2.5:1.5b-instruct`. Cited replies, omitted-provision replies, greetings, refusals. |
| Client | CLI in `retrieve/retrieve.py` and Flask chat in `app.py`. |

## Data flow

Ingestion is a straight pipeline. Each stage writes a file the next stage reads. Parser, chunker, embedder, and seed all exit non-zero if validation fails.

```mermaid
flowchart TD
  Raw["sources/html/*.html<br/>raw print pages"] --> Clean["scripts/clean_html.py"]
  Clean --> Cleaned["sources/html/cleaned/*.html"]
  Cleaned --> ParseEN["parser/en.py"]
  Cleaned --> ParseBN["parser/bn.py"]
  ParseEN --> ParsedEN["data/parsed/en.json"]
  ParseBN --> ParsedBN["data/parsed/bn.json"]
  ParsedEN --> ChunkEN["chunker/en.py"]
  ParsedBN --> ChunkBN["chunker/bn.py"]
  ChunkEN --> ChunksEN["data/chunks/en.json"]
  ChunkBN --> ChunksBN["data/chunks/bn.json"]
  ChunksEN --> Embed["embedder/embed.py"]
  ChunksBN --> Embed
  Embed --> Artifacts["data/embeddings/<br/>children.json<br/>vectors.npy<br/>manifest.json"]
  ChunksEN --> Seed["db/seed.py"]
  ChunksBN --> Seed
  Artifacts --> Seed
  Seed --> Neon[("Neon chunks table")]
```

### 1. Clean

`scripts/clean_html.py` collapses print-template whitespace. English cleaning also strips zero-width characters. Bengali cleaning turns those characters into spaces. Raw HTML stays the downloaded source of truth.

### 2. Parse

The two print pages share one skeleton: title, preamble, 13 parts, 14 chapters, 170 article rows.

The parser walks `.row.lineremoves`:

- a part header starts or replaces the current part
- a chapter header starts or replaces the current chapter
- `.txt-head` is the article title
- `.txt-details` is the article body
- the article number is read from the body, or from omitted markers
- the body is split into clauses, subclauses, items, provisos, definitions, omitted stubs, and continuation

Footnotes become `[fn:N]` in the legal text. The note bodies stay in a footnotes map. Omitted articles, chapters, and parts stay in the tree: Article 58A / ৫৮ক, Article 92A / ৯২ক, Chapter IIA / ২ক, Part VIA / ষষ্ঠ ক.

Current parse counts:

| | English | Bengali |
|---|---|---|
| Articles | 170 | 170 |
| Clauses | 277 | 277 |
| Definitions | 49 | 50 |
| Footnotes | 106 | 107 |

### 3. Chunk

Retrieval uses parent-child chunks.

- **Parent:** the preamble, or one article with citation, title, and full article text
- **Child:** the smaller unit that is embedded and searched

Children are:

- preamble invocation and paragraphs
- clauses, keeping nested subclauses, items, provisos, omitted stubs, and continuation
- definitions as their own children, including Article 152 / ১৫২ and inline definitions in 58, 73A, 81, 95, and 102
- article-level subclauses or provisos when the article has no numbered clauses
- intro or continuation children when those units sit beside other children
- one body child when the article has no smaller units

```mermaid
flowchart TB
  Article["Parent: Article 5<br/>full article text"]
  Article --> C1["Child: clause 1<br/>The capital of the Republic is Dhaka"]
  Article --> C2["Child: clause 2<br/>boundaries of the capital"]
  DefParent["Parent: Article 152"]
  DefParent --> Lead["Child: clause 1 lead-in"]
  DefParent --> Session["Child: definition session"]
  DefParent --> Sitting["Child: definition sitting"]
```

Every chunk stores `chunk_id`, `parent_id`, `role`, `kind`, part/chapter/article metadata, `citation`, legal `text`, `footnote_ids`, `footnotes`, and `is_omitted`. Parents also list `child_ids`.

Footnote **note text** is metadata. It is not merged into legal `text`. If a marker sits on the parent article but not on the clause child, the child inherits that footnote id so search can still find the amendment note.

Current chunk counts: English 171 parents / 472 children. Bengali 171 parents / 474 children.

### 4. Embed

Only children are embedded. Parents are recovered later by expansion.

- Model: `intfloat/multilingual-e5-small` through local FastEmbed ONNX
- Dimension: 384, L2-normalized
- E5 prefixes: `passage: ` for stored children, `query: ` for questions
- Passage text adds the constitution name, citation, title, legal text, and footnote notes
- `[fn:N]` markers are stripped only from embed text
- English and Bengali children share one matrix of 946 vectors

### 5. Seed

`db/seed.py` creates `chunks` if needed and replaces the table.

- Parents are stored without embeddings
- Children keep the 384-d vector and an HNSW cosine index
- `search_vector` plus a GIN index supports keyword search
- English rows use the `english` text-search config; Bengali rows use `simple`
- The keyword document includes citation, title, legal text, chapter, part, footnote notes, and parent text for omitted children

## Retrieval

Search does not start until the question is classified. A greeting such as `hi` is answered without touching the corpus. A Constitution question goes through hybrid retrieval, then rerank, then a cited answer.

```mermaid
flowchart TD
  Q["User question"] --> Lang["Detect English or Bengali"]
  Lang --> Class["Instruct model classifies the message"]
  Class -->|greeting| Greet["Short greeting<br/>no retrieval"]
  Class -->|unrelated| Refuse["Refusal<br/>no retrieval"]
  Class -->|constitution| Prep{"Multi-sentence case?"}

  Prep -->|no| Para["Keep original query<br/>add overlapping search phrases"]
  Prep -->|yes| Split["Split into fact sentences<br/>optional legal search phrases"]

  Para --> Hybrid
  Split --> Hybrid

  subgraph Hybrid [Hybrid search for each phrase]
    Dense["Dense search<br/>E5 query vector vs child embeddings"]
    Key["Keyword search<br/>Postgres FTS"]
    Named["Named article lookup<br/>Article 58A / অনুচ্ছেদ ৫৮ক"]
    Omit["Omitted-record lookup"]
    Fuse["Weighted Reciprocal Rank Fusion<br/>dense 1.0, keyword 0.5"]
    Dense --> Fuse
    Key --> Fuse
    Named --> Fuse
    Omit --> Fuse
  end

  Hybrid --> Filter["Keep query language<br/>drop short live fragments<br/>keep omitted stubs"]
  Filter --> Rerank["Cross-encoder rerank<br/>BAAI/bge-reranker-v2-m3-int8"]
  Rerank --> Cut{"Any hit at or above -8.0?"}
  Cut -->|no| Refuse
  Cut -->|yes| Expand["Expand child hit to parent article"]
  Expand --> Answer["Instruct model writes a cited answer<br/>from child text, parent text, and footnotes"]
```

### Query classification

`--answer` and the Flask chat first ask the instruct model to label the message:

| Intent | Retrieval | Reply |
|---|---|---|
| `greeting` | skipped | short greeting in the query language |
| `constitution` | runs | cited answer from retrieved excerpts |
| `other` | skipped | refusal; no recipe, weather, sports, or code answer |

The original question is what gets retrieved. Classification only decides whether search should run.

### Query preparation

Simple questions keep the original query first. The instruct model may add extra search phrases. A phrase is kept only when it stays in the same language and overlaps the question.

A multi-sentence case is different. The pipeline splits it into fact sentences, and the instruct model may add legal search phrases from those facts. Each issue is searched and reranked on its own. Hits are then merged so more than one article can appear.

### Hybrid search

Each search string runs two retrievers against Neon, then fuses them.

**Dense search.** The query is embedded with `query: `. Neon returns the nearest child vectors by cosine distance. Search stays inside the query language.

**Keyword search.** Query tokens become a prefix `tsquery`. English uses `english`. Bengali uses `simple`, and Bengali `য়` is normalized to `য়`. Queries longer than 240 characters skip keyword search.

**Named articles.** A query such as `Article 58A` or `অনুচ্ছেদ ৫৮ক` looks that article up directly and puts those hits first.

**Omitted records.** Omitted children stay searchable even when the stub is shorter than 24 characters. Live fragments shorter than 24 characters are skipped. If the query asks what was omitted, omitted hits are kept and short omitted definition stubs are dropped unless the title itself is omitted.

**Fusion.** Dense and keyword lists are merged with weighted Reciprocal Rank Fusion, `k = 60`. Dense weight is `1.0`. Keyword weight is `0.5`.

After fusion, each child hit is expanded to its parent article so the answer model sees both the matching clause and the full article.

### Rerank

`BAAI/bge-reranker-v2-m3-int8` rescores the candidate children against the original question, or against the case issue. The rerank document includes citation, title, legal text, and footnote notes. Omitted hits also include chapter, part, and parent text.

Hits below `-8.0` are dropped. If nothing remains, the instruct model is told the question is outside the Constitution and writes a refusal. The refusal is generated; it is not a hardcoded string.

### Answer

The answer model sees the top child excerpts, parent text, and footnote notes.

- A live hit must name the article, state the rule and its limits, apply it to the question, and end with a source citation
- If the top hit is omitted, the model must say the provision was omitted and use the footnote amendment note when one exists
- Footnote notes are treated as source text, so questions about amendments can use notes such as the Seventeenth Amendment Act, 2018
- Bengali questions are answered in Bengali

The current answer model is small. It can still drop a restriction phrase or name an earlier amendment when a later one exists in the footnotes.

## Chat and CLI

Flask chat:

```bash
.venv/bin/python app.py
```

Open http://127.0.0.1:5000. The page streams Server-Sent Events: classify, optional search, then answer tokens.

CLI search only:

```bash
.venv/bin/python retrieve/retrieve.py "What is the capital of Bangladesh?"
```

CLI search and answer:

```bash
.venv/bin/python retrieve/retrieve.py "What is the capital of Bangladesh?" --answer
.venv/bin/python retrieve/retrieve.py "অনুচ্ছেদ ৫৮ক কী বলে?" --answer
```

Useful flags:

| Flag | Effect |
|---|---|
| `--answer` | Classify the message, retrieve if needed, generate a reply |
| `--json` | Print hits, and the answer when answering |
| `--top-k` | Override `RETRIEVE_TOP_K` |
| `--no-paraphrase` | Search with the original query only |
| `--no-decompose` | Do not split a case into issues |
| `--no-rerank` | Keep hybrid ranking without the cross-encoder |

CLI search without `--answer` still retrieves. Classification runs on the answer path.

## Setup

Use the project virtualenv. System pip is blocked by PEP 668.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
```

Fill `.env`:

| Variable | Role |
|---|---|
| `EMBEDDER_MODEL_NAME` | Local embedding model |
| `EMBEDDER_MODEL_DIM` | Vector size, currently 384 |
| `PASSAGE_PREFIX` / `QUERY_PREFIX` | E5 prefixes |
| `DATABASE_URL` | Neon Postgres URL with pgvector |
| `OLLAMA_HOST` | Local Ollama server |
| `OLLAMA_MODEL` | Instruct model, currently `qwen2.5:1.5b-instruct` |
| `RETRIEVE_TOP_K` | Hits kept after rerank |
| `PARAPHRASE_COUNT` | Extra search phrases |
| `RERANKER_MODEL_NAME` | Local cross-encoder |

`OLLAMA_MODEL` must be an instruct model. Pull it before answering:

```bash
ollama pull qwen2.5:1.5b-instruct
```

Rebuild the corpus when sources or chunking change:

```bash
.venv/bin/python scripts/clean_html.py
.venv/bin/python parser/en.py
.venv/bin/python chunker/en.py
.venv/bin/python parser/bn.py
.venv/bin/python chunker/bn.py
.venv/bin/python embedder/embed.py
.venv/bin/python db/seed.py
```

## Repository layout

| Path | Role |
|---|---|
| `sources/html/` | Raw and cleaned print HTML |
| `scripts/clean_html.py` | Whitespace and character cleaning |
| `parser/` | English and Bengali HTML parsers |
| `chunker/` | Parent-child chunk builders |
| `embedder/embed.py` | Local child embeddings |
| `db/schema.sql` | Neon table, vector index, keyword index |
| `db/seed.py` | Load chunks and embeddings into Neon |
| `retrieve/` | Classification, search, rerank, answer, CLI |
| `app.py` | Flask chat server |
| `templates/index.html` | Chat page |
| `data/parsed/` | Parsed constitution trees |
| `data/chunks/` | Parent-child chunks |
| `data/embeddings/` | Child records, vectors, manifest |
| `docs/html-patterns.md` | HTML contract for parse and chunk |
| `.env.example` | Settings template |

## Design rules

- Keep the official legal wording. Do not rewrite source typos.
- Exact match means text and structure, not a flattened string.
- Parents give context. Children are what search ranks.
- Footnote notes stay metadata and are available to retrieval and answering.
- Search one language at a time.
- Answers must stay inside retrieved excerpts, or refuse.
