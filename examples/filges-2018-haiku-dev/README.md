# Example run: Filges_2018, dev split, Claude Haiku 5.5

The first real fieldcheck run (2026-11-30): 277 title/abstract records from the dev split of the Filges_2018 review on class size, screened by Claude Haiku 5.5 at medium effort through Message Batches. It cost $0.02.

Rebuild its report without an API key:

```sh
uv run fieldcheck report examples/filges-2018-haiku-dev --out report.html
```

For titles in the disagreement examples, download the public records first (no key needed): `uv sync --group data && uv run fieldcheck data synergy Filges_2018`.

What this copy keeps and leaves out:

- **Kept:** the run's settings, versions and hashes (`config.json`), the exact prompt (`prompt.txt`), which records were sent (`plan.json`), every decision, confidence score and named failed criterion (`predictions.csv`), and the token counts and cost (`summary.json`).
- **Left out:** the raw API responses, the example request and Claude's written reasons, because they quote the publishers' abstracts. The item and criteria paths are relative to this folder.

This is a dev-split run, used for tuning: it is not a final score. See the report's limitations.
