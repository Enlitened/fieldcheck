"""Convert SYNERGY+ systematic-review datasets into fieldcheck's items.csv.

SYNERGY+ (ASReview team, CC0) is downloaded and filtered by the official
``synergy-dataset`` package (``uv sync --group data``). Like that package, we
keep only open-access records with a usable abstract.

Label choice matters: we use ``label_abstract_included``, the human decision
at the *title/abstract* stage, because that is the decision Claude is asked to
make from the same information. ``label_included`` (after full-text reading)
is kept as metadata: grading an abstract-only screener against full-text
decisions would penalise it for information it never saw.
"""

from __future__ import annotations

import csv
from pathlib import Path

ITEM_FIELDS = ["id", "text", "label", "label_fulltext", "doi", "publication_year", "language", "type"]
EXTRA_VARS = ["title", "abstract", "publication_year", "language_fasttext", "type"]


def _short_id(openalex_url: str) -> str:
    return openalex_url.rsplit("/", 1)[-1].upper()


def format_text(title: str | None, abstract: str | None) -> str:
    return f"Title: {(title or '').strip()}\n\nAbstract: {(abstract or '').strip()}"


def records_to_rows(records: dict[str, dict]) -> tuple[list[dict], int]:
    """Turn ``Dataset.to_dict()`` output into items.csv rows.

    Returns the rows and how many records were skipped for lacking an
    abstract-stage label.
    """
    rows, skipped = [], 0
    for openalex_id, r in sorted(records.items()):
        abstract_label = r.get("label_abstract_included")
        if abstract_label is None:
            skipped += 1
            continue
        rows.append(
            {
                "id": _short_id(openalex_id),
                "text": format_text(r.get("title"), r.get("abstract")),
                "label": "include" if int(abstract_label) == 1 else "exclude",
                "label_fulltext": "include" if int(r["label_included"]) == 1 else "exclude",
                "doi": r.get("doi") or "",
                "publication_year": r.get("publication_year") or "",
                "language": r.get("language_fasttext") or "",
                "type": r.get("type") or "",
            }
        )
    return rows, skipped


def export_review(name: str, out_dir: str | Path) -> dict:
    """Write ``<out_dir>/<name>/items.csv`` and return summary counts."""
    try:
        from synergy_dataset import Dataset
        from synergy_dataset.base import download_raw_subset
    except ImportError as err:  # pragma: no cover - exercised manually
        raise SystemExit(
            "The SYNERGY exporter needs the optional data dependencies: uv sync --group data"
        ) from err

    dataset = Dataset(name)
    if not Path(dataset._path, "labels.csv").exists():
        # Fetch just this review (a few MB) rather than all of SYNERGY+ (~11 GB).
        download_raw_subset(name)
    records = dataset.to_dict(vars=EXTRA_VARS)
    if not records:
        raise SystemExit(f"{name}: no open-access records with a usable abstract")
    rows, skipped = records_to_rows(records)
    if not rows:
        raise SystemExit(f"{name}: {skipped} records, but none has a title/abstract-stage label")

    target = Path(out_dir, name)
    target.mkdir(parents=True, exist_ok=True)
    with open(target / "items.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=ITEM_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return {
        "review": name,
        "items": len(rows),
        "abstract_includes": sum(r["label"] == "include" for r in rows),
        "fulltext_includes": sum(r["label_fulltext"] == "include" for r in rows),
        "skipped_unlabelled": skipped,
    }
