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
- Footnotes become `[fn:N]` in parsed and chunked text. Footnote bodies stay in the footnotes map.
- English cleaning strips ZW chars so the official title stays `The Constitution of the People’s Republic of Bangladesh`.
- Bengali cleaning still turns ZW chars into spaces. Revisit that when the Bengali parser is written, because ZWNJ can be meaningful in Bengali.

## Structure

- Follow HTML patterns, do not flatten the page to plain text.
- Keep omitted articles, chapters, parts, clauses, and definitions as records.
- Split Article 152 definitions, including qualifier forms such as `“session”, in relation to Parliament, means`.
- Split inline definitions outside 152: 58 `Minister`, 73A `Minister`, 81 `Money Bill`, 95 `Supreme Court`, 102 `person`.
- Keep standalone omitted stubs as their own units. Do not glue them onto the previous clause or subclause.
- Keep closing continuation lines in `continuation`, not copied into `intro` or clause lead-in text.
- Article 81 `(a)`–`(f)` belong to the `Money Bill` definition.

## Chunking

- Parent is the preamble or article.
- Child is the smaller legal unit used for retrieval.
- Clause children keep nested subclauses, items, provisos, and continuation so the clause can stand alone.
- Definition children stay separate from the clause lead-in. Article 152 clause `(1)` is only the lead-in; each definition is its own child.
- Chunk `text` keeps the legal wording. Citation and hierarchy live in metadata.

## Verification

- Exact match means text and structure.
- Parser and chunker both fail the CLI if validation fails.
