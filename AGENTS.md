# fieldcheck

Checks whether Claude is good enough for a research task, on records a team has already judged by hand. It is an evaluation tool, not a screening product. Today it does one task: include or exclude on titles and abstracts. `README.md` is the user guide and `docs/SPEC.md` the design.

## Commands

```sh
uv sync                                                # once; add --group data for the case-study downloads
uv run pytest                                          # never calls the API
uv run ruff check . && uv run ruff format --check .
uv run fieldcheck --help
```

GitHub Actions runs the same checks on every push.

## Rules

- **This repository is public, and `docs/` is a live website** (GitHub Pages serves it from `main`). Push nothing there that isn't ready to be read.
- **Never commit record text.** `data/` and `runs/` are git-ignored. Titles and abstracts belong to their publishers and researchers' data is private. Share a run with `fieldcheck export`, and a report with `--redact`.
- **Real runs cost money and send records to Anthropic.** Start with `fieldcheck run CONFIG --dry-run`, and ask before the real one.
- **Score a test split once.** Tune criteria and prompts on dev only. The published test splits have been scored and studied, so they can't settle a new claim.
- **Prompts are versioned.** Add a new version in `src/fieldcheck/screening.py`. Never edit one that has been run: old runs must stay reproducible.
- **Don't edit results by hand.** `tests/test_examples.py` rebuilds the published tables and verdicts from the runs in `examples/`. If a number changes on purpose, update the test, `examples/README.md`, the README's results and the pages in `docs/` together.
- **Claim no more than the evidence shows.** Give intervals. "Not yet shown" is not "not suitable", and no clear difference is not equality. A verdict names a way of working only when the low end of the interval clears its bar.
- Metrics, statistics and verdict logic (`metrics.py`, `assess.py`, `verdict.py`) stay pure functions, apart from the HTML.
- A report is one file with no external requests.

## Where to look

| Task | Read |
|---|---|
| Design decisions, milestones, open questions | `docs/SPEC.md` |
| What is sent, kept and allowed where | `docs/GOVERNANCE.md` |
| Failure codes for missed includes | `docs/TAXONOMY.md` |
| Case-study data and criteria | `cases/systematic-review/README.md` |
| Committed runs and how to rebuild their reports | `examples/README.md` |
| The workshop | `workshop/README.md` |
