# fieldcheck

**Can we trust it? Check before you rely on it.**

fieldcheck helps a researcher or a nonprofit team answer one question: *is Claude good enough for this task, on our data?* You bring a few hundred items your team has already judged by hand. fieldcheck runs Claude on the same items and tells you, in plain language:

- how often Claude agrees with your experts, with confidence intervals, compared with how often your experts agree with each other
- **where it fails**, with real examples
- what it would cost
- a clear verdict: *"suitable for X, not for Y"*

It is an **evaluation** tool, not a screening product. It never makes decisions on live research data.

> **Status: Milestone 1 of 6.** Data loading, validation, dev/test splitting and the metrics library are done and tested. Running Claude and producing the report come in M2 and M3. See [the roadmap](#roadmap).

## Why

People are told "AI can screen your literature / code your survey responses / extract your data". Most teams have no cheap, credible way to check that on their own work, so they either never adopt it or adopt it blindly. fieldcheck makes the honest middle path easy: **measure first, then decide.**

## Quick start

```sh
uv sync
uv run fieldcheck validate my_items.csv
```

`my_items.csv` needs three columns: `id`, `text`, `label` (`include` / `exclude`). An optional `label_rater2` column holds a second person's labels for the human-vs-human baseline. Any other columns are kept as metadata.

`validate` reports every problem in the file at once. It warns when there are too few positive items for a reliable recall estimate, and shows the stratified dev/test split. Prompts may be tuned on dev only; test is scored once.

## Case study: systematic-review screening

Five open-access reviews from [SYNERGY+](https://github.com/asreview/synergy-dataset), one per focus area: health and work, education, economic mobility, disability and inclusion, and life sciences. That gives 5,248 records with the humans' **title/abstract-stage** decisions. Each review's screening criteria were checked against its published paper. See [`cases/systematic-review/`](cases/systematic-review/).

```sh
uv sync --group data
uv run fieldcheck data synergy      # downloads just these five reviews (a few MB)
```

## What gets measured

| Metric | Why |
|---|---|
| Recall (sensitivity), Wilson 95% CI | Missing a relevant study is the costly error |
| Specificity, precision, workload reduction | How much reading it saves, and how much noise it adds |
| WSS@95% | Standard screening metric: work saved at 95% recall |
| Cohen's κ vs humans, and humans vs humans | Experts disagree too: the honest baseline |
| Threshold sweep | Choose an operating point that meets *your* recall target |
| Flip rate across reruns | Can you rely on the same answer twice? |
| Cost per 1,000 items | Budget reality for lean teams |

Every metric is a pure function in [`metrics.py`](src/fieldcheck/metrics.py), tested against values worked out by hand.

## Data handling

Your data stays on your machine except for the API calls themselves. The report (M3) will include a "what left your machine" section, plus a governance template you can hand to an ethics or IT office.

## Roadmap

| | Milestone | Status |
|---|---|---|
| M1 | Data loader, validation, splits, metrics with tests, case-study data | ✅ |
| M2 | Runner: Message Batches, prompt caching, structured output, cost preflight | |
| M3 | Single-file HTML report with verdict | |
| M4 | Haiku / Sonnet / Opus comparison, failure taxonomy, stability | |
| M5 | Post-cutoff fresh review (contamination check), dual-screened baseline | |
| M6 | Write-up, demo video, workshop pack, one real researcher's run | |

Full design: [`docs/SPEC.md`](docs/SPEC.md).

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

## Licence

Code: MIT. Case-study data: SYNERGY+ (CC0). Review criteria are quoted from openly licensed papers, cited in each `criteria.md`.
