# Experiment: can DSPy tune the screening prompt for Opus?

**Status (23 December 2026): built and tested offline. Not run: no results yet.**

Prompt v2 was tuned by hand on Haiku, then used unchanged for Sonnet and Opus. Opus kept the fewest of the teams' includes (317 of 372), and 23 of its 55 misses were coded as a stricter reading than the team's. This experiment asks whether [DSPy](https://dspy.ai)'s GEPA optimizer can find guidance that fixes that without keeping too much.

```sh
uv sync --group data --group optimize
uv run fieldcheck data synergy                    # the public records
alias gepa='uv run --group optimize python experiments/dspy_gepa/optimize.py'
gepa plan               # sends nothing: the data, the estimate
gepa baseline --yes     # prompt v2 on the experiment's records
gepa optimize --yes     # the search
gepa check --yes        # the new prompt against v2, and the rule below
```

Estimated at about $12 in all, with a hard cap of $20 across the phases (`--cap`). Answers are saved in `runs/dspy-gepa/` (git-ignored) and never paid for twice. The cap can't see a request that was billed but timed out and was sent again.

## Design

- **DSPy only drives the search.** fieldcheck's runner builds every request, so a prompt is scored as a real run would send it. DSPy is in the `optimize` dependency group; the package doesn't need it. A winning prompt would be added to `screening.py` as plain text.
- **Only the answering guidance changes.** The task, the team's criteria, the answer format and the warning about instructions inside records are fixed. The starting point is v2, character for character.
- **Dev records only.** Butink_2023, Filges_2018 and Sanchez-Gomez_2024 are split into training and validation halves, with one exclude per include. Mejean_2024 is held out of the search as a check that the guidance carries over to a review it wasn't tuned on.
- **van_der_Valk_2021 is left out.** All 27 coded misses there are possible label errors, so a search would learn that team's unwritten rule.
- **Scoring:** losing an include costs 1 and keeping an exclude costs 0.5. "Unsure" counts as kept.
- **Claude Opus 5.5 screens**, to match the published results. Claude Opus 5.6 rewrites the guidance. It needs 30-day data retention; only public records are sent.

## Rules set before any result

1. After `baseline`: stop if v2 missed fewer than 8 includes in the training and validation records. There would be too little to learn from.
2. After `check`: take the new prompt further only if it keeps at least 3 more includes net across validation and check, keeps no fewer on Mejean_2024, rules out at most 5 percentage points fewer of Mejean_2024's excludes, and every record got an answer.
3. Read the prompt. Reject it if it names anything specific to a review.

## What it can't show

Passing means "worth testing", not "better". Validation picks the winner, so its score is flattering, and the check has only 29 includes. The choice of reviews also used the failure codes, which come from the test splits. The existing test splits have been scored and studied, so they can't settle it either.

A real claim needs new reviews, with v2 and the new prompt scored once on the same records. That means choosing reviews and writing their criteria files from the papers before anything is run. The gain would be a few includes in every hundred, so plan for about 300 includes, as in the five-review comparison.

## Baseline result (2026-12-23)

Prompt v2 on Opus 5.5, $1.73, every record answered:

| Records | Includes kept | Excludes ruled out |
|---|---|---|
| train | 35/41 | 35/41 |
| validation | 36/42 | 40/42 |
| check (Mejean_2024) | 23/29 | 50/58 |

12 includes were missed in the search data, so rule 1 allows `optimize`. It has not been run.

Claude (Opus 5.6) then read those 12 misses against the criteria. This was one reading, made
after the rules were set, and it is not part of them. In 7 the label appears to contradict the
written criteria: W2012174225, W2005681102, W2162147021, W2617490918, W2071909735 (Butink_2023),
W3168109962 (Sanchez-Gomez_2024) and W2514562079 (Filges_2018). The other 5 are arguable:
W1979351102, W1974566083, W2536042301, W2780693429 and W2253027725. The 6 misses in the check
data were left unread, so that it stays unseen.

## Side question: Opus 5.6 as the screener

`compare` runs prompt v2, unchanged, on Opus 5.6 over the same 253 records. How it will be read,
written before any Opus 5.6 answer:

- Keeping the 5 arguable misses counts for it. Keeping the 7 suspect labels doesn't, because those
  records appear to break the written criteria.
- Excludes ruled out may fall by at most 5 percentage points over all records.
- 112 includes can only show a large difference. A clear gain means "worth running on the full
  test splits", not "better".

### Result (2026-12-23)

Every record answered; $1.54 for Opus 5.6.

| Model | Includes kept | Excludes ruled out | Unsure |
|---|---|---|---|
| Opus 5.5 | 94/112 | 125/141 | 41 |
| Opus 5.6 | 98/112 | 116/141 | 50 |

**Fails the rule above**: excludes ruled out fell by 6.4 points (at most 5 allowed). Opus 5.6 kept
4 includes that 5.5 lost and lost none that 5.5 kept (exact McNemar p = 0.13). It kept 2 of the 5
arguable misses and 1 of the 7 suspect labels; the fourth was in the check data. It also kept 10
excludes that 5.5 ruled out, against 1 the other way (p = 0.01). So it looks more lenient, and
this sample doesn't show that it screens better. Each model was run once, at medium effort.

## Blind check of the suspect labels

The 7 suspect labels are one model's reading. `blind_sheet.py make` builds a page on which a
person judges them again, and `blind_sheet.py score` reads the answers. Neither sends anything.

**Don't open this file, `optimize.py` or `blind_sheet.py` before filling in the sheet.**

The sheet has 24 numbered records in random order within each review: the 7 suspect labels, the 5
arguable misses, and 12 comparison records (6 includes, 6 excludes) drawn at random from those where
the team and both Opus models agreed. It shows the text and criteria the models saw, and nothing
about labels, models or groups.

How it will be read, written before anyone filled it in:

- Usable only if the reader matches the team on at least 10 of the 12 comparison records.
- A suspect label counts as probably wrong if the reader excludes the record and names a criterion
  it fails. "Unsure" and "include" count for the team's label.
- It is one reader's view. The team may have known something the abstract doesn't say, and nothing
  here changes the published labels or results.
