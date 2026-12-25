# Open issues

## Not built yet

- Bengali parser (`parser/bn.py`) and `data/parsed/bn.json`.
- Bengali chunker (`chunker/bn.py`) and `data/chunks/bn.json`.
- Embedding, index, retrieval, and answer generation.
- README still only contains the project title.

## Source limits

- Schedule bodies are not on the print pages. Articles only refer to them. Bengali schedule PDFs seen earlier were Bijoy-encoded and were not copied into the repo.
- Live English print page matched the saved raw HTML on 2026-12-25. Recheck if the ministry page changes.

## Language follow-ups

- Bengali cleaner currently replaces ZW chars with spaces. Confirm whether Bengali needs those characters kept.
- Bengali article 148 has a known HTML anomaly: `[২(ক)` instead of `(২ক)`.
- Bengali footnote count on the print page is 107, English is 106.

## Repo state

- `chunker/` and `data/chunks/` are untracked. They have not been committed.
- `.cursor/memory/` and `.cursor/index.md` are project memory, not runtime code.

## Chunking notes to watch

- Clause children currently omit nested definition text. The definition is a sibling child. Retrieval that needs both must use parent expansion or both children.
- Omitted chapter/part parent text repeats `[OMITTED]` because citation and title are the same.
