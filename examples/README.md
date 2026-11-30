# Example runs

Every real fieldcheck run so far, exported with `fieldcheck export` so anyone can rebuild the reports without an API key:

```sh
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out report.html
uv run fieldcheck table examples/*-test-v2        # the headline results as a table
```

Each folder keeps the run's settings, versions and hashes, the exact prompt, which records were sent, every decision with its confidence and the short notes naming the criteria Claude said each record fails, and the token counts and cost. It leaves out the raw API responses, error details and Claude's written reasons, because they quote the publishers' abstracts. (The criteria notes are kept; they can paraphrase a record.) Reports rebuilt from an exported folder are redacted by default. For titles in the reports, download the public records first (no key needed): `uv sync --group data && uv run fieldcheck data synergy`.

## How these runs were made

All use Claude Haiku 5.5 at medium effort through Message Batches, on 30/70 dev/test splits.

1. **Dev, prompt v1:** the first Filges_2018 run. Two of its four misses were excludes Claude rated only 3 of 5 for confidence while calling the criterion "clearly not met".
2. **Dev, prompt v2:** a revised prompt (exclude only when the failure is plain from the text; a low-confidence exclude becomes unsure), run on the dev splits of Filges_2018, Sanchez-Gomez_2024 and van_der_Valk_2021.
3. **Prompt frozen, then every test split scored once:** all five reviews. Mejean_2024 and Butink_2023 had no dev runs, so nothing was tuned on them at all.

## Results

| Review | Split | Model | Prompt | Records | Includes | Kept: includes + unsures | Kept: includes only | Excludes ruled out | Cautious filter kept | Verdict | Cost |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Butink_2023 | test | Claude Haiku 5.5 | screening-v2 | 2,162 | 45 | 39/45 (87%; low end 74%) | 24/45 (53%; low end 39%) | 93% | 43/45 (95.6%; low end 85%) | Not yet shown | $0.23 |
| Filges_2018 | test | Claude Haiku 5.5 | screening-v2 | 648 | 38 | 32/38 (84%; low end 70%) | 20/38 (53%; low end 37%) | 98% | 36/38 (94.7%; low end 83%) | Not yet shown | $0.05 |
| Mejean_2024 | test | Claude Haiku 5.5 | screening-v2 | 340 | 67 | 54/67 (81%; low end 70%) | 40/67 (60%; low end 48%) | 80% | 66/67 (99%; low end 92%) | Not yet shown | $0.04 |
| Sanchez-Gomez_2024 | test | Claude Haiku 5.5 | screening-v2 | 270 | 110 | 101/110 (92%; low end 85%) | 84/110 (76%; low end 68%) | 68% | 107/110 (97%; low end 92%) | Second screener (provisional) | $0.02 |
| van_der_Valk_2021 | test | Claude Haiku 5.5 | screening-v2 | 253 | 112 | 103/112 (92%; low end 85%) | 102/112 (91%; low end 84%) | 92% | 105/112 (94%; low end 88%) | Second screener (provisional) | $0.02 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v1 | 277 | 16 | 12/16 (75%; low end 51%) | 10/16 (62%; low end 39%) | 98% | 16/16 (100%; low end 81%) | Not yet shown (provisional) | $0.02 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v2 | 277 | 16 | 14/16 (88%; low end 64%) | 8/16 (50%; low end 28%) | 98% | 15/16 (94%; low end 72%) | Not yet shown (provisional) | $0.02 |
| Sanchez-Gomez_2024 | dev | Claude Haiku 5.5 | screening-v2 | 115 | 47 | 43/47 (91%; low end 80%) | 36/47 (77%; low end 63%) | 81% | 47/47 (100%; low end 92%) | Second screener (provisional) | $0.01 |
| van_der_Valk_2021 | dev | Claude Haiku 5.5 | screening-v2 | 109 | 48 | 45/48 (94%; low end 83%) | 42/48 (88%; low end 75%) | 82% | 45/48 (94%; low end 83%) | Second screener (provisional) | $0.01 |

"Kept: includes + unsures" is the share of the team's includes Claude kept in play with the records it marked unsure checked by a person (the sole screener). "Kept: includes only" counts Claude's own includes. "Excludes ruled out" is the share of the team's excludes Claude excluded.

## What the test runs show

- **Second screener, on two reviews, provisionally.** On Sanchez-Gomez_2024 and van_der_Valk_2021, forwarding every record Claude didn't exclude kept 92% of the includes (101 of 110 and 103 of 112; low end 85%), which clears the 80% second-screener bar. Both reviews include over 40% of their records. Whether Claude misses *different* studies from a human screener wasn't measured: these datasets have no second human's labels.
- **Not yet shown on the other three.** On Filges_2018 (6% includes), Mejean_2024 (20%) and Butink_2023 (2%), the intervals are too wide or the rates too close to the bars.
- **Claude's unsure records do much of the work.** Claude's own includes caught 53% of the includes on Filges_2018 and Butink_2023, and 60% on Mejean_2024. The rest of what it kept came from records it marked unsure, which a person then has to read.
- **Dropping records unread was not shown anywhere.** The cautious filter (drop only the excludes Claude rated 5 of 5) kept 94–99% of includes on all five test splits, and ruled out 66% and 83% of the records on Butink_2023 and Filges_2018 (22–48% elsewhere), but no low end reached 95%. These test splits could only have shown 95% if Claude missed at most one include, so this is absence of proof, not proof of failure.
- **Confident excludes still hold misses.** Of the records Claude excluded with confidence 5, the team had included 2 of 1,432 on Butink_2023, 2 of 537 on Filges_2018, 1 of 73 on Mejean_2024, 3 of 59 on Sanchez-Gomez_2024 and 7 of 122 on van_der_Valk_2021. The rule came from the first Filges_2018 dev run, where no confident exclude was a miss. Several van_der_Valk_2021 misses are about serum or salivary cortisol, not hair, so some may be label questions; the M4 failure analysis will look.
- **Studies that reached the final reviews.** Of the 117 scored records that made it through full-text screening, the cautious filter kept 116 and the sole screener 111. Per review the numbers are small (7, 15, 21, 31 and 43), so read the intervals in each report.
- **The prompt change helped where it was aimed, with a trade-off.** On the Filges_2018 dev split, v2 kept 14 of 16 includes with unsure checked (v1: 12) at the same specificity, but its own includes alone fell from 10 to 8, it marked more records unsure (9 against 4), and one miss moved from confidence 4 to 5. With 16 includes and no reruns, that is a direction, not a measurement.
- **Cost:** nine runs over 4,451 records came to $0.42.

What these runs don't tell you: how other models do, how stable the answers are across reruns, whether the reviews were in Claude's training data, and how Claude compares with a second human on the same records. Those are M4 and M5.
