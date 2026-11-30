# fieldcheck

**Can we trust it? Check before you rely on it.**

fieldcheck helps a researcher or a nonprofit team answer one question: *is Claude good enough for this task, on our data?* You bring a few hundred items your team has already judged by hand. fieldcheck runs Claude on the same items and tells you, in plain language:

- how often Claude agrees with your experts, with confidence intervals, compared with how often your experts agree with each other
- **where it fails**, with real examples
- what it would cost
- a clear verdict: *"suitable for X, not for Y"*

It is an **evaluation** tool, not a screening product. It never makes decisions on live research data.

> **Status: Milestone 2 of 6.** Data loading, validation, splitting, metrics and the runner (cost preflight, Message Batches, prompt caching, structured answers, resumable runs) are built and tested. The HTML report and verdict come in M3. See [the roadmap](#roadmap).

## Why

People are told "AI can screen your literature / code your survey responses / extract your data". Most teams have no cheap, credible way to check that on their own work, so they either never adopt it or adopt it blindly. fieldcheck makes the honest middle path easy: **measure first, then decide.**

## Quick start

```sh
uv sync
uv run fieldcheck validate my_items.csv
```

`my_items.csv` needs three columns: `id`, `text`, `label` (`include` / `exclude`). An optional `label_rater2` column holds a second person's labels for the human-vs-human baseline. Any other columns are kept as metadata.

`validate` reports every problem in the file at once. It warns when there are too few positive items for a reliable recall estimate, and shows the stratified dev/test split. Prompts may be tuned on dev only; test is scored once.

## Running Claude

```sh
uv run fieldcheck run cases/systematic-review/Filges_2018/config.yaml --dry-run   # free: cost estimate only
uv run fieldcheck run cases/systematic-review/Filges_2018/config.yaml             # asks before spending
```

Before anything is billed, `run` counts the tokens (free) and shows an estimate, a hard ceiling, and exactly what will leave your machine. Then it asks. A run:

- sends each record's **text only**, under an opaque request id. Item ids, labels and other columns stay local.
- uses **Message Batches** (half price) with the criteria in a **cached** system prompt, so each extra item costs only its own text.
- gets a **structured answer** per item: `decision` (include / exclude / unsure), `confidence` 1-5, `criteria_failed`, and a short `rationale` quoting the abstract.
- records refusals, truncated answers and malformed output as their own outcomes instead of hiding them, and sends temporary failures (server errors, expired requests) once more.
- writes everything to `runs/<timestamp>-…/`: config with versions and hashes, the exact prompt, raw responses, `predictions.csv` and `summary.json`. If you stop waiting, `fieldcheck run --resume runs/<folder>` picks the batch up again.

Prompts are tuned on the dev split. `--split test` warns you: score test once, when the prompt is final.

Sign in once with `ant auth login` (or set `ANTHROPIC_API_KEY`).

**First live run** (Filges_2018 dev split, 277 abstracts, Claude Haiku 5.5, medium effort): every record answered, **$0.02 in total**, the cached prompt read 292k tokens from cache. Recall 75% (95% CI 50–90%) on only 16 human includes, specificity 98%. All four misses were records where class size was a control variable or one predictor among many: Claude applied the criteria strictly, while the review's human screeners kept anything either of them thought might qualify. That is the kind of finding the M4 failure analysis is for, and a dev-split prompt question, not a verdict.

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

Your data stays on your machine except for the API calls themselves, and those carry only the text column. Every run's `summary.json` records what was sent and where. The report (M3) will include a "what left your machine" section, plus a governance template you can hand to an ethics or IT office.

## Roadmap

| | Milestone | Status |
|---|---|---|
| M1 | Data loader, validation, splits, metrics with tests, case-study data | ✅ |
| M2 | Runner: Message Batches, prompt caching, structured output, cost preflight | ✅ |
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
