"""Load and validate a researcher's labelled items.

The input format is deliberately plain: a CSV that anyone can make in Excel.

Required columns: ``id``, ``text``, ``label``.
Optional: ``label_rater2`` (a second human's label, used for the
human-vs-human baseline). Any other columns are kept as metadata.
"""

from __future__ import annotations

import csv
import io
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from fieldcheck.metrics import NEGATIVE, POSITIVE

REQUIRED_COLUMNS = ("id", "text", "label")
RATER2_COLUMN = "label_rater2"

_LABEL_ALIASES = {
    "include": POSITIVE,
    "included": POSITIVE,
    "1": POSITIVE,
    "yes": POSITIVE,
    "y": POSITIVE,
    "true": POSITIVE,
    "exclude": NEGATIVE,
    "excluded": NEGATIVE,
    "0": NEGATIVE,
    "no": NEGATIVE,
    "n": NEGATIVE,
    "false": NEGATIVE,
}


@dataclass(frozen=True)
class Item:
    id: str
    text: str
    label: str
    label_rater2: str | None = None
    meta: dict[str, str] = field(default_factory=dict)


@dataclass
class LoadResult:
    items: list[Item]
    errors: list[str]
    warnings: list[str]

    @property
    def ok(self) -> bool:
        return not self.errors


def normalise_label(raw: str) -> str | None:
    return _LABEL_ALIASES.get(raw.strip().lower())


def load_items(path: str | Path, min_positives: int = 30) -> LoadResult:
    """Read items.csv, collecting every problem rather than stopping at the first.

    Researchers fix their spreadsheet once, not error by error.
    """
    errors: list[str] = []
    warnings: list[str] = []
    items: list[Item] = []

    raw = Path(path).read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # Excel on Windows saves "CSV" in its own encoding unless you pick "CSV UTF-8".
        content = raw.decode("cp1252", errors="replace")
        warnings.append(
            "the file isn't UTF-8, so it was read as Windows text (cp1252). Check accented characters, "
            "or save it from Excel as 'CSV UTF-8'"
        )
    with io.StringIO(content, newline="") as fh:
        reader = csv.DictReader(fh)
        columns = reader.fieldnames or []
        duplicated = sorted(c for c, k in Counter(columns).items() if k > 1)
        if duplicated:
            return LoadResult([], [f"duplicate column(s): {', '.join(duplicated)}"], warnings)
        missing = [c for c in REQUIRED_COLUMNS if c not in columns]
        if missing:
            return LoadResult([], [f"missing required column(s): {', '.join(missing)}"], warnings)
        has_rater2 = RATER2_COLUMN in columns
        extra = [c for c in columns if c not in (*REQUIRED_COLUMNS, RATER2_COLUMN)]

        seen: set[str] = set()
        for line, row in enumerate(reader, start=2):  # header is line 1 (quoted line breaks shift this)
            if None in row:
                errors.append(
                    f"line {line}: more fields than the header has columns (check for a stray comma)"
                )
                continue
            item_id = (row["id"] or "").strip()
            text = (row["text"] or "").strip()
            label = normalise_label(row["label"] or "")
            rater2 = None
            if has_rater2 and (row[RATER2_COLUMN] or "").strip():
                rater2 = normalise_label(row[RATER2_COLUMN])
                if rater2 is None:
                    errors.append(f"line {line}: unrecognised {RATER2_COLUMN} {row[RATER2_COLUMN]!r}")
            if not item_id:
                errors.append(f"line {line}: empty id")
            elif item_id in seen:
                errors.append(f"line {line}: duplicate id {item_id!r}")
            seen.add(item_id)
            if not text:
                errors.append(f"line {line}: empty text for id {item_id!r}")
            if label is None:
                errors.append(f"line {line}: unrecognised label {row['label']!r} (use include/exclude)")
            if item_id and text and label:
                items.append(Item(item_id, text, label, rater2, {c: row[c] or "" for c in extra}))

    counts = Counter(i.label for i in items)
    if not items and not errors:
        errors.append("the file has no items (only a header row)")
    if items and counts[POSITIVE] < min_positives:
        warnings.append(
            f"only {counts[POSITIVE]} 'include' items: recall estimates will have wide "
            f"confidence intervals (aim for at least {min_positives})"
        )
    if items and counts[NEGATIVE] == 0:
        warnings.append("no 'exclude' items: specificity cannot be measured")
    dual = sum(i.label_rater2 is not None for i in items)
    if has_rater2 and 0 < dual < 50:
        warnings.append(f"only {dual} items have a second rater: the human baseline will be imprecise")
    return LoadResult(items, errors, warnings)
