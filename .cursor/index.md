# Project memory index

Start here. The files under `memory/` are the working notes for this repo.

| File | What it is |
|---|---|
| `memory/architecture.md` | System shape: sources, pipeline stages, code layout, parsed tree, chunk model, Neon store. |
| `memory/flow.md` | How to run clean, parse, chunk, embed, seed, and retrieve, plus the parse/chunk walk. |
| `memory/decisions.md` | Choices already made about sources, text handling, structure, chunking, embeddings, database, retrieval, and verification. |
| `memory/open-issues.md` | Unbuilt work, source limits, Bengali follow-ups, and repo state. |
| `memory/invariants.md` | Counts, ids, and match rules that must stay true. |
| `rules/karpathy-guidelines.mdc` | Always-on coding guidelines for this project. |

Related repo docs outside `.cursor/`:

| File | What it is |
|---|---|
| `docs/html-patterns.md` | HTML contract for the print pages, parser, and parent-child chunks. |
| `requirements.txt` | Python dependencies for parse, chunk, embed, and Postgres. |
| `.env.example` | Embedding, Neon, Ollama, and retrieval settings template. |
| `db/schema.sql` | Neon `chunks` table and pgvector index. |
| `db/seed.py` | Load parent-child chunks and child embeddings into Neon. |
| `retrieve/retrieve.py` | CLI and retrieval orchestration. |
| `retrieve/query.py` | Classify messages, paraphrase questions, and split cases into search phrases. |
| `app.py` | Flask chat client. |
| `templates/index.html` | Chat page. |
| `retrieve/search.py` | Hybrid search, named-article lookup, and omitted-record lookup. |
| `retrieve/rerank.py` | Rerank hybrid hits. |
| `retrieve/answer.py` | Cited answers, omitted-provision answers, and refusals. |
| `retrieve/ollama.py` | Local Ollama instruct-model calls. |
| `retrieve/common.py` | Shared retrieval settings, database access, and text helpers. |
| `README.md` | Project overview: architecture, data flow, retrieval, setup, and diagrams. |
