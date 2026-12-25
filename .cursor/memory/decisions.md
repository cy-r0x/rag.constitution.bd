# Decisions

## Scope and sources

- Official sources are the ministry print pages, not a rewritten constitution text.
- English first, then Bengali.
- Parser lives in `parser/`. Chunker lives in `chunker/`.
- Parser input is cleaned HTML. Raw HTML stays the downloaded source of truth.
- Do not commit unless asked.

## Text handling

- Do not change legal wording while normalizing whitespace.
- Keep source typos such as `formar`, `heen`, `Beneficient`, and `sub-caluse`.
- Footnotes become `[fn:N]` in parsed and chunked text. Chunks also keep the matching footnote note text as metadata. Stored legal `text` stays unchanged.
- If a footnote marker sits on the parent article but not on the clause child, the child inherits that footnote id so retrieval can still find the note.
- English cleaning strips ZW chars so the official title stays `The Constitution of the People’s Republic of Bangladesh`.
- Bengali cleaning still turns ZW chars into spaces. Parsed Bengali text matches the cleaned HTML. Raw Bengali HTML matches after that same ZW-to-space step. Two ZWNJ characters remain in the cleaned footnote 1 title and are kept in the parsed footnotes map.

## Structure

- Follow HTML patterns, do not flatten the page to plain text.
- Keep omitted articles, chapters, parts, clauses, and definitions as records.
- Split Article 152 definitions, including qualifier forms such as `“session”, in relation to Parliament, means`.
- Split inline definitions outside 152: 58 `Minister`, 73A `Minister`, 81 `Money Bill`, 95 `Supreme Court`, 102 `person`.
- Keep standalone omitted stubs as their own units. Do not glue them onto the previous clause or subclause.
- Keep closing continuation lines in `continuation`, not copied into `intro` or clause lead-in text.
- Article 81 `(a)`–`(f)` belong to the `Money Bill` definition.
- Bengali metadata keeps source forms: article `১৫২`, clause `২ক`, subclause `ক`, item `অ`.
- Bengali nested items are `(অ)` `(আ)` `(ই)` `(ঈ)` `(উ)`, not roman numerals.
- Article 148 `[২(ক)` is parsed as clause `২ক`. The source spelling stays in article `text`.
- Same-line `(খ) (অ)` in Article ৮৮ is split into subclause `(খ)` and item `(অ)`.
- Bengali list items can omit closing punctuation. If the next line is the parent sentence’s finite verb, keep it in `continuation`.
- Article ১৪১ক keeps the live proviso, then the omitted proviso, in source order.

## Chunking

- Parent is the preamble or article.
- Child is the smaller legal unit used for retrieval.
- Clause children keep nested subclauses, items, provisos, and continuation so the clause can stand alone.
- Definition children stay separate from the clause lead-in. Article 152 clause `(1)` is only the lead-in; each definition is its own child.
- Chunk `text` keeps the legal wording. Citation and hierarchy live in metadata.

## Embeddings

- Use a local multilingual model. No embedding API key.
- Model is `intfloat/multilingual-e5-small` through FastEmbed.
- Embedding model name, dimension, and E5 prefixes live in `.env`. `.env.example` is the template.
- Embed child chunks only. Parents are retrieved by expansion.
- Embed English and Bengali children in one matrix.
- Passage text may add constitution name, citation, and title. Stored chunk `text` stays the legal wording.
- Strip `[fn:N]` only when building embed text. Append footnote note text to embed text, keyword search, rerank documents, and answer excerpts.

## Database

- Use Neon Postgres with pgvector. No local database.
- `DATABASE_URL` lives in `.env`. `.env.example` keeps a placeholder.
- Store parents and children in `chunks`. Embeddings stay on children only.

## Retrieval and answering

- Before answering, the instruct model classifies the message and decides whether retrieval is needed. Greetings and unrelated questions skip search.
- Retrieve child chunks from Neon pgvector, then expand to the parent.
- Keep dense search and add Postgres keyword search. Fuse the two lists with weighted Reciprocal Rank Fusion.
- Keyword search uses `english` for English and `simple` plus prefix matching for Bengali. Query tokens come from the case text itself.
- Paraphrase simple questions by extracting extra search phrases. Keep a paraphrase only when it stays in the query language and overlaps the question.
- Split a multi-sentence case into fact sentences. The instruct model may add extra legal search phrases from those facts. Retrieve each issue and merge so more than one article can surface.
- Search only the query language. Skip live fragments shorter than 24 characters. Keep omitted children searchable, including short omitted stubs.
- If a query names an article, look that article up directly. If a query asks about omitted provisions, caretaker government, or a named omitted article, retrieve the omitted record and answer that the provision was omitted.
- After hybrid retrieval, rerank candidates with the local multilingual model `BAAI/bge-reranker-v2-m3-int8`.
- Drop reranked hits below `-8.0`. If no hit remains, the instruct model refuses the question instead of citing an unrelated article or answering outside the Constitution. The empty-hits prompt wraps the user question and tells the model to write only a refusal. Bengali refusals use a short wrapped example so the 1.5B model stays in Bengali.
- When excerpts are retrieved, answers must stay grounded in those excerpts, cite the article, and avoid generic replies.
- Use a local Ollama instruct model. Current model is `qwen2.5:1.5b-instruct`.
- `OLLAMA_HOST`, `OLLAMA_MODEL`, `RETRIEVE_TOP_K`, `PARAPHRASE_COUNT`, and `RERANKER_MODEL_NAME` live in `.env`.

## Verification

- Exact match means text and structure.
- Parser and chunker both fail the CLI if validation fails.
