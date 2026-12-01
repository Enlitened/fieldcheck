# fieldcheck

**Can we trust it? Check before you rely on it.**

fieldcheck helps a researcher or a nonprofit team answer one question: *is Claude good enough for this task, on our data?* You bring records your team has already judged by hand. fieldcheck runs Claude on the same records and tells you, in plain language:

- how often Claude agrees with your experts, with confidence intervals, and how often your experts agree with each other when you have a second person's labels
- **where it fails**, with real examples
- what it would cost
- a conservative verdict on which way of working, if any, the evidence supports

It is an **evaluation** tool, not a screening product. It never makes decisions on live research data. Today it does one task: include/exclude **screening of titles and abstracts for a systematic review**. Coding open-text responses and data extraction are planned (see the [spec](docs/SPEC.md)).

**How much data you need.** Recall (the share of relevant records Claude keeps) is measured on the records your team *included*, so what matters is how many includes you have, not how many records. To show 95% recall, the bar for letting Claude drop records unread, the test split needs at least **73 includes with none missed** (110 if one is missed). With fewer, fieldcheck still shows you where and how Claude fails, and may support a weaker role such as second screener. `fieldcheck validate` tells you up front what your test split could show.

> **Status: Milestone 4 of 6.** Data loading, validation, splitting, metrics, the runner (cost preflight, Message Batches, prompt caching, structured answers, resumable runs), the single-file HTML report with its verdict, and a cross-model comparison page are built and tested. Held-out results for Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5 on five reviews are in, with a failure taxonomy and stability reruns ([below](#results-so-far)). The contamination check and a two-human baseline come in M5. See [the roadmap](#roadmap).

![The verdict card for the van_der_Valk_2021 test split: second screener, provisional. Forwarding every record Claude didn't exclude kept 103 of 112 of the team's includes (92%; 95% CI 85–96%), clearing the 80% second-screener bar but not the 95% needed to drop records unread.](docs/verdict.png)

## Results so far

Three models, one prompt (tuned on dev splits with Claude Haiku 5.5, then frozen), medium effort, each test split scored once per model. "Kept" is the share of the team's includes kept in play when a person checks the records Claude marks unsure ([all runs and details](examples/README.md); [the full comparison](docs/compare.html)):

| Review (test split) | Includes | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 | Best verdict |
|---|---|---|---|---|---|
| Sanchez-Gomez_2024 (disability, narrative skills) | 110 (41%) | 101 (92%) | 104 (95%) | 99 (90%) | Second screener, provisional (all three) |
| van_der_Valk_2021 (life sciences, hair cortisol) | 112 (44%) | 103 (92%) | 103 (92%) | 103 (92%) | Cautious filter (Sonnet, just); second screener, provisional (all three) |
| Mejean_2024 (economic mobility, climate) | 67 (20%) | 54 (81%) | 59 (88%) | 51 (76%) | Not yet shown |
| Filges_2018 (education, class size) | 38 (6%) | 32 (84%) | 33 (87%) | 32 (84%) | Not yet shown |
| Butink_2023 (health and work) | 45 (2%) | 39 (87%) | 36 (80%) | 32 (71%) | Not yet shown |
| **All five, pooled** | 372 | 329 (88%) | 335 (90%) | 317 (85%) | |
| **Cost per 1,000 records** | | $0.10 | $1.47 | $3.25 | |

- **Does the cheaper model suffice? On this evidence, yes.** Haiku and Sonnet kept about as many includes: on the same records, 15 were kept only by Sonnet and 9 only by Haiku (McNemar p = 0.31). Haiku did it at a fifteenth of the cost.
- **Opus kept fewer, not more.** Sonnet kept 21 includes that Opus dropped, and Opus kept 3 that Sonnet dropped (p < 0.001). At medium effort, with a prompt tuned on Haiku, Opus read the criteria most strictly. It ruled out the most excludes (95%), but that isn't what screening needs.
- **What the dearer models do buy is steadier answers.** Asked again about the same records, Haiku changed its answer on 6.5% of them, Sonnet on 3.0% and Opus on 1.1%. For every model, the changes were almost all on answers marked unsure or below full confidence: one confident answer in 758 changed.
- **A second screener, on two reviews, provisionally,** for every model. Both are reviews where over 40% of records were includes. "Provisional" because these datasets have no second human's labels.
- **Dropping records unread: shown once, and only just.** Sonnet's cautious filter on van_der_Valk_2021 kept 111 of 112 includes. The low end of its interval, 95.1%, just clears 95%, and one more miss would undo it. One result of fifteen landing just over a bar is a reason to test on more records, not proof.
- **Why Claude misses includes.** All 135 misses were coded by Claude. A person's check of a sample is planned for M5, with experienced screeners; a blind second Claude pass on 15 of them agreed on the type for 11. About half look like possible label errors: they fail the criteria as written, judging by the abstract. On van_der_Valk_2021, all three models missed the same 9 records, none of which mentions hair cortisol. Most of the rest are Claude reading a criterion more strictly than a "when in doubt, include" team. None was coded as Claude misreading the record. See [the taxonomy](docs/TAXONOMY.md).
- **Cost.** M3's nine Haiku runs cost $0.42. M4's Sonnet and Opus test runs and every model's stability reruns cost $20.89, against a preflight estimate of $46 made before any Sonnet or Opus output had been measured.

## Try it without an API key

Every real run is committed in [`examples/`](examples/), without the parts that quote publishers' abstracts. Rebuild any of the reports:

```sh
uv sync
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out report.html
uv run fieldcheck compare examples/*-test-v2* examples/stability/* \
    --codes cases/systematic-review/failure_codes.csv \
    --second-pass cases/systematic-review/failure_codes_second_pass.csv --out compare.html
```

Then open `report.html` or `compare.html`. A redacted copy of that report is at [`docs/example-report.html`](docs/example-report.html), and of the comparison at [`docs/compare.html`](docs/compare.html) (download them and open them in a browser).

## Why

People are told "AI can screen your literature / code your survey responses / extract your data". Most teams have no cheap, credible way to check that on their own work, so they either never adopt it or adopt it blindly. fieldcheck makes the honest middle path easy: **measure first, then decide.**

## Evaluate your own review

You need [uv](https://docs.astral.sh/uv/) and an Anthropic API key (sign in once with `ant auth login`, or set `ANTHROPIC_API_KEY`). Make a folder with three files:

**`items.csv`**, one row per record, saved as CSV UTF-8:

```csv
id,text,label
R001,"Title: Smaller classes and reading scores

Abstract: We compared...",include
R002,"Title: School meals and attendance

Abstract: ...",exclude
```

`label` is your team's title/abstract decision (`include` / `exclude`). An optional `label_rater2` column holds a second person's independent labels, for the human-vs-human baseline, and an optional `label_fulltext` column holds the final full-text decision. Any other columns are kept as metadata and never sent.

**`criteria.md`**, your criteria in your own words. The first `# ` heading is the review topic. If the file has a `## Criteria given to the screener` section, only that section is sent; otherwise the whole file is.

```markdown
# Small class sizes and student achievement

## Criteria given to the screener

1. Is the intervention a reduction in class size?
2. Are the participants school students in general education?
```

**`config.yaml`**:

```yaml
name: my_review
items: items.csv
criteria: criteria.md
model: claude-haiku-5-5
effort: medium
split: dev          # tune on dev; score test once, when the prompt is final
```

Then:

```sh
uv run fieldcheck validate items.csv              # checks the file; says what the test split could show
uv run fieldcheck run config.yaml --dry-run       # cost estimate; nothing is answered or billed
uv run fieldcheck run config.yaml                 # asks before spending
uv run fieldcheck report runs/<folder>            # writes runs/<folder>/report.html and prints the verdict
```

Freeze `items.csv` before you start tuning: adding or removing rows can move records between dev and test. When the prompt and criteria are final, run once more with `split: test`.

## What a run does

Before anything is billed, `run` asks to send the prompt and a sample of 20 records' text to Anthropic's free token counter, then shows an estimate, a worst case (also estimated, not an enforced limit), and exactly what will leave your machine. Output length (Claude's thinking and answer) can't be counted in advance. For Claude Haiku, Sonnet and Opus 5.5 at medium effort, the estimate uses the lengths measured on the case-study runs, rounded up (300, 200 and 250 tokens per record); otherwise it uses a cautious guess, and it says which. The worst case still assumes every answer runs to `max_tokens`. Then it asks again. A run:

- sends each record's **text**, with the instructions and your criteria, under an opaque request id. Item ids, labels and other columns stay local.
- uses **Message Batches** (half price) with the criteria in a **cached** system prompt, so each extra record costs its own text plus a cheap cache read.
- gets a **structured answer** per record: `decision` (include / exclude / unsure), `confidence` 1-5, `criteria_failed`, and a short `rationale` quoting the abstract.
- records refusals, truncated answers and malformed output as their own outcomes instead of hiding them, and sends temporary failures (server errors, expired requests) once more.
- writes everything to `runs/<timestamp>-…/`: config with versions and hashes, the exact prompt, raw responses, `predictions.csv` and `summary.json`. If you stop waiting, `fieldcheck run --resume runs/<folder>` picks the batch up again, and asks before sending anything new.

The prompt is versioned: `prompt_version` in the config picks it (default `screening-v2`), and earlier versions stay in the code so old runs can be reproduced exactly. `--split test` warns you to score test once. It also checks earlier runs of the same review in the same `runs/` folder, and warns (and the report says so) if a test record was already sent in a dev run or scored in an earlier test run.

## Reading the report

`report.html` is one file with no external requests. It works offline and prints cleanly. It is written for a program lead, in this order:

1. **Verdict.** The most trusting way of working the evidence supports, judged on two things together: how many of your team's includes stay in play (recall) and how many of your team's excludes Claude rules out. The ways of working are:
   - *sole screener*: Claude's decisions stand; its includes go on to full text and a person reads only what it marks unsure or doesn't answer
   - *cautious filter*: Claude drops only the records it excludes with full confidence, and a person screens the rest
   - *second screener*: Claude and one person screen everything, and a record goes forward unless both exclude it

   A way of working is named only when the **low end** of recall's 95% confidence interval clears its bar: your recall target (95% by default; set `recall_target` in the config or `--recall-target 90%`) for dropping records unread, and 80% for a second screener (`--second-screener-recall`; a placeholder for one human screener's recall, so set it to yours if you know it). Claude must also rule out at least half of the records your team excluded, so "keep nearly everything" never passes. If a way of working clears its bar on the headline figure but not the low end, the verdict is *not yet shown*, with an estimate of the includes a test set would need. If more than 5% of records, or of your team's includes, got no answer, it is *can't judge*. The verdict is marked **provisional** on a dev or mixed split, on a sampled run, with fewer than 30 includes, or for a second screener with no second-rater labels. The low end is that of a two-sided 95% interval, in effect 97.5% one-sided confidence.
2. **Agreement, two ways.** Every figure is shown with unsure records checked by a person (the intended use) and with them not checked (counted as excludes), each with a one-line gloss and a confidence interval. WSS@95 is shown with ties read in random order, beside its worst case and the best possible on the same records. With a `label_fulltext` column, the report says how many records from the final review Claude kept. With `label_rater2`, it compares your second rater and Claude with your main label; without it, it says there is no human baseline.
3. **How much a person reads.** Recall against the number of records kept in play as Claude's less certain excludes are kept too, with the sole-screener and cautious-filter rows marked, and a table of how often Claude's excludes at each confidence level were wrong.
4. **Disagreements,** missed includes first, each with the title, Claude's reasoning, the criteria it said failed, and the abstract.
5. **Records without an answer** (refused, cut off, unreadable, errored) and any answers from a fallback model.
6. **Cost,** in total and per 1,000 records sent, estimated from token counts and list prices.
7. **Limitations,** always shown: dev versus test, sample size, possible training-data contamination, dataset shift, a person's check counted as perfect, label quality and what wasn't tested.
8. **What left your machine,** and an **appendix** with the exact prompt, settings, versions and hashes.

The report contains record text and your labels, so share it as you would the data. `fieldcheck report --redact --out FILE` writes a copy without abstracts, Claude's written reasons or error details. `fieldcheck export RUN OUT` writes a shareable copy of a whole run folder (as in [`examples/`](examples/)); it keeps the short notes naming the criteria a record fails, which can paraphrase it. `fieldcheck table RUN...` prints a results table across runs. `fieldcheck compare RUN... [--codes FILE]` writes one page comparing models on the same records: results per model and review, paired McNemar tests, cost against includes kept, the failure taxonomy and, given `--stability` reruns (made with `fieldcheck run --stability`), how often answers change. Paths are shown relative to your home folder.

## Case study: systematic-review screening

Five open-access reviews from [SYNERGY+](https://github.com/asreview/synergy-dataset), chosen to cover five fields: health and work, education, economic mobility, disability and inclusion, and life sciences. That gives 5,248 records with the humans' **title/abstract-stage** decisions. Each review's screening criteria were checked against its published paper. See [`cases/systematic-review/`](cases/systematic-review/). Download the records first (no API key needed), then run any of the configs:

```sh
uv sync --group data
uv run fieldcheck data synergy      # downloads just these five reviews (a few MB)
uv run fieldcheck run cases/systematic-review/Filges_2018/config.yaml --dry-run
```

**How the first run shaped the prompt.** The first run (Filges_2018 dev, prompt v1) kept 12 of 16 includes with unsure records checked, at 98% specificity, for $0.02.

- **The four misses:** three were studies where class size was one factor among several (a control variable, or one predictor in a regression). The fourth was a mixed-methods class-size study that Claude excluded on study design.
- **Claude's wording and its confidence disagreed:** two of the misses were excludes Claude rated only 3 of 5 for confidence while calling the criterion "clearly not met", although the criteria say to include when in doubt.
- **Prompt v2** tells Claude to exclude only when the failure is plain from the text, and to answer unsure instead of making a low-confidence exclude. On the same dev split it kept 14 of 16 with unsure records checked, at the same specificity; its own includes alone fell from 10 to 8 and it marked more records unsure. With 16 includes and no reruns, that is a direction, not a measurement. v2 was then frozen for every test split.

## What gets measured

| Metric | Why |
|---|---|
| Recall (sensitivity), Wilson 95% CI | Missing a relevant study is the costly error |
| Specificity, precision, workload reduction | How much reading it saves, and how much noise it adds |
| WSS@95% | Standard screening metric: work saved at 95% recall |
| Cohen's κ vs humans, and humans vs humans | Experts disagree too: the honest baseline (needs a second rater's labels) |
| Threshold sweep and confidence table | Choose an operating point, and see whether Claude's confidence means anything |
| Flip rate across reruns | Can you rely on the same answer twice? (`fieldcheck run --stability`, shown by `fieldcheck compare`) |
| Paired comparison (McNemar) | Does one model keep includes the other drops, on the same records? |
| Cost per 1,000 records | Budget reality for lean teams |

Every metric is a pure function in [`metrics.py`](src/fieldcheck/metrics.py), tested against values worked out by hand. The report's statistics ([`assess.py`](src/fieldcheck/assess.py)) and verdict logic ([`verdict.py`](src/fieldcheck/verdict.py)) are pure, tested functions too, kept apart from the HTML.

## Data handling

Your data stays on your machine except for the API calls themselves, and those carry only the text column, with the instructions and your criteria. Every run's `summary.json` records what was sent and where, and the report has a "what left your machine" section. By default a run uses Message Batches, which Anthropic keeps for up to 29 days unless you delete them, and which a zero data retention agreement doesn't cover; `mode: sync` sends direct calls instead, at twice the price.

- [`docs/GOVERNANCE.md`](docs/GOVERNANCE.md) is a template to hand to an ethics, IT or privacy office, or a procurement team: what is sent and kept, regions, who can see it, how to stop and delete, the cross-border rules in Australia, New Zealand, Singapore and other Asia-Pacific countries, then procurement notes. It isn't legal advice; every claim links its source.
- `fieldcheck governance RUN_FOLDER` prints a run's facts for the template, offline: model, endpoint, region, records and fields sent, with the commands to delete its batches.

## Deciding, and teaching others

- [`docs/DECIDING.md`](docs/DECIDING.md): one page from "should we use Claude for screening?" to a decision. What each verdict lets a team do, what to check first, when to stop, and what it costs.
- [`workshop/`](workshop/): "Measure first: testing AI on your own work", a 90-minute session for nonprofit and research teams, with a timed outline, facilitator notes, three exercises that run offline on the committed examples (no API key), a handout and a checklist.

## Independence and interests

fieldcheck is my own project. It isn't affiliated with, funded by or endorsed by Anthropic or any screening-tool vendor, and I pay for the API calls myself. I'm an AI engineer, and this is also part of my portfolio: I work with these models and I'm interested in roles that deploy them, so I'm not a neutral party. That's why every prompt, run and result is published here, including the many where Claude falls short.

Questions, corrections and offers to help are welcome as [GitHub issues](../../issues).

## Roadmap

| | Milestone | Status |
|---|---|---|
| M1 | Data loader, validation, splits, metrics with tests, case-study data | ✅ |
| M2 | Runner: Message Batches, prompt caching, structured output, cost preflight | ✅ |
| M3 | Single-file HTML report with verdict; first held-out results | ✅ |
| M4 | Haiku / Sonnet / Opus comparison, failure taxonomy, stability | ✅ |
| M5 | Post-cutoff fresh review (contamination check), dual-screened baseline, a person's check of the failure codes | |
| M6 | Write-up, demo video, workshop pack, one real researcher's run | Workshop pack, decision guide and governance template ✅; the rest to come |

Full design: [`docs/SPEC.md`](docs/SPEC.md). If you can help with M5 or M6, see [`docs/OUTREACH.md`](docs/OUTREACH.md).

## Development

```sh
uv run pytest
uv run ruff check . && uv run ruff format --check .
```

The tests never call the API: the runner is tested with a fake client, the report with real run folders made by it, and the committed example runs with their published verdicts and table. GitHub Actions runs the same checks on every push ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)).

## Licence

Code: MIT. Case-study labels: SYNERGY+ (CC0); the records' titles and abstracts belong to their publishers and are not in this repo (`fieldcheck data synergy` downloads them), apart from the titles of the example records in `docs/example-report.html` and `docs/compare.html`. The failure codes in `cases/systematic-review/failure_codes.csv` are short paraphrased notes; they don't quote the records. The `criteria.md` files quote openly licensed papers verbatim, and those quotes keep each paper's own licence (CC BY, or CC BY-NC for Butink_2023), cited at the top of each file.
