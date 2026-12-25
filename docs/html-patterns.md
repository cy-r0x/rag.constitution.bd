# HTML patterns in the constitution print pages

Sources:

- English: `sources/html/act-print-367.en.html` and cleaned copy `sources/html/cleaned/act-print-367.en.html`
- Bengali: `sources/html/act-print-957.bn.html` and cleaned copy `sources/html/cleaned/act-print-957.bn.html`

Both files are print layouts of the same constitution. They share one skeleton. The parser should follow these patterns, not flatten the page to plain text.

Observed counts on both languages:

| Unit | Count |
|---|---|
| Parts | 13 |
| Chapters | 14 |
| Article rows (`.txt-head` + `.txt-details`) | 170 |
| English footnotes | 106 |
| Bengali footnotes | 107 |

The schedule bodies are not on these print pages. Articles only refer to them, for example Article 47 / অনুচ্ছেদ ৪৭ and the First Schedule / প্রথম তফসিল.

---

## 1. Page skeleton

Order on the page:

1. Title in `h3`
2. Bismillah / opening invocation
3. Preamble (`PREAMBLE` / `প্রস্তাবনা`)
4. Articles, grouped by part and optional chapter
5. Endnote list in `.footnoteListAll`

Each article is one `.row.lineremoves` containing:

- optional `.act-part-group`
- optional `.act-chapter-group`
- `.txt-head` = marginal title
- `.txt-details` = article body, including the article number

The article number lives in the body, not in the heading.

```html
<div class="col-sm-3 txt-head">The Republic</div>
<div class="col-sm-9 txt-details">
  1. Bangladesh is a unitary, independent, sovereign Republic ...
</div>
```

---

## 2. Title and preamble

English title:

```text
The Constitution of the People's Republic of Bangladesh
```

Bengali title:

```text
গণপ্রজাতন্ত্রী বাংলাদেশের সংবিধান
```

Preamble markers:

- English: `PREAMBLE`
- Bengali: `প্রস্তাবনা`

The preamble is a sequence of paragraphs, not numbered articles. English preamble paragraphs are `<p style="text-align:center">`. Bengali preamble paragraphs are plain `<p>`.

The opening invocation is wrapped in amendment brackets and footnotes:

```html
<span class="footnote" title="...">...</span>[BISMILLAH-AR-RAHMAN-AR-RAHIM
...
In the name of the Creator, the Merciful.]
```

---

## 3. Parts

Selector: `.act-part-group` with `.act-part-no` and `.act-part-name`.

English part numbers use Roman numerals: `Part I`, `Part VIA`, `Part IXA`.

Bengali part numbers use ordinal words: `প্রথম ভাগ`, `ষষ্ঠ ক ভাগ`, `নবম-ক ভাগ`.

A part header appears on the first article row of that part. Later rows in the same part have no part header. The parser must carry the current part forward.

Part IXA / নবম-ক ভাগ has a footnote glued to the part number:

```text
84 Part IXA
88 নবম-ক ভাগ
```

Omitted part:

| Language | Part no | Part name | Following article row |
|---|---|---|---|
| EN | `Part VIA` | `[THE NATIONAL PARTY-Omitted]` | head `[Omitted]`, body `Omitted by the Constitution (Fifteenth Amendment) Act, 2011 ... Section 34.` |
| BN | `ষষ্ঠ ক ভাগ-জাতীয়দল` | omission note as the part name | head `[বিলুপ্ত]`, body is the same omission note |

---

## 4. Chapters

Selector: `.act-chapter-group` with `.act-chapter-no` and `.act-chapter-name`.

English: `Chapter I`, `Chapter IIA`.

Bengali: `১ম পরিচ্ছেদ`, `২ক পরিচ্ছেদ`, `৩য় পরিচ্ছেদ`.

Chapters appear only inside some parts: IV, V, VI, IX. Parts I, II, III, VII, VIII, IXA, X, XI have articles directly under the part.

A chapter header appears on the first article row of that chapter. Carry the current chapter forward until the next chapter or part.

Chapter numbers can also carry a footnote:

```text
32 Chapter I
61 Chapter I
30 ১ম পরিচ্ছেদ
```

Omitted chapter:

- EN: `Chapter IIA` / `NON PARTY CARE TAKER GOVERNMENT`, next row head `[OMITTED]`
- BN: `২ক পরিচ্ছেদ`, chapter name includes the omission note, next row head `[ বিলুপ্ত]`

---

## 5. Article heading and body

`.txt-head` is the short title. `.txt-details` is the operative text.

Heading patterns:

| Pattern | Example |
|---|---|
| Normal title | `The capital` / `রাজধানী` |
| Title contains a footnote | BN Article 68 head: `সংসদ-সদস্যদের 40 [পারিশ্রমিক] প্রভৃতি` |
| Omitted article, number missing | EN `[OMITTED]` or `[Omitted]` |
| Omitted article, number kept in head | BN `৫৮ক [বিলুপ্ত]` |
| Omitted article, number kept in body | `92A. [Authorisation of expenditure ... omitted ...]` / `৯২ক। [ ... বিলুপ্ত।]` |

Body markup variants:

- Raw text with line breaks: Article 1, Article 4, Article 5
- Wrapped in `<p>`: Article 6, Article 7A, most Bengali articles
- Mixed: some English articles use `<p>`, some do not

The parser should take `.txt-details` text as a sequence of lines/paragraphs, then apply numbering rules.

---

## 6. Article numbers

English article number pattern:

```text
<digits><optional letter>.
```

Examples: `1.`, `2A.`, `7A.`, `7B.`, `18A.`, `23A.`, `47A.`, `58A.`, `73A.`, `92A.`, `116A.`, `141A.`, `141B.`, `141C.`, `145A.`

Bengali article number pattern:

```text
<bengali digits><optional ক/খ> followed by । or ৷
```

Examples: `১`, `২ক`, `৪ক`, `৭ক`, `৭খ`, `১৮ক`, `২৩ক`, `৪৭ক`, `৫৮ক`, `৭৩ক`, `৯২ক`, `১১৬ক`, `১৪১ক`, `১৪১খ`, `১৪১গ`, `১৪৫ক`

Letter mapping for metadata:

| BN | EN |
|---|---|
| ক | A |
| খ | B |
| গ | C |

Punctuation after the number is inconsistent:

- EN usually `.`
- BN uses `।` or `৷`
- Sometimes no space after the stop: `৭খ।সংবিধানের`, `১০২।(১)`, `১৫০।(১)`
- Sometimes a space before the stop: `১১৮ ।`

A footnote number often appears immediately before the article number:

```text
5 [2A. The state religion ...]
7 [4A. The Portrait ...]
9 [6. (1) The citizenship ...]
5 [২ক। প্রজাতন্ত্রের রাষ্ট্রধর্ম ...]
6 [ ৪ক। জাতির পিতা ...]
```

Rule: strip leading footnote markers and opening `[` before reading the article number.

Lettered articles found in both files:

`2A, 4A, 7A, 7B, 18A, 23A, 47A, 58A, 73A, 92A, 116A, 141A, 141B, 141C, 145A`

---

## 7. Clauses

A clause is a parenthetical number at the start of a unit.

English:

```text
(1) (2) (3) (1A) (2A) (3A) (4A)
```

Bengali:

```text
(১) (২) (৩) (১ক) (২ক) (৩ক) (৪ক)
```

Examples:

```text
5. (1) The capital of the Republic is [Dhaka].
(2) The boundaries of the capital shall be determined by law.
```

```text
৫৷ (১) প্রজাতন্ত্রের রাজধানী ঢাকা৷
(২) রাজধানীর সীমানা আইনের দ্বারা নির্ধারিত হইবে৷
```

Some articles have no clauses. The whole body is one unit: Article 1, Article 3, Article 22, Article 32.

Clause `(1)` can sit on the same line as the article number:

```text
4. (1) The national anthem ...
৪৷ (১) প্রজাতন্ত্রের জাতীয় সঙ্গীত ...
```

One known Bengali anomaly: Article 148 has `[২(ক)` instead of `(২ক)`.

---

## 8. Sub-clauses and nested items

First nested level is a letter:

- EN: `(a) (b) (c) ...`
- BN: `(ক) (খ) (গ) ...`

Second nested level:

- EN: roman numerals `(i) (ii) (iii)`, also omitted markers for `(aa)`, `(dd)`
- BN: vowels `(অ) (আ) (ই) (ঈ) (উ)`. Doubled letters such as `(কক)`, `(ঘঘ)` appear in omission notes. Article ৮৮ has same-line `(খ) (অ)`.

Article 2 / অনুচ্ছেদ ২ has sub-clauses and no numbered clauses:

```text
2. The territory of the Republic shall comprise –
(a) ...
(b) ...
```

Article 7A splits one clause across several `<p>` tags:

```text
[7A. (1) If any person ... means-
(a) abrogates ...
(b) subverts ...
his such act shall be sedition ...
(2) If any person-
(a) abets ...
```

The parser must join continuation paragraphs that do not start a new clause or sub-clause.

---

## 9. Provisos

English:

- `Provided that ...`
- `Provided further that ...`

Bengali:

- `তবে শর্ত থাকে যে, ...`
- `তবে আরও শর্ত থাকে যে, ...`

A proviso belongs to the clause immediately above it. Example: Article 50(1) ends with a colon, then `Provided that notwithstanding the expiration of his term ...`.

A proviso can itself contain sub-clauses, as in Article 38.

---

## 10. Definitions and interpretation

Article 152 / অনুচ্ছেদ ১৫২ is a definition list inside clause `(1)`.

English definition pattern:

```text
“term” means ...
“term” includes ...
```

Bengali definition pattern:

```text
"term" অর্থ ...
"term" বলিতে ...
```

Some definitions contain nested sub-clauses, for example `"disciplined force" means – (a) ... (b) ... (c) ...`.

Omitted definitions appear as `[ * * * ]` or `[* * *]` with a footnote.

Article 152 clause `(2)` is a normal clause, not a definition.

Article 81 / অনুচ্ছেদ ৮১ also defines `"Money Bill"` / `"অর্থবিল"` inside the article body.

---

## 11. Footnotes and amendment marks

Inline footnote:

```html
<span class="footnote" title="NOTE TEXT">
  <span class="word-formet"><sup class="en">8</sup></span>
</span>
```

Bengali uses `sup.bn`. The visible number is the footnote id. The note text is in `title`. The same notes are repeated at the bottom in `li.footnoteList`.

Amendment brackets mark substituted or inserted text:

```text
[Dhaka]
[Bangla]
[2A. The state religion ...]
```

Omission marks:

```text
[***]
[* * *]
[ * * * ]
```

Footnotes can attach to:

- a word: `[Dhaka]`
- a whole article: `[2A. ...]`
- a clause: `[(1) ...]`
- a proviso
- a part or chapter number
- an omitted stub: `33 [***]`

Keep the current legal text. Store footnote ids and note text as metadata. Do not drop `[Dhaka]` just because it is inside brackets.

---

## 12. Omitted nodes

These rows are still present in the HTML and must be kept as omitted records.

| Kind | EN marker | BN marker | How to recover the number |
|---|---|---|---|
| Article 58A | head `[OMITTED]`, body `33 [***]` | head `৫৮ক [বিলুপ্ত]`, body `31 [***]` | EN: footnote title `Article 58A was omitted...`; BN: heading `৫৮ক` |
| Chapter IIA | head `[OMITTED]`, body `Omitted by ... section 21.` | head `[ বিলুপ্ত]`, body omission sentence | chapter header `Chapter IIA` / `২ক পরিচ্ছেদ` |
| Article 92A | head `[Omitted]`, body starts `92A.` | head `[বিলুপ্ত]`, body starts `৯২ক।` | number is in the body |
| Part VIA | head `[Omitted]`, body `Omitted by ... Section 34.` | head `[বিলুপ্ত]`, body omission sentence | part header `Part VIA` / `ষষ্ঠ ক ভাগ` |

Omitted clauses inside a live article also appear as `[***]` after a footnote. Those are not separate articles.

---

## 13. Cross-references and links

Article bodies contain internal references:

- EN: `article 56`, `clause (3) of article 56`, `Part II`, `Third Schedule`
- BN: `৫৬ অনুচ্ছেদ`, `(২) দফা`, `তৃতীয় তফসিল`

Some phrases are outbound links to other laws:

```html
<a href="/act-73.html" title="General Clauses Act, 1897">General Clauses Act, 1897</a>
```

Keep the link text. The href is optional metadata.

---

## 14. Language and character patterns

English:

- curly quotes `“ ”`
- apostrophes
- en-dash `–` before lists
- occasional source typos: `formar`, `form the date`, `in accordance which clause (2)`

Bengali:

- digits `০১২৩৪৫৬৭৮৯`
- dari `।` and `৷`
- both ASCII quotes and `“ ”`
- ZWNJ / broken conjuncts in the raw file, partly normalized in the cleaned file

Normalize for matching, keep original text for citation.

---

## 15. Noise that is not legal structure

Raw HTML contains thousands of empty lines, indent spaces, `.clbr`, `.na`, and `&nbsp;`. Cleaned HTML removes that noise.

Ignore for parsing:

- print CSS and leftover comment text in `<head>`
- empty search/back section
- decorative `<hr>` and line images
- copyright footer

Use:

- cleaned HTML as parser input
- raw HTML only as the downloaded source of truth

---

## 16. Parser walk, in pattern order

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

This pattern list is the contract for the parser and for parent-child chunks: part/chapter/article as context, article as parent, clause or definition as child.
