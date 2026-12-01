# Case study: title/abstract screening for systematic reviews

Five reviews from [SYNERGY+](https://github.com/asreview/synergy-dataset) (CC0), each with human title/abstract decisions and an open-access paper we could check the criteria against.

| Review | Area | Items | Abstract includes | Paper licence |
|---|---|---|---|---|
| [Butink_2023](Butink_2023/criteria.md) | Health and work | 3,090 | 65 | CC BY-NC 4.0 |
| [Filges_2018](Filges_2018/criteria.md) | Education | 925 | 54 | CC BY 3.0 |
| [Mejean_2024](Mejean_2024/criteria.md) | Economic mobility | 486 | 96 | CC BY 4.0 |
| [Sanchez-Gomez_2024](Sanchez-Gomez_2024/criteria.md) | Disability / inclusion | 385 | 157 | CC BY |
| [van_der_Valk_2021](van_der_Valk_2021/criteria.md) | Life sciences | 362 | 160 | CC BY 4.0 |

Item counts are after SYNERGY+'s open-access/abstract filter. See `docs/SPEC.md` §10 for the reviews that were considered and rejected.

## Rebuilding the data

```sh
uv sync --group data
uv run fieldcheck data synergy          # writes data/cases/<review>/items.csv
uv run fieldcheck validate data/cases/Filges_2018/items.csv
```

The item files are not committed: they are rebuilt from SYNERGY+ so the records always match their published source.

## How the criteria files were made

Each `criteria.md` gives the criteria **as they applied at the title/abstract stage**, written as instructions to a screener, followed by the paper's own wording for that stage, quoted verbatim with its section. Where a paper used later filters (full text, a third filter), those are listed separately and left out of the screening criteria. Grading an abstract screener against criteria the humans only applied at full text would be unfair to the model.

## Known limitations

- **Contamination:** these reviews and records are public and may be in the model's training data. M5 adds a review published after the model's training cutoff to measure this.
- **Open-access filter:** SYNERGY+ keeps only open-access records with usable abstracts, so the counts are smaller than the reviews' own PRISMA numbers. Records without an abstract are a common cause of misses in real screening, so leaving them out probably flatters recall. It also raises the share of includes: two of the five reviews include over 40% of their records.
- **One label per record:** SYNERGY+ gives one final title/abstract decision per record. How it was reached differs by review (each `criteria.md` says where the paper tells): mostly a single screener in Butink_2023, "kept if either of two screeners included it" in Filges_2018, two reviewers in Mejean_2024, and two physicians with disagreements settled by the senior author in van_der_Valk_2021. So the reference standard isn't the same kind of thing in every review. There is no human-vs-human baseline until M5 adds dual screening.
- **Near-duplicate records:** Filges_2018 has five pairs of records with the same title. Four pairs sit across the dev and test splits, and one of those has conflicting labels (excluded in dev, included in test), so every model's "miss" on the test copy is a label conflict. The splits weren't deduplicated first; the other four reviews have no such pairs.
- **Criteria notes written with the labels in view:** two notes in "Left out of the screener's criteria" were written after looking at the labelled records, test splits included: van_der_Valk_2021's (the reviewers kept a dissertation, so peer review wasn't applied at this stage) and Sanchez-Gomez_2024's (an earlier wording cited includes from before 2010). Both drop a criterion a screener can't apply from a title and abstract. Neither adds wording aimed at particular records, and the text sent to Claude was frozen before any test run.
