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

## English chunks

- One parent per preamble and per article row: 171 parents.
- Every parent has at least one child.
- Every child `parent_id` points at its parent, and the parent lists that child in `child_ids`.
- 277 clause children, one per parsed clause.
- 49 definition children, one per parsed definition.
- Article 152 has children `en:art-152:cl-1:def-session` and `en:art-152:cl-1:def-sitting`.
- Article 81 has child `en:art-81:cl-1:def-money-bill`, and that child keeps subclauses `(a)`–`(f)`.
- Chunk metadata keeps language, part, chapter, article, and citation.

## Process

- Use `.venv/bin/python`.
- Parser and chunker validation must pass before treating output as current.
- Do not commit unless asked.
