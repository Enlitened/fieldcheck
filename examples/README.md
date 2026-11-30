# Example runs

Every real fieldcheck run so far, exported with `fieldcheck export` so anyone can rebuild the reports without an API key:

```sh
uv run fieldcheck report examples/van-der-valk-2021-test-v2 --out report.html
uv run fieldcheck table examples/*-test-v2        # the headline results as a table
```

Each folder keeps the run's settings, versions and hashes, the exact prompt, which records were sent, every decision with its confidence and named failed criteria, and the token counts and cost. It leaves out the raw API responses and Claude's written reasons, because they quote the publishers' abstracts. For titles in the reports, download the public records first (no key needed): `uv sync --group data && uv run fieldcheck data synergy`.

## How these runs were made

All use Claude Haiku 5.5 at medium effort through Message Batches. The protocol:

1. **Dev, prompt v1:** the first Filges_2018 run. Two of its four misses were excludes Claude rated only 3 of 5 for confidence while calling the criterion "clearly not met".
2. **Dev, prompt v2:** a revised prompt (exclude only when the failure is plain from the text; a low-confidence exclude becomes unsure), run on the dev splits of three reviews.
3. **Prompt frozen, test splits scored once:** Sanchez-Gomez_2024 and van_der_Valk_2021, the two reviews whose test splits have enough includes to show 95% recall, and Filges_2018 for comparison.

## Results

| Review | Split | Model | Prompt | Records | Includes | Sole screener kept | Cautious filter kept | Cautious filter rules out | Verdict | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| Filges_2018 | test | Claude Haiku 5.5 | screening-v2 | 648 | 38 | 32/38 (84%; low end 70%) | 36/38 (95%; low end 83%) | 83% of records | Not yet shown | $0.05 |
| Sanchez-Gomez_2024 | test | Claude Haiku 5.5 | screening-v2 | 270 | 110 | 101/110 (92%; low end 85%) | 107/110 (97%; low end 92%) | 22% of records | Second screener | $0.02 |
| van_der_Valk_2021 | test | Claude Haiku 5.5 | screening-v2 | 253 | 112 | 103/112 (92%; low end 85%) | 105/112 (94%; low end 88%) | 48% of records | Second screener | $0.02 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v1 | 277 | 16 | 12/16 (75%; low end 51%) | 16/16 (100%; low end 81%) | 86% of records | Not yet shown (provisional) | $0.02 |
| Filges_2018 | dev | Claude Haiku 5.5 | screening-v2 | 277 | 16 | 14/16 (88%; low end 64%) | 15/16 (94%; low end 72%) | 86% of records | Not yet shown (provisional) | $0.02 |
| Sanchez-Gomez_2024 | dev | Claude Haiku 5.5 | screening-v2 | 115 | 47 | 43/47 (91%; low end 80%) | 47/47 (100%; low end 92%) | 24% of records | Second screener (provisional) | $0.0098 |
| van_der_Valk_2021 | dev | Claude Haiku 5.5 | screening-v2 | 109 | 48 | 45/48 (94%; low end 83%) | 45/48 (94%; low end 83%) | 45% of records | Second screener (provisional) | $0.0099 |

## What the test runs show

- **Second screener, on held-out data.** On the two reviews big enough to tell, Claude Haiku 5.5 kept 92% of the includes on its own (101 of 110 and 103 of 112). The low end, 85%, clears the 80% second-screener bar. Neither run supports dropping records unread: no way of working showed 95%.
- **It kept the studies that mattered most.** With unsure records checked by a person, it kept every record that made it into the final review in Sanchez-Gomez_2024 (7 of 7) and van_der_Valk_2021 (31 of 31), and 14 of 15 in Filges_2018.
- **Its confidence doesn't carry over between reviews.** The cautious filter drops only the excludes Claude rated 5 of 5. That rule came from the first Filges_2018 dev run, where no confident exclude was a miss. On the test splits, 7 of van_der_Valk_2021's 122 confident excludes, 3 of Sanchez-Gomez_2024's 59 and 2 of Filges_2018's 537 were records the team had included. Some of these may be label questions (several van_der_Valk_2021 misses are about serum or salivary cortisol, not hair), which the M4 failure analysis will look at.
- **The prompt change helped where it was aimed.** On the Filges_2018 dev split, prompt v2 kept 14 of 16 includes against v1's 12, with the same specificity.
- **Cost:** all seven runs together came to $0.16.

What these runs don't tell you: how other models do, how stable the answers are across reruns, whether the reviews were in Claude's training data, and how Claude compares with a second human on the same records. Those are M4 and M5.
