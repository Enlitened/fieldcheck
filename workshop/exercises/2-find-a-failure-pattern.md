# Exercise 2: find a failure pattern (20 minutes)

A recall figure tells you how many includes Claude missed. It doesn't tell you **which**. Two models with the same recall can miss very different studies, and that can matter more than the number.

Every include that Claude Haiku, Sonnet or Opus 5.5 missed on the five case-study test splits (135 in all) has been coded with:

- a **failure type:** `label_question` (by the abstract, the record fails the criteria as written; the team may have known something else), `missing_information` (the deciding fact isn't in the abstract), `misread` (Claude got the record or the rule wrong) or `strict_reading` (Claude read a criterion more strictly than the team did)
- a **criterion:** population, intervention, outcome, design or other
- a short **note**, paraphrasing the record without quoting it

Claude Opus 5.5 proposed the codes. A person hasn't checked them yet, so treat them as a first pass. The definitions are in [`docs/TAXONOMY.md`](../../docs/TAXONOMY.md).

## Open the codes

**Laptop or paper:** open `cases/systematic-review/failure_codes.csv` in a spreadsheet. It needs nothing installed. Filter the `model` column to `claude-haiku-5-5` (43 rows).

**Optional, laptop:** the comparison page counts the codes for you:

```sh
uv run fieldcheck compare examples/*-test-v2* examples/stability/* \
    --codes cases/systematic-review/failure_codes.csv --out compare.html
```

## In your group

1. Count Haiku's misses by `review` and `failure`. A pivot table, or sorting and counting, is enough.
2. Find the review where almost every miss has the **same failure type and criterion**. Read the notes. What do they have in common?
3. Find the review where most misses are **strict readings of one criterion**. Read the notes. Where does Claude draw the line, and where did the team draw it?
4. For each of those two reviews: what would you change, and what would you test before believing the change worked?
5. How many misses are coded `misread`? What does that suggest about the kind of mistake Claude makes here?
6. All of these were records Claude **excluded**. Would a person checking Claude's unsure records have caught them?

## Bring back to the room

One pattern, and one thing you would change because of it.
