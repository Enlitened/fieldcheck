# fieldcheck

**Can we trust it? Check before you rely on it.**

fieldcheck helps a researcher or a nonprofit team answer one question: *is Claude good enough for this task, on our data?* You bring items your team has already judged by hand. fieldcheck runs Claude on the same items and tells you, in plain language:

- how often Claude agrees with your experts, with confidence intervals, compared with how often your experts agree with each other
- **where it fails**, with real examples
- what it would cost
- a clear verdict: *"suitable for X, not for Y"*

It is an **evaluation** tool, not a screening product. It never makes decisions on live research data.

**How much data you need.** Recall (the share of relevant records Claude keeps) is measured on the records your team *included*, so what matters is how many includes you have, not how many records. To show 95% recall with confidence, fieldcheck needs at least **73 includes in the test split with none missed** (110 if one is missed). With fewer, it still shows you where and how Claude fails, but it will not clear Claude for use. `fieldcheck validate` tells you up front what your test split could show.

> **Status: Milestone 3 of 6.** Data loading, validation, splitting, metrics, the runner (cost preflight, Message Batches, prompt caching, structured answers, resumable runs) and the single-file HTML report with its verdict are built and tested, and the first held-out results are in ([below](#results-so-far)). Model comparison and the failure taxonomy come in M4. See [the roadmap](#roadmap).

![The verdict card for the van_der_Valk_2021 test split: suitable as a second screener. Claude kept 103 of 112 of the team's includes (92%; 95% CI 85–96%), clearing the 80% second-screener bar but not the 95% needed to drop records unread.](docs/verdict.png)

## Try it without an API key

Every real run so far is committed in [`examples/`](examples/), without the parts that quote publishers' abstracts. Rebuild any of the reports:

```sh
uv sync
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out report.html
```

Then open `report.html`. A redacted copy of that report is at [`docs/example-report.html`](docs/example-report.html).

## Results so far

Claude Haiku 5.5, prompt tuned on dev splits and then frozen, each test split scored once ([details and all runs](examples/README.md)):

| Review (test split) | Includes | Claude kept on its own | Verdict |
|---|---|---|---|
| Sanchez-Gomez_2024 (disability, narrative skills) | 110 | 101 (92%; low end 85%) | Suitable as a second screener |
| van_der_Valk_2021 (life sciences, hair cortisol) | 112 | 103 (92%; low end 85%) | Suitable as a second screener |
| Filges_2018 (education, class size) | 38 | 32 (84%; low end 70%) | Not yet shown: too few includes |

- **Not for dropping records unread.** No way of working showed 95% recall on any review.
- **It kept what mattered most.** With unsure records checked by a person, it kept all 38 records that reached the final reviews of the first two, and 14 of 15 in Filges_2018.
- **Its confidence doesn't transfer.** A "drop only certain excludes" rule that looked safe on the first dev run missed 7 of 122 confident excludes on van_der_Valk_2021's test split. Some of those may be label questions.
- **Seven runs, $0.16 in total.**

## Why

People are told "AI can screen your literature / code your survey responses / extract your data". Most teams have no cheap, credible way to check that on their own work, so they either never adopt it or adopt it blindly. fieldcheck makes the honest middle path easy: **measure first, then decide.**

## Quick start

```sh
uv sync
uv run fieldcheck validate my_items.csv
```

`my_items.csv` needs three columns: `id`, `text`, `label` (`include` / `exclude`). An optional `label_rater2` column holds a second person's labels for the human-vs-human baseline. Any other columns are kept as metadata.

`validate` reports every problem in the file at once, shows the stratified dev/test split, and says the best recall the test split could show. Prompts may be tuned on dev only; test is scored once. Freeze the file before tuning: adding or removing rows can move records between dev and test.

## Running Claude

```sh
uv run fieldcheck run cases/systematic-review/Filges_2018/config.yaml --dry-run   # cost estimate only: nothing is answered or billed
uv run fieldcheck run cases/systematic-review/Filges_2018/config.yaml             # asks before spending
```

Before anything is billed, `run` asks to send the prompt and a sample of 20 records' text to Anthropic's free token counter, then shows an estimate, a worst case (also estimated, not an enforced limit), and exactly what will leave your machine. Then it asks again. A run:

- sends each record's **text**, with the instructions and your criteria, under an opaque request id. Item ids, labels and other columns stay local.
- uses **Message Batches** (half price) with the criteria in a **cached** system prompt, so each extra item costs only its own text.
- gets a **structured answer** per item: `decision` (include / exclude / unsure), `confidence` 1-5, `criteria_failed`, and a short `rationale` quoting the abstract.
- records refusals, truncated answers and malformed output as their own outcomes instead of hiding them, and sends temporary failures (server errors, expired requests) once more.
- writes everything to `runs/<timestamp>-…/`: config with versions and hashes, the exact prompt, raw responses, `predictions.csv` and `summary.json`. If you stop waiting, `fieldcheck run --resume runs/<folder>` picks the batch up again.

The prompt is versioned: `prompt_version` in the config picks it (default `screening-v2`), and earlier versions stay in the code so old runs can be reproduced exactly. Prompts are tuned on the dev split. `--split test` warns you: score test once, when the prompt is final. It also checks earlier runs of the same review, and warns (and the report says so) if any test record was already used in a dev run, which happens when the items file changes between runs.

Sign in once with `ant auth login` (or set `ANTHROPIC_API_KEY`).

Then build the report:

```sh
uv run fieldcheck report runs/<folder>       # writes runs/<folder>/report.html and prints the verdict
```

**How the first run shaped the prompt.** The first run (Filges_2018 dev, prompt v1) kept 12 of 16 includes with unsure records checked, at 98% specificity, for $0.02.

- **The four misses:** three were studies where class size was one factor among several (a control variable, or one predictor in a regression). The fourth was a mixed-methods class-size study that Claude excluded on study design.
- **Claude's wording and its confidence disagreed:** two of the misses were excludes Claude rated only 3 of 5 for confidence while calling the criterion "clearly not met", although the criteria say to include when in doubt.
- **Prompt v2** tells Claude to exclude only when the failure is plain from the text, and to answer unsure instead of making a low-confidence exclude. On the same dev split it kept 14 of 16, with the same specificity. It was then frozen for the test splits above.
- **Filges_2018 can't settle 95%:** its test split has 38 includes, so even a perfect run could show at most 91%. That's why the two larger reviews were scored too.

## Reading the report

`report.html` is one file with no external requests. It works offline and prints cleanly. It is written for a program lead, in this order:

1. **Verdict.** The most trusting way of working the evidence supports, judged on two things together: how many of your team's includes stay in play (recall) and how many of your team's excludes Claude rules out. The ways of working are:
   - *sole screener*: Claude's decisions stand, and a person reads only what it marks unsure or doesn't answer
   - *cautious filter*: Claude drops only the records it excludes with full confidence, and a person screens the rest
   - *second screener*: Claude and one person screen everything, and a record goes forward if either says include

   A way of working is named only when the **low end** of recall's 95% confidence interval clears its bar: your recall target (95% by default; set `recall_target` in the config or `--recall-target 90%`) for dropping records unread, and 80% for a second screener (`--second-screener-recall`; a placeholder for one human screener's recall, so set it to yours if you know it). Claude must also rule out at least half of the records your team excluded, so "keep nearly everything" never passes. If a way of working clears its bar on the headline figure but not the low end, the verdict is *not yet shown*, and it says whether this file's test split could settle it. If more than 5% of records, or of your team's includes, got no answer, it is *can't judge*. The verdict is marked **provisional** on a dev or mixed split, on a sampled run, or with fewer than 30 includes. The low end is that of a two-sided 95% interval, which in effect is 97.5% one-sided confidence.
2. **Agreement, two ways.** Every figure is shown with unsure records checked by a person (the intended use) and with them not checked (counted as excludes). Each figure has a one-line gloss and a confidence interval. WSS@95 is shown beside the best value possible on the same records. When the items file has a `label_fulltext` column, the report also says how many records from the final review Claude kept. When `label_rater2` exists, the report compares your second rater and Claude with your main label, and shows what the second rater and Claude catch together; when it doesn't, it says there is no human baseline.
3. **How much a person reads.** Recall against the number of records kept in play as Claude's less certain excludes are kept too, with the sole-screener and cautious-filter rows marked, and a table of how often Claude's excludes at each confidence level were wrong.
4. **Disagreements,** missed includes first, each with the title, Claude's reasoning, the criteria it said failed, and the abstract.
5. **Records without an answer** (refused, cut off, unreadable, errored) and any answers from a fallback model.
6. **Cost,** in total and per 1,000 records sent.
7. **Limitations,** always shown: dev versus test, sample size, possible training-data contamination, dataset shift, a person's check counted as perfect, label quality and what wasn't tested.
8. **What left your machine,** and an **appendix** with the exact prompt, settings, versions and hashes.

The report contains record text and your labels, so share it as you would the data. `fieldcheck report --redact --out FILE` writes a copy without abstracts or Claude's written reasons (which quote them). Paths in it are shown relative to your home folder. [`docs/example-report.html`](docs/example-report.html) is the van_der_Valk_2021 test run, redacted; download it and open it in a browser. `fieldcheck export RUN OUT` writes a shareable copy of a whole run folder (as in [`examples/`](examples/)), and `fieldcheck table RUN...` prints a results table across runs.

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
| Cohen's κ vs humans, and humans vs humans | Experts disagree too: the honest baseline (needs a second rater's labels) |
| Threshold sweep | Choose an operating point that meets *your* recall target |
| Flip rate across reruns | Can you rely on the same answer twice? (in `metrics.py`; reruns come in M4) |
| Cost per 1,000 items | Budget reality for lean teams |

Every metric is a pure function in [`metrics.py`](src/fieldcheck/metrics.py), tested against values worked out by hand. The report's statistics ([`assess.py`](src/fieldcheck/assess.py)) and verdict logic ([`verdict.py`](src/fieldcheck/verdict.py)) are pure, tested functions too, kept apart from the HTML.

## Data handling

Your data stays on your machine except for the API calls themselves, and those carry only the text column. Every run's `summary.json` records what was sent and where, and the report has a "what left your machine" section. A governance template you can hand to an ethics or IT office is planned.

## Roadmap

| | Milestone | Status |
|---|---|---|
| M1 | Data loader, validation, splits, metrics with tests, case-study data | ✅ |
| M2 | Runner: Message Batches, prompt caching, structured output, cost preflight | ✅ |
| M3 | Single-file HTML report with verdict | ✅ |
| M4 | Haiku / Sonnet / Opus comparison, failure taxonomy, stability | |
| M5 | Post-cutoff fresh review (contamination check), dual-screened baseline | |
| M6 | Write-up, demo video, workshop pack, one real researcher's run | |

Full design: [`docs/SPEC.md`](docs/SPEC.md).

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

The tests never call the API: the runner is tested with a fake client, and the report with real run folders made by it. GitHub Actions runs the same checks on every push ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)).

## Licence

Code: MIT. Case-study labels: SYNERGY+ (CC0); the records' titles and abstracts belong to their publishers and are not in this repo (`fieldcheck data synergy` downloads them), apart from the titles of the example records in `docs/example-report.html`. The `criteria.md` files quote openly licensed papers verbatim, and those quotes keep each paper's own licence (CC BY, or CC BY-NC for Butink_2023), cited at the top of each file.
