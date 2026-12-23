"""A blind sheet for a person to re-judge the records whose labels look wrong.

    uv run python experiments/dspy_gepa/blind_sheet.py make
    uv run python experiments/dspy_gepa/blind_sheet.py score ANSWERS.csv

``make`` writes runs/blind_label_sheet.html (git-ignored: it quotes publishers' abstracts).
The page holds only numbered records and the criteria: no ids, labels, model answers or
groups. ``score`` rebuilds the numbering and prints the result. Neither sends anything.
See README.md beside this file for what is on the sheet and how it is read.
"""

from __future__ import annotations

import argparse
import csv
import html
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import optimize as ex

from fieldcheck.metrics import NEGATIVE, POSITIVE, UNSURE
from fieldcheck.screening import parse_criteria

OUT = ex.ROOT / "runs" / "blind_label_sheet.html"
TEMPLATE = Path(__file__).with_name("blind_sheet.html")

# Drawn at random from the search records where the team's label and both Opus models agreed.
AGREED = {
    "W2114045178": POSITIVE,
    "W3006389426": NEGATIVE,
    "W3018057074": NEGATIVE,
    "W3121377324": POSITIVE,
    "W1587759655": POSITIVE,
    "W3124642736": POSITIVE,
    "W2123263006": NEGATIVE,
    "W2113485139": NEGATIVE,
    "W4389504937": POSITIVE,
    "W3096271335": POSITIVE,
    "W3170885322": NEGATIVE,
    "W2903802142": NEGATIVE,
}
MIN_AGREED = 10  # of 12: below this the reader and the criteria don't line up well enough to use


def sheet_records(data: ex.Data) -> list[ex.Record]:
    """The records in sheet order: grouped by review, in a fixed random order within each."""
    ids = ex.SUSPECT_LABELS | ex.ARGUABLE | set(AGREED)
    found = [r for r in data.train + data.val if r.item_id in ids]
    if len(found) != len(ids):
        raise SystemExit(f"found {len(found)} of the {len(ids)} records: has the dataset changed?")
    return [r for rv in ex.SEARCH_REVIEWS for r in ex._ranked((x for x in found if x.review == rv), "blind")]


def _criteria_html(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(text), flags=re.S)


def _record_html(n: int, text: str) -> str:
    title, _, abstract = text.partition("\n")
    title = title.removeprefix("Title:").strip()
    abstract = abstract.strip().removeprefix("Abstract:").strip() or "(no abstract)"
    choices = "".join(
        f'<label><input type="radio" name="d{n}" value="{v}"> {name}</label>'
        for v, name in ((POSITIVE, "Include"), (NEGATIVE, "Exclude"), (UNSURE, "Unsure"))
    )
    return (
        f'<article class="record" data-n="{n}"><h3><span>{n}</span> {html.escape(title)}</h3>'
        f"<p>{html.escape(abstract)}</p>"
        f'<fieldset><legend>Your decision on record {n}</legend><div class="choices">{choices}</div>'
        f'<label class="why">Why? If you exclude it, name the criterion it fails.'
        f'<textarea name="w{n}" rows="2"></textarea></label></fieldset></article>'
    )


def build(data: ex.Data) -> str:
    records, sections, n = sheet_records(data), [], 0
    for part, review in enumerate(ex.SEARCH_REVIEWS, 1):
        topic, criteria = parse_criteria(data.criteria[review])
        cards = []
        for r in (x for x in records if x.review == review):
            n += 1
            cards.append(_record_html(n, r.text))
        sections.append(
            f'<section><h2>Part {part}: {html.escape(topic)}</h2><div class="part">'
            f'<aside><h3>Criteria</h3><div class="criteria">{_criteria_html(criteria)}</div></aside>'
            f"<div>{''.join(cards)}</div></div></section>"
        )
    page = TEMPLATE.read_text(encoding="utf-8")
    return page.replace("@@TOTAL@@", str(n)).replace("@@SECTIONS@@", "\n".join(sections))


def score(data: ex.Data, answers: Path) -> str:
    with open(answers, newline="", encoding="utf-8-sig") as fh:
        rows = {int(row["record"]): row for row in csv.DictReader(fh)}
    records = dict(enumerate(sheet_records(data), 1))
    missing = [n for n in records if (rows.get(n) or {}).get("decision") not in (POSITIVE, NEGATIVE, UNSURE)]
    if missing:
        raise SystemExit(f"no decision for record {', '.join(map(str, missing))}: finish the sheet first")

    def group(ids) -> list[tuple[int, ex.Record, str]]:
        return [(n, r, rows[n]["decision"]) for n, r in records.items() if r.item_id in ids]

    agreed = sum(d == AGREED[r.item_id] for _, r, d in group(AGREED))
    usable = agreed >= MIN_AGREED
    lines = [
        f"Comparison records judged as the team did: {agreed}/{len(AGREED)} (needs {MIN_AGREED})",
        "Usable." if usable else "NOT USABLE: the reader and the team disagree even on the easy records.",
    ]
    for name, ids in (("Suspect labels", ex.SUSPECT_LABELS), ("Arguable misses", ex.ARGUABLE)):
        rs = group(ids)
        out = sum(d == NEGATIVE for _, _, d in rs)
        lines += ["", f"{name}: the reader excluded {out}/{len(rs)}"]
        lines += [f"  {n:>2}  {r.key:<32} {d:<8} {rows[n].get('reason') or ''}".rstrip() for n, r, d in rs]
    return "\n".join(lines)


def main(argv: list[str] | None = None, out: Path = OUT) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("make")
    sub.add_parser("score").add_argument("answers", type=Path)
    args = p.parse_args(argv)
    data = ex.load_data()
    if args.command == "make":
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(build(data), encoding="utf-8")
        print(f"Wrote {out}")
    else:
        print(score(data, args.answers))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
