# Invariants

These must stay true unless the official source itself changes.

## Document skeleton

- 13 parts.
- 14 chapters.
- 170 article rows with `.txt-head` and `.txt-details`.
- English footnotes: 106.
- Bengali footnotes: 107.
- Article number is in the body, not the marginal title.
- Part and chapter headers carry forward until the next header of that kind.

## English parse

- Title is `The Constitution of the People’s Republic of Bangladesh`.
- `data/parsed/en.json` article `text` matches the cleaned and raw print body after whitespace and footnote-marker normalization.
- Structure must match the source, not only flattened text.
- 277 clauses.
- 49 definitions: 44 in Article 152, plus `Minister` in 58 and 73A, `Money Bill` in 81, `Supreme Court` in 95, `person` in 102.
- Article 152 clause `(1)` text is only the lead-in. `session` and `sitting` are definition records.
- Omitted rows keep stable ids: `en:art-58A`, `en:omitted-ch-IIA`, `en:art-92A`, `en:omitted-part-VIA`.
- Standalone omitted stubs stay separate units.
- Continuation lines stay out of `intro` and clause lead-in text.
- Legal wording is not rewritten. Source typos stay.

## Bengali parse

- Title is `গণপ্রজাতন্ত্রী বাংলাদেশের সংবিধান`.
- `data/parsed/bn.json` article `text` matches the cleaned print body after whitespace and footnote-marker normalization.
- Raw print body matches after the cleaner’s ZW-to-space step, then the same whitespace and footnote-marker normalization.
- Structure must match the source, not only flattened text.
- 277 clauses.
- 50 definitions: 45 in Article ১৫২, plus `মন্ত্রী` in ৫৮ and ৭৩ক, `অর্থবিল` in ৮১, `সুপ্রীম কোর্ট` in ৯৫, `ব্যক্তি` in ১০২.
- Article ১৫২ clause `(১)` text is only the lead-in. `অধিবেশন` and `বৈঠক` are definition records.
- Omitted rows keep stable ids: `bn:art-৫৮ক`, `bn:omitted-ch-২ক`, `bn:art-৯২ক`, `bn:omitted-part-ষষ্ঠ ক`.
- Article ১৪৮ clauses are `(১)`, `(২)`, `(২ক)`, `(৩)`.
- Nested items use `(অ)` `(আ)` and stay under their subclause or proviso.
- Standalone omitted stubs stay separate units.
- Continuation lines stay out of `intro` and clause lead-in text.
- Legal wording is not rewritten. Source typos stay.

## English chunks

- One parent per preamble and per article row: 171 parents.
- Every parent has at least one child.
- Every child `parent_id` points at its parent, and the parent lists that child in `child_ids`.
- 277 clause children, one per parsed clause.
- 49 definition children, one per parsed definition.
- Article 152 has children `en:art-152:cl-1:def-session` and `en:art-152:cl-1:def-sitting`.
- Article 81 has child `en:art-81:cl-1:def-money-bill`, and that child keeps subclauses `(a)`–`(f)`.
- Chunk metadata keeps language, part, chapter, article, and citation.

## Bengali chunks

- One parent per preamble and per article row: 171 parents.
- Every parent has at least one child.
- Every child `parent_id` points at its parent, and the parent lists that child in `child_ids`.
- 277 clause children, one per parsed clause.
- 50 definition children, one per parsed definition.
- Article ১৫২ has children `bn:art-১৫২:cl-১:def-অধিবেশন` and `bn:art-১৫২:cl-১:def-বৈঠক`.
- Article ৮১ has child `bn:art-৮১:cl-১:def-অর্থবিল`, and that child keeps subclauses `(ক)`–`(চ)`.
- Chunk metadata keeps language, part, chapter, article, and citation.

## Embeddings

- 946 child vectors: 472 English, 474 Bengali.
- No parent chunk is embedded.
- Vectors are 384-dimensional and L2-normalized.
- `data/embeddings/children.json` ids match the child ids in `data/chunks/en.json` and `data/chunks/bn.json`.
- Stored embedding records keep the original chunk `text`.
- Embedder validation must pass before treating output as current.

## Database

- Neon `chunks` holds 342 parents and 946 children.
- Only children have 384-d embeddings.
- Child ids match `data/embeddings/children.json`.
- Child rows keep a `search_vector` for keyword retrieval.
- Seed validation must pass before treating the database as current.

## Retrieval

- Retrieval searches child rows only, then expands to the parent row.
- Simple questions keep the original query first in the search-phrase list.
- Case retrieval searches the fact sentences, plus any legal search phrases the instruct model writes from those facts.
- Search stays in the query language.
- Omitted children remain searchable. A question about an omitted article, the caretaker-government chapter, or omitted provisions retrieves the omitted record.
- Hybrid candidates are reranked unless `--no-rerank` is set.
- A question with no reranked hit at or above `-8.0` returns no constitution excerpts. The instruct model then writes a refusal and does not answer the outside question.
- `OLLAMA_MODEL` is an instruct model.

## Process

- Use `.venv/bin/python`.
- Embedding reads `EMBEDDER_MODEL_NAME`, `EMBEDDER_MODEL_DIM`, `PASSAGE_PREFIX`, and `QUERY_PREFIX` from `.env`.
- Database access reads `DATABASE_URL` from `.env`.
- Retrieval and answering read `OLLAMA_HOST`, `OLLAMA_MODEL`, `RETRIEVE_TOP_K`, `PARAPHRASE_COUNT`, and `RERANKER_MODEL_NAME` from `.env`.
- Parser and chunker validation must pass before treating output as current.
- Do not commit unless asked.
