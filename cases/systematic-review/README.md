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
- **Open-access filter:** SYNERGY+ keeps only open-access records with usable abstracts, so the counts are smaller than the reviews' own PRISMA numbers.
- **One label per record:** SYNERGY+ gives one final title/abstract decision per record. How it was reached differs by review (each `criteria.md` says where the paper tells): mostly a single screener in Butink_2023, and "kept if either of two screeners included it" in Filges_2018. There is no human-vs-human baseline until M5 adds dual screening.
