# Example runs

Every real fieldcheck run so far, exported with `fieldcheck export` so anyone can rebuild the reports without an API key:

```sh
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out report.html
uv run fieldcheck table examples/*-test-v2*       # the headline results as a table
uv run fieldcheck compare examples/*-test-v2* examples/stability/* \
    --codes cases/systematic-review/failure_codes.csv \
    --second-pass cases/systematic-review/failure_codes_second_pass.csv --out compare.html   # the model comparison
```

Each folder keeps the run's settings, versions and hashes, the exact prompt, which records were sent, every decision with its confidence and the short notes naming the criteria Claude said each record fails, and the token counts and cost. It leaves out the raw API responses, error details and Claude's written reasons, because they quote the publishers' abstracts. (The criteria notes are kept; they can paraphrase a record.) Reports rebuilt from an exported folder are redacted by default. For titles in the reports, download the public records first (no key needed): `uv sync --group data && uv run fieldcheck data synergy`.

## How these runs were made

All runs use medium effort through Message Batches, on 30/70 dev/test splits.

1. **Dev, prompt v1:** the first Filges_2018 run, with Claude Haiku 5.5. Two of its four misses were excludes Claude rated only 3 of 5 for confidence while calling the criterion "clearly not met".
2. **Dev, prompt v2:** a revised prompt (exclude only when the failure is plain from the text; a low-confidence exclude becomes unsure), run with Haiku on the dev splits of Filges_2018, Sanchez-Gomez_2024 and van_der_Valk_2021.
3. **Prompt frozen, then every test split scored once with Haiku (M3):** all five reviews. Mejean_2024 and Butink_2023 had no dev runs, so nothing was tuned on them at all.
4. **The same frozen prompt and test splits, scored once each by Claude Sonnet 5.5 and Claude Opus 5.5 (M4).** Nothing was changed for them: the prompt was tuned with Haiku, so if anything it suits Haiku best.
5. **Stability reruns (M4):** a fixed 10% of each test split, chosen by label, scored twice more by each model (`examples/stability/`). With the main run, that is three answers per record.

## Results

| Review | Split | Model | Prompt | Records | Includes | Kept: includes + unsures | Kept: includes only | Excludes ruled out | Cautious filter kept | Verdict | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Butink_2023 | test | Claude Haiku 5.5 | screening-v2 | 2,162 | 45 | 39/45 (87%; low end 74%) | 24/45 (53%; low end 39%) | 93% | 43/45 (95.6%; low end 85.2%) | Not yet shown | $0.23 |
| Butink_2023 | test | Claude Opus 5.5 | screening-v2 | 2,162 | 45 | 32/45 (71%; low end 57%) | 9/45 (20%; low end 11%) | 95% | 41/45 (91%; low end 79%) | Not yet shown | $7.45 |
| Butink_2023 | test | Claude Sonnet 5.5 | screening-v2 | 2,162 | 45 | 36/45 (80%; low end 66%) | 26/45 (58%; low end 43%) | 94% | 42/45 (93%; low end 82%) | Not yet shown | $3.49 |
| Filges_2018 | test | Claude Haiku 5.5 | screening-v2 | 648 | 38 | 32/38 (84%; low end 70%) | 20/38 (53%; low end 37%) | 98% | 36/38 (94.7%; low end 82.7%) | Not yet shown | $0.05 |
| Filges_2018 | test | Claude Opus 5.5 | screening-v2 | 648 | 38 | 32/38 (84%; low end 70%) | 18/38 (47%; low end 32%) | 98% | 36/38 (94.7%; low end 82.7%) | Not yet shown | $1.71 |
| Filges_2018 | test | Claude Sonnet 5.5 | screening-v2 | 648 | 38 | 33/38 (87%; low end 73%) | 25/38 (66%; low end 50%) | 98% | 36/38 (94.7%; low end 82.7%) | Not yet shown | $0.80 |
| Mejean_2024 | test | Claude Haiku 5.5 | screening-v2 | 340 | 67 | 54/67 (81%; low end 70%) | 40/67 (60%; low end 48%) | 80% | 66/67 (99%; low end 92%) | Not yet shown | $0.04 |
| Mejean_2024 | test | Claude Opus 5.5 | screening-v2 | 340 | 67 | 51/67 (76%; low end 65%) | 35/67 (52%; low end 40%) | 92% | 67/67 (100.0%; low end 94.6%) | Not suitable | $1.17 |
| Mejean_2024 | test | Claude Sonnet 5.5 | screening-v2 | 340 | 67 | 59/67 (88%; low end 78%) | 45/67 (67%; low end 55%) | 82% | 67/67 (100.0%; low end 94.6%) | Not yet shown | $0.45 |
| Sanchez-Gomez_2024 | test | Claude Haiku 5.5 | screening-v2 | 270 | 110 | 101/110 (92%; low end 85%) | 84/110 (76%; low end 68%) | 68% | 107/110 (97%; low end 92%) | Not yet shown | $0.02 |
| Sanchez-Gomez_2024 | test | Claude Opus 5.5 | screening-v2 | 270 | 110 | 99/110 (90%; low end 83%) | 79/110 (72%; low end 63%) | 79% | 109/110 (99.1%; low end 95.0%) | Not yet shown | $0.84 |
| Sanchez-Gomez_2024 | test | Claude Sonnet 5.5 | screening-v2 | 270 | 110 | 104/110 (94.5%; low end 88.6%) | 88/110 (80%; low end 72%) | 72% | 109/110 (99.1%; low end 95.0%) | Second screener (provisional) | $0.33 |
| van_der_Valk_2021 | test | Claude Haiku 5.5 | screening-v2 | 253 | 112 | 103/112 (92%; low end 85%) | 102/112 (91%; low end 84%) | 92% | 105/112 (94%; low end 88%) | Not yet shown | $0.02 |
| van_der_Valk_2021 | test | Claude Opus 5.5 | screening-v2 | 253 | 112 | 103/112 (92%; low end 85%) | 99/112 (88%; low end 81%) | 94% | 109/112 (97%; low end 92%) | Not yet shown | $0.77 |
| van_der_Valk_2021 | test | Claude Sonnet 5.5 | screening-v2 | 253 | 112 | 103/112 (92%; low end 85%) | 100/112 (89%; low end 82%) | 89% | 111/112 (99.1%; low end 95.1%) | Cautious filter | $0.35 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v1 | 277 | 16 | 12/16 (75%; low end 51%) | 10/16 (62%; low end 39%) | 98% | 16/16 (100%; low end 81%) | Not yet shown (provisional) | $0.02 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v2 | 277 | 16 | 14/16 (88%; low end 64%) | 8/16 (50%; low end 28%) | 98% | 15/16 (94%; low end 72%) | Not yet shown (provisional) | $0.02 |
| Sanchez-Gomez_2024 | dev | Claude Haiku 5.5 | screening-v2 | 115 | 47 | 43/47 (91%; low end 80%) | 36/47 (77%; low end 63%) | 81% | 47/47 (100%; low end 92%) | Not yet shown (provisional) | $0.01 |
| van_der_Valk_2021 | dev | Claude Haiku 5.5 | screening-v2 | 109 | 48 | 45/48 (94%; low end 83%) | 42/48 (88%; low end 75%) | 82% | 45/48 (94%; low end 83%) | Not yet shown (provisional) | $0.01 |

"Kept: includes + unsures" is the share of the team's includes Claude kept in play with the records it marked unsure checked by a person (the sole screener). "Kept: includes only" counts Claude's own includes. "Excludes ruled out" is the share of the team's excludes Claude excluded. Low ends within a point of 95% are shown to one decimal place, so a rounded "95%" never sits beside a verdict that missed 95%.

## Which model? (M4)

The whole comparison, with the paired tests, the failure taxonomy and the stability reruns, is in [the comparison page](https://enlitened.github.io/fieldcheck/compare.html) (a copy is in `docs/compare.html`). Pooled over the five test splits (3,673 records, 372 team includes):

| Model | Kept: includes + unsures | Kept: includes only | Excludes ruled out | Cost | Per 1,000 records | Answers changed on rerun |
|---|---|---|---|---|---|---|
| Claude Haiku 5.5 | 329/372 (88%; 95% CI 85–91%) | 73% | 91% | $0.36 | $0.10 | 6.5% |
| Claude Sonnet 5.5 | 335/372 (90%; 87–93%) | 76% | 93% | $5.42 | $1.47 | 3.0% |
| Claude Opus 5.5 | 317/372 (85%; 81–88%) | 65% | 95% | $11.93 | $3.25 | 1.1% |

- **No clear difference between Haiku and Sonnet with unsure records checked.** On the same records, 15 includes were kept only by Sonnet and 9 only by Haiku (McNemar p = 0.31; Sonnet ahead by 1.6 points, 95% CI −1.0 to +4.2). That doesn't show they are equal. Under the cautious filter's rule, Sonnet kept 9 includes that Haiku dropped and Haiku kept 1 (p = 0.02): Haiku is more often fully confident in a wrong exclude than Sonnet. Sonnet costs about 15 times as much per record.
- **Opus keeps fewer.** Sonnet kept 21 includes that Opus dropped, and Opus kept 3 that Sonnet dropped (p < 0.001). Against Haiku it was 23 to 11 (p = 0.06). Opus rules out the most excludes, but at medium effort and with this prompt it reads the criteria most strictly. Prompt v2 turns a low-confidence exclude into "unsure"; Opus never gave one, so that rule never helped it. On Mejean_2024 it is the only result that is "not suitable": even the high end of its interval misses every bar.
- **Few verdicts, and only for Sonnet.** Against the 87% second-screener bar, Sonnet is a provisional second screener on Sanchez-Gomez_2024 (104 of 110, low end 88.6%). Every other result is "not yet shown" except Opus on Mejean_2024. On the two high-prevalence reviews every model kept 90 to 95% of includes, but about 110 includes are too few to show 87% at the low end. No model showed it could drop records unread, with one fragile exception.
- **The one exception is fragile.** Sonnet's cautious filter on van_der_Valk_2021 kept 111 of 112 includes; the low end, 95.1%, just clears 95%. One more miss and it wouldn't. Two more cautious filters cleared the recall bar by less (Sonnet and Opus on Sanchez-Gomez_2024, low end 95.03%) and failed only the 50% screen-out rule. With 15 model-and-review results, each checked against bars, one landing just over a bar is weak evidence, so read it as "worth testing on more records".
- **What the dearer models buy is steadier answers.** On rerun, Haiku changed its answer on 6.5% of records, Sonnet on 3.0% and Opus on 1.1%. For all three, flips were almost all on answers that were unsure or below full confidence (Haiku 23 of 24 flips, Sonnet all 11, Opus all 4). Only one confident answer in 758 changed its decision. Confidence changed more often: whether the cautious filter dropped a record changed on 46 of 367 rerun records for Haiku, 28 for Sonnet and 21 for Opus.
- **Prompt rule-following differs.** Prompt v2 says an exclude Claude would rate 3 of 5 or lower should be "unsure" instead. Sonnet broke that rule on 81 of its 3,097 excludes, Haiku on 17 of 3,063, Opus on none.
- **Every answer came from the model asked for.** Batches have no server-side fallbacks; the `served_by` field of every answer names the requested model. One Haiku answer on Mejean_2024 was a refusal.

**For a lean team: Haiku is worth trying first,** on the evidence here. With unsure records checked it kept about as many includes as Sonnet (no clear difference), at a fifteenth of the cost: $0.36 against $5.42 for these 3,673 records. Sonnet buys steadier answers, fewer confident misses and slightly fewer records to read, and on van_der_Valk_2021 a borderline cautious-filter pass that Haiku didn't get. If you plan to use the cautious filter, test Sonnet too. Opus, at medium effort and with a prompt tuned on Haiku, bought nothing for screening here.

## Why Claude missed includes (M4)

All 135 missed includes (a team include a model excluded: 43 for Haiku, 37 for Sonnet, 55 for Opus) are coded in [`cases/systematic-review/failure_codes.csv`](../cases/systematic-review/failure_codes.csv), using the types in [`docs/TAXONOMY.md`](../docs/TAXONOMY.md). **Claude Opus 5.5 proposed every code**, reading each record, the criteria and the screening model's reason, including for the 55 misses Opus made itself. A person has not yet checked a sample; until then, treat the codes as a first pass, and as Claude's view of Claude's misses. Only misses were coded: records Claude kept that the team excluded weren't checked for label errors, so this can't show whether label errors run mostly one way. A blind second Claude pass on a random 15 agreed on the failure type for 11 (κ 0.60). The disagreements were mostly about whether an abstract that never mentions the deciding fact "fails" the criterion or just "doesn't show" it ([details](../docs/TAXONOMY.md#how-the-case-study-was-coded)).

| Failure type | Haiku | Sonnet | Opus |
|---|---|---|---|
| Possible label error | 22 | 26 | 27 |
| Information missing from the abstract | 8 | 3 | 5 |
| Criterion misapplied | 0 | 0 | 0 |
| Stricter reading than the team | 13 | 8 | 23 |

- **The coder judged about half the misses to be records that, by the abstract, fail the criteria as written.** On van_der_Valk_2021, all three models missed the same 9 records. None mentions hair cortisol in its abstract, which the criteria require; they measure cortisol in saliva, urine or blood, or not at all. The team seems to have kept cortisol-and-weight studies whatever the sample. So either some labels are wrong, or the team worked to a broader rule than the paper's wording, which the criteria file follows. Either way, these misses say more about the criteria than about Claude's reading.
- **No miss was coded as a misread.** By the coder's reading, the models described the records accurately and disagreed with the team about how far to stretch a criterion.
- **Opus's extra misses are strict readings.** On Mejean_2024 it would not count poverty, heat exposure or regional damage as "economic inequality"; on Butink_2023 it would not count workers with musculoskeletal symptoms as having a musculoskeletal disease. That is the "when in doubt, include" gap from M3, and it is widest for Opus.

## What the Haiku test runs showed (M3)

- **Not yet shown on all five.** On Sanchez-Gomez_2024 and van_der_Valk_2021, forwarding every record Claude didn't exclude kept 92% of the includes (101 of 110 and 103 of 112; low end 85%). That clears the 87% second-screener bar on the headline figure, but not at the low end. (Against the 80% placeholder used until 1 December 2026, both were provisional second-screener verdicts.) Whether Claude misses *different* studies from a human screener wasn't measured: these datasets have no second human's labels.
- **Too few includes to tell on the other three.** On Filges_2018 (6% includes), Mejean_2024 (20%) and Butink_2023 (2%), the intervals are too wide to tell whether Claude reaches the bars.
- **Claude's unsure records do much of the work.** Claude's own includes caught 53% of the includes on Filges_2018 and Butink_2023, and 60% on Mejean_2024. The rest of what it kept came from records it marked unsure, which a person then has to read.
- **Dropping records unread was not shown anywhere.** The cautious filter (drop only the excludes Claude rated 5 of 5) kept 94–99% of includes on all five test splits, and ruled out 66% and 83% of the records on Butink_2023 and Filges_2018 (22–48% elsewhere), but no low end reached 95%. These test splits could only have shown 95% if Claude missed at most one include, so this is absence of proof, not proof of failure.
- **Confident excludes still hold misses.** Of the records Claude excluded with confidence 5, the team had included 2 of 1,432 on Butink_2023, 2 of 537 on Filges_2018, 1 of 73 on Mejean_2024, 3 of 59 on Sanchez-Gomez_2024 and 7 of 122 on van_der_Valk_2021. The rule came from the first Filges_2018 dev run, where no confident exclude was a miss. Several van_der_Valk_2021 misses are about serum or salivary cortisol, not hair, so some may be label questions; the M4 failure analysis (above) coded all nine of Haiku's misses there as possible label errors.
- **Studies that reached the final reviews.** Of the 117 scored records that made it through full-text screening, the cautious filter kept 116 and the sole screener 111. Per review the numbers are small (7, 15, 21, 31 and 43), so read the intervals in each report.
- **The prompt change helped where it was aimed, with a trade-off.** On the Filges_2018 dev split, v2 kept 14 of 16 includes with unsure checked (v1: 12) at the same specificity, but its own includes alone fell from 10 to 8, it marked more records unsure (9 against 4), and one miss moved from confidence 4 to 5. With 16 includes and no reruns, that is a direction, not a measurement.
- **Cost:** nine runs over 4,451 records came to $0.42.

What these runs don't tell you: whether the reviews were in Claude's training data, and how Claude compares with a second human on the same records. Those are M5. If the reviews were in training data, recall here is too high, most of all on the final includes, which the published papers cite.
