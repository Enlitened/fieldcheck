# fieldcheck — "Can we trust it?" eval kit for researchers

*Spec v0.4, 2026-12-01. Sections marked (planned) aren't built yet.*

## 1. One-line pitch

A researcher brings a few hundred items they have already judged by hand. fieldcheck runs Claude on the same items and returns a plain-language report: how often Claude agrees with experts, where it fails, what it costs, and a clear "safe for X, not for Y" verdict, before anyone relies on it.

## 2. Why this exists

Researchers and lean nonprofits hear "AI can do your screening/coding/extraction" but have no cheap, credible way to check that claim **on their own data**. Vendor benchmarks don't match their question. Most teams either never adopt the tool or adopt it blindly. fieldcheck makes the honest middle path easy: measure first, then decide.

Goal: help researchers and nonprofits evaluate Claude on their own questions and data before they rely on it, be plain about its limits, and leave behind reusable evaluation templates.

## 3. Users

| User | Needs | Touchpoint |
|---|---|---|
| **Researcher / program lead** (non-engineer) | A trustworthy answer in their own terms, not ML jargon | HTML report, one-page verdict |
| **Research support / data person** | Runs it, adapts the prompt to their criteria, no infra | CLI + YAML config (a notebook later) |
| **Architect / partner engineer** | Reuses the template across partners, compares models and costs | Python package, eval templates |

## 4. Scope

### v1 (MVP): binary screening
Include/exclude decisions against written criteria. Flagship case study: **title/abstract screening for systematic reviews.**

### v2: multi-class qualitative coding
Coding open-text survey responses or interview snippets against a codebook. This is a very common nonprofit and social-science task, so it widens the audience.

### v3 (stretch): structured extraction
Pulling fields (sample size, intervention, outcome) from papers or reports, scored field by field.

### Non-goals
- Not a screening product or a replacement for ASReview, Covidence and the like. It's an *evaluation* tool.
- No fine-tuning, no hosted service, no UI beyond the generated report.
- It never makes final decisions on live research data.

## 5. Workflow

```
1. prepare   researcher supplies items.csv (id, text, label[, label_rater2])
             + criteria.md (their inclusion criteria / codebook, in their words)
2. check     preflight: schema, label balance, token count → cost estimate (PII scan planned)
             → explicit "this will cost ~$X, proceed?" confirmation
3. split     stratified dev / test split (default 30/70); prompts tuned on dev only
4. run       Claude labels every item via Message Batches (50% cost), k repeats
             on a subset for stability; structured output per item
5. analyse   metrics + CIs, human-vs-human baseline, threshold sweep,
             disagreement clustering into a failure taxonomy
6. report    single self-contained HTML file + verdict card + raw CSV of predictions
```

## 6. Design decisions

### 6.1 Output per item (structured outputs, `output_config.format`)
```json
{ "decision": "include" | "exclude" | "unsure",
  "confidence": 1-5,
  "criteria_failed": ["population", "study_design", ...],
  "rationale": "≤2 sentences quoting the abstract" }
```
- The three-way decision with `unsure` is deliberate: in real use, `unsure` routes to a human. The report shows results both with and without that human routing.
- `criteria_failed` lets errors be traced back to specific criteria ("Claude misreads your *study design* criterion").

### 6.2 Models compared by default
Claude Haiku 5.5, Sonnet 5.5, Opus 5.5, so a partner sees the cost/quality trade-off for their budget. Effort is set explicitly per run (Opus 5.5 and Haiku 5.5 default to `medium`) and recorded in the report.

### 6.3 Cost controls
- Criteria and instructions go in a stable, cached system prefix (prompt caching); only the item varies.
- Message Batches for every full run.
- `count_tokens` dry run gives the estimate before anything is billed.
- Measured at medium effort, batched, on the five test splits (3,673 abstracts per model): **Haiku 5.5 $0.10, Sonnet 5.5 $1.47 and Opus 5.5 $3.25 per 1,000 abstracts.** M3's nine Haiku runs cost $0.42; M4's Sonnet and Opus test runs and all stability reruns cost $20.89.
- Output tokens per abstract, thinking included: Haiku 187–284 (mean per review), Sonnet 128–174, Opus 154–222. Sonnet and Opus wrote *less* than Haiku at medium effort. The preflight's old guess of 700 made the first M4 estimate $46. It now uses these measurements, rounded up to the next 50 above the highest review mean (300, 200, 250; `MEASURED_OUTPUT_TOKENS` in `config.py`), and says when it is only guessing. The worst case is unchanged: every answer at `max_tokens` with no cache hits. It is a bound, not a forecast; the longest answer seen was 938 tokens.

### 6.4 Non-determinism
Sampling parameters are no longer settable on current models, so stability is *measured*, not assumed. `fieldcheck run --stability` re-scores a fixed 10% of the split, stratified by label. The subset depends only on the split seed and item ids, so every model gets the same records. Two such reruns plus the main run give k=3 answers per record.

A record "flips" when its answers differ; a change of confidence alone doesn't count. The comparison page reports three things:
- any change of answer
- a change in whether the record stays in play, which is what changes a screening result
- whether flips cluster on unsure or less-than-certain first answers

Stability runs are kept apart from the headline results. A different model scoring the same frozen test split with the same prompt is a planned comparison, so it isn't flagged as a re-score. The same model again, or a changed prompt, is.

### 6.5 Data handling (a first-class feature, not a footnote)
- Local-first: data stays on the researcher's machine except for API calls.
- The report includes a "what left your machine" section: endpoint, model, item count, and a pointer to the org's data retention terms.
- (planned) PII preflight (regex plus optional Claude pass on a sample) warns before sending.
- Config flag for `inference_geo` where the partner needs data to stay in a particular region. Today Anthropic's API offers `global` or `us` only, and stores data at rest in the US.
- Message Batches (the default) are kept by Anthropic for up to 29 days and aren't covered by zero data retention; `mode: sync` is, at twice the price.
- [`docs/GOVERNANCE.md`](GOVERNANCE.md): a template the researcher can hand to their ethics, IT or privacy office or procurement team, with the cross-border rules for Australia, New Zealand, Singapore and other Asia-Pacific countries, each linked to its official source and dated. Built in M6.
- `fieldcheck governance RUN_FOLDER` (`governance.py`, pure and offline) prints a run's facts for section 7 of the template: model, endpoint, region, records and fields sent, with the commands to delete its batches. Given a `config.yaml` instead, it describes the planned run before anything is sent.
- `fieldcheck run --dry-run` is fully offline: it guesses token counts from text length (2.7 characters per token, measured at 2.8-3.3 on the case-study runs, so it errs high) and sends nothing. A real run still counts tokens exactly, after asking.

## 7. Metrics

| Metric | Why it matters | Notes |
|---|---|---|
| **Recall / sensitivity** | Missing a relevant study is the costly error in screening | Headline number, Wilson 95% CI |
| Specificity, precision | Workload and noise | Wilson CI |
| **WSS@95%** (work saved over sampling) | "How much reading does this save at 95% recall?" | Standard systematic-review metric |
| Cohen's κ (Claude vs human) | Agreement corrected for chance | Bootstrap CI |
| **κ human vs human** | The honest baseline: experts disagree too | Needs dual labels on a subset |
| Threshold sweep | Pick the operating point that meets the researcher's recall target | Uses `confidence` |
| Stability flip rate | Can they rely on reruns? | §6.4 |
| Cost per 1,000 items, wall time | Budget reality for lean teams | From `usage` |

Small-sample rule: `validate` reports the best recall the test split could show. If the scored split has fewer than ~30 positive items, the report says so in red and widens nothing silently. It also says how many includes it would take to show the recall target at all: with none missed, the Wilson low end is n / (n + 1.96²), so 95% needs at least 73. (Built in M3.)

## 8. Failure analysis

Built in M4. The full definitions are in `docs/TAXONOMY.md`.

1. Collect every **missed include** on the test split: a record the team included and a model excluded. These are the costly errors.
2. Code each with one **failure type** and one **criterion**. The four types are tried in order, and the first that fits is used: possible label error, information missing from the abstract, criterion misapplied, and stricter reading than the team. The criterion is population, intervention or topic, outcome, design, or other.
   - The types were fixed before coding, from the M3 dev-run misses and the brief, not discovered from the test misses.
   - "Population or design mismatch" is the criterion axis, not a type.
3. Codes live in a reviewable CSV (`cases/systematic-review/failure_codes.csv`), one row per miss per model.
   - **Claude proposes the codes.** In the case study that was Claude Opus 5.5, reading the record, the criteria and the model's stated reason.
   - **A person checks a random sample, stratified by type.** Each row records who coded it and whether a person agreed or changed it.
   - **A blind second pass** (another Claude session that never saw the codes) codes the same sample. `--second-pass FILE` reports the agreement. It measures how consistently the definitions apply, not whether the codes are right, so it doesn't replace the person's check. Case study: 11 of 15 failure types agreed (κ 0.60), and the disagreements cluster on the boundary between "possible label error" and "information missing".
4. `fieldcheck compare --codes FILE` checks that every miss is coded, counts types per model, and shows real examples. It also says how many codes a person checked.

Ground-truth errors get their own type. In screening datasets, some "Claude errors" turn out to be human errors, and saying so carefully builds credibility with researchers. "Possible label error" is a judgement about the abstract, not a finding that the team was wrong.

## 9. The report

Single HTML file, readable by a program lead in 3 minutes. Self-contained (no external requests), prints cleanly, light and dark. Built in M3: `fieldcheck report RUN_FOLDER`.

1. **Verdict card:** for example, *"Suitable as a cautious filter: Claude drops only the records it excludes with full confidence, and a person screens the rest. That spares 60% of the reading. Not yet shown as the sole screener: with all its excludes dropped, recall was 93% (89–96%), so the low end misses your 95% target but the high end doesn't."* ("Not suitable" as the sole screener only when even the high end misses.)
   Verdict logic (`verdict.py`, pure and tested) weighs three ways of working, each on recall (the low end of its two-sided 95% Wilson interval, in effect 97.5% one-sided confidence) **and** how many of the team's excludes Claude rules out, and names the most trusting one that clears both bars:
   - sole screener: Claude's decisions stand; a person reads unsure and unanswered records. Bar: the recall target (default 95%; `recall_target` in the config or `--recall-target`).
   - cautious filter: Claude drops only excludes at confidence 5; a person screens the rest. Bar: the recall target. The confidence level is fixed in advance, not tuned on the scored records (though it was chosen after seeing the first dev run).
   - second screener: Claude and one person screen everything; a record goes forward unless both exclude it (so Claude's includes, unsures and unanswered records all go forward). Bar: 87% (`--second-screener-recall`), one human screener's recall in Gartlehner et al. 2020; never above the target. Without second-rater labels this verdict is provisional, because whether Claude misses different studies from a human isn't measured.
   - every way of working must also have Claude rule out at least half of the team's excludes, so "keep nearly everything" (which would flood the full-text stage) never passes.
   - if none clears its bar at the low end of its interval but one could at the high end: "not yet shown", with a sentence on whether more records would most likely settle it. "Not suitable" only when every way misses its bars even at the high end (or rules out too few excludes), so failing needs as much evidence as passing. More than 5% of records or of includes unanswered, or no includes scored: "can't judge".

   Kappa is reported but not used: it weighs a missed study and an extra read equally, and it falls with prevalence, so it can't be compared across reviews. The verdict is marked provisional on a dev (or mixed) split and below 30 includes. The card shows a one-sentence version for the program lead, recall intervals against each bar, and a table of each way of working with its reading load, recall and result. Results are also shown with `unsure` (and unanswered records) sent to a person and with Claude alone. When `label_rater2` exists, the report also measures "second rater OR Claude" recall directly, which is what a second screener gives.
2. Headline metrics with CIs, compared to the human-human baseline (or a plain statement that there isn't one). Also unanswered outcomes (refused, truncated, invalid, errored), fallback-model answers, and cost per 1,000 items.
3. Model comparison (quality × cost). Built in M4 as a separate page, `fieldcheck compare`, because one run's report covers one model. It shows, per review and pooled, each model's recall with and without unsure checked, the cautious filter, excludes ruled out, WSS@95, cost per 1,000 and verdict. It adds paired McNemar tests on the team's includes (under the sole screener's rule and the cautious filter's, with the paired difference for pooled results), a cost-against-recall chart, prompt-rule compliance and which model served each answer.
4. Failure taxonomy with examples (§8). Built in M4, on the comparison page. Each run's own report still lists its disagreements with real examples, missed includes first.
5. Limitations, always present: dev versus test, contamination risk, sample size, dataset shift, label quality, what wasn't tested.
6. What left your machine.
7. Appendix: prompt used, config, versions, reproducibility hash.

## 10. Flagship case study: systematic review screening

- **Data:** SYNERGY+ (ASReview team; CC0): 114 systematic reviews, ~169k records. We grade against `label_abstract_included` (the human title/abstract decision), not the full-text label. Five reviews were chosen to cover five fields: health and work, education, economic mobility, disability and inclusion, and life sciences. Each has abstract-stage labels and an open-access paper, so its criteria can be checked against the source:

  | Review | Area | Items | Abstract includes | What it tests |
  |---|---|---|---|---|
  | Butink_2023 | Health and work | 3,090 | 65 (2.1%) | Rare positives; PICO criteria; mostly single-rater labels |
  | Filges_2018 | Education | 925 | 54 (5.8%) | Published Yes/No/Uncertain screening form, which maps onto include/exclude/unsure |
  | Mejean_2024 | Economic mobility | 486 | 96 (19.8%) | Informal, prose criteria |
  | Sanchez-Gomez_2024 | Disability / inclusion | 385 | 157 (40.8%) | Staged filters: will Claude apply stage-1 criteria, not the review topic? |
  | van_der_Valk_2021 | Life sciences | 362 | 160 (44.2%) | Deliberately broad abstract stage |

  Counts are after SYNERGY+'s open-access/abstract filter: 5,248 items and 532 abstract-stage includes in total.

  Rejected, and why:
  - Appenzeller-Herzog_2019, Kapuka_2021: no reachable full text to check the criteria against.
  - Hanlon_2022, Ward_2020: only 19 and 12 includes left after the open-access filter, too few for usable recall CIs. fieldcheck's own validator flagged this.
  - Oliveira_2021, Filges_2022, van_Hoorn_2020: no usable records after filtering.

  **Power:** with a 30/70 split, only Sanchez-Gomez_2024 and van_der_Valk_2021 have test splits big enough to show 95% recall (110 and 112 includes); `fieldcheck validate` reports this for any file. Held-out results (prompt v2 frozen, all five test splits, Haiku, Sonnet and Opus 5.5 at medium effort): against the 87% bar, Sonnet alone is a provisional second screener on Sanchez-Gomez_2024, and every other result but one is not yet shown (Opus on Mejean_2024 is not suitable). Dropping records unread passed once, at the edge, so it isn't yet shown: Sonnet as a cautious filter on van_der_Valk_2021 (111 of 112 kept, low end 95.1%). Pooled, Haiku and Sonnet show no clear difference in includes kept with unsure records checked (329 and 335 of 372; McNemar p = 0.31; Sonnet +1.6 points, 95% CI −1.0 to +4.2), but under the cautious filter Sonnet kept 9 that Haiku dropped against 1 (p = 0.02). Opus keeps fewer (317; p < 0.001 against Sonnet). See `examples/README.md` and `docs/compare.html`.

  **Gap:** none of the five is a global-health review, so the post-cutoff fresh set (below) should be one.
- **Contamination check:** SYNERGY and the underlying reviews are public, so the model may have seen them. Mitigation: build a small fresh set from a review published after the model's training cutoff, and report the gap between old and fresh results. This is probably the most interesting finding to write up either way.
- **Dual-label baseline:** SYNERGY has single final labels. Recruit 2 volunteer screeners to dual-label ~200 items from one review to get a real human-human κ.
- **Questions the write-up answers:**
  1. Which operating mode is defensible: sole screener, second screener, or prioritiser?
  2. Does the cheapest model suffice for a lean team? (M4: worth trying first, not shown equal. With unsure records checked, Haiku and Sonnet show no clear difference, at a fifteenth of the cost; Sonnet makes fewer fully confident misses, which matters for the cautious filter, and gives steadier answers.)
  3. Where does it fail, and are those failures predictable from the criteria wording?
  4. How much does criteria wording change recall? (dev-split ablation)

## 11. Architecture

- Python ≥3.12, packaged with **uv** and a committed `uv.lock`; official `anthropic` SDK.
- Modules: `items` (load and validate), `splits`, `config`, `pricing`, `screening` (prompt and answer format), `runner` (preflight, batches, caching, retries, refusal handling), `metrics` (pure functions, fully unit-tested), `assess` (the report's statistics, pure), `verdict` (operating-mode logic, pure), `report` (Jinja → single HTML), `compare` (paired McNemar tests, flip rates and which model suffices, pure), `taxonomy` (failure codes: load, validate, check coverage, pure), `governance` (a run's data-handling facts for the governance template, pure) and `comparison` (`fieldcheck compare`: the cross-model page, rebuilt offline from run folders).
- (planned) Task types as plugins (`ScreeningTask`, later `CodingTask`, `ExtractionTask`) sharing the runner and report. Today the screening task is built in.
- Entry points: `fieldcheck validate`, `fieldcheck run config.yaml`, `fieldcheck report RUN_FOLDER`, `fieldcheck governance RUN_FOLDER|config.yaml`; a worked example notebook later.
- Tests: metrics checked against hand-computed fixtures; runner tested with a recorded or fake client, so CI makes no live calls.
- Every run writes `runs/<timestamp>/` with config, raw responses, predictions.csv and report.html, so it can be reproduced and audited.

## 12. Reusable assets

- `templates/screening/`, `templates/qual-coding/`: config, criteria skeleton and governance template that another partner can copy.
- **Workshop pack** (built in M6, [`workshop/`](../workshop/)): "Measure first: testing AI on your own work", 90 minutes. A timed outline, facilitator notes with answers, three exercises on the committed example runs (read a verdict, find a failure pattern, judge a cost) that need no API key, a handout and a pre-workshop checklist. It replaces the planned 60-minute session; it uses the real case-study runs instead of a toy dataset, and has no slides.
- **Decision guide** (built in M6, [`docs/DECIDING.md`](DECIDING.md)): one page from the verdict to a decision, for a lean team.
- **Partner one-pager:** what fieldcheck is, what it costs, what data leaves the machine. [`docs/GOVERNANCE.md`](GOVERNANCE.md) section 1 covers the data part.

## 13. Milestones

| # | Deliverable | Done when |
|---|---|---|
| M1 | Repo skeleton, data loader, SYNERGY subset, metrics with tests | Metrics match hand-computed fixtures |
| M2 | Runner: batches, caching, structured output, cost preflight | One review screened end-to-end on Haiku |
| M3 | HTML report v1 + verdict logic | A non-technical reader can state the verdict |
| M4 | Model comparison + failure taxonomy + stability | All three models on 4–5 reviews |
| M5 | Contamination fresh set + dual-label baseline | Gap reported with CIs |
| M6 | Write-up (blog post), demo video, workshop pack | Published; one real researcher has run it on their own data |

The last line of M6 matters most: one real researcher using it on real data and saying whether it helped.

## 14. Risks

| Risk | Mitigation |
|---|---|
| Contamination inflates results | Fresh post-cutoff set; reported openly |
| Too few positives give wide CIs | Choose reviews with enough includes; warn in the report |
| Overfitting the prompt to the test data | Strict dev/test split; prompt frozen before test |
| Overclaiming | Verdict logic is conservative and limitations are always rendered |
| API spend | Haiku for development, batches, preflight confirmation |

## 15. Decisions (2026-11-30)

1. **Name:** fieldcheck.
2. **Reviews:** the five in §10.
3. **People:** recruit 2 dual screeners (M5) and 1 real researcher (M6). Replies take weeks, so this starts early; see `docs/OUTREACH.md`.
4. **Visibility:** private until M3 (report v1 works end to end), then public. The commit history stays, so the build process is visible.
5. **Second-screener bar (2026-12-01):** 87%, the single-reviewer sensitivity in Gartlehner et al. 2020 (J Clin Epidemiol 121, pages 20 to 28), replacing the 80% placeholder. Waffenschmidt et al. 2019 (BMC Med Res Methodol 19:132) found a median of 95%, so 87% is the lenient end. Set after the M4 results were in; it made passing harder. The dual-label baseline (M5) measures "human OR Claude" recall directly, and could replace the bar.
6. **"Not suitable" (2026-12-01):** only when every way of working misses its bars even at the high end of its interval, or rules out too few excludes. Before, a headline below every bar was enough, which let a small, unlucky sample fail as easily as a lucky one could pass.

## 16. Open questions

- Which post-cutoff global-health review becomes the fresh set? It needs public title/abstract decisions, for example from a review that publishes its screening data on OSF.
- Should the dual screeners be people who know systematic reviews (realistic baseline) or not (shows the spread)? Recommendation: people who do.
