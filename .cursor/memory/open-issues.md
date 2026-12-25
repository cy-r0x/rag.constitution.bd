# Open issues

## Not built yet

- README still only contains the project title.
- The current answer model is a small 1.5B instruct model. It can omit a restriction phrase even when the right article is retrieved first.
- Case retrieval still has no reranker. Later hits in a case can still be off-topic after the needed articles appear.
- The 1.5B instruct model often restates case facts instead of writing constitution language. Retrieval then depends mainly on the fact sentences and hybrid search.

## Source limits

- Schedule bodies are not on the print pages. Articles only refer to them. Bengali schedule PDFs seen earlier were Bijoy-encoded and were not copied into the repo.
- Live English print page matched the saved raw HTML on 2026-12-25. Recheck if the ministry page changes.

## Language follow-ups

- Bengali cleaner currently replaces ZW chars with spaces. Parsed text follows the cleaned HTML. Raw ZWNJ in `বিস্‌মিল্লাহির-রহ্‌মানির` and `তদ্‌বহির্ভূত` is not restored.
- Bengali footnote count on the print page is 107, English is 106.

## Repo state

- `chunker/` and `data/chunks/` are untracked. They have not been committed.
- `.cursor/memory/` and `.cursor/index.md` are project memory, not runtime code.

## Chunking notes to watch

- Clause children currently omit nested definition text. The definition is a sibling child. Retrieval that needs both must use parent expansion or both children.
- Omitted chapter/part parent text repeats the omitted title because citation and title are the same: `[OMITTED]` in English, `[ বিলুপ্ত]` or `[বিলুপ্ত]` in Bengali.
