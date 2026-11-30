"""The failure taxonomy: why Claude excluded a record the team included.

Each missed include gets one **failure type** (why the miss happened) and one
**criterion** (which part of the criteria it turned on). The types are checked in
the order listed, and the first that fits is used, so every miss gets exactly one.
The definitions are documented in ``docs/TAXONOMY.md``.

Codes live in a CSV file, one row per missed include per model, so they can be
reviewed and corrected like any other data:

    review,item_id,model,failure,criterion,coder,human_check,note

``coder`` says who proposed the code (``claude`` or ``person``). ``human_check`` is
blank until a person has looked: ``agree``, or ``changed`` when they corrected it
(the row then holds their code). ``note`` is a short reason in the coder's own
words; it must not quote the record.
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from fieldcheck.assess import Prediction
from fieldcheck.metrics import NEGATIVE, POSITIVE, cohen_kappa

# In the order they are tried: the first that fits is the code.
FAILURE_TYPES: dict[str, tuple[str, str]] = {
    "label_question": (
        "Possible label error",
        "Read against the criteria as written, the record plainly fails one, and nothing in the title or "
        "abstract suggests why the team kept it. The team may have known more, or made a slip.",
    ),
    "missing_information": (
        "Information missing from the abstract",
        "The deciding fact isn't in the title or abstract (or there is no abstract). Claude excluded on "
        "the absence of evidence; the team kept it to check the full text.",
    ),
    "misread": (
        "Criterion misapplied",
        "Claude got something wrong: it misread the record, applied a rule that isn't in the criteria, or "
        "applied the right rule to the wrong part of the record.",
    ),
    "strict_reading": (
        "Stricter reading than the team",
        "Claude's reading is defensible, but stricter than the team's. The record is near the edge of a "
        "criterion (a related population, an indirect measure, a design at the margin, or the topic as one "
        "factor among several) and the team kept it when in doubt.",
    ),
}

CRITERIA: dict[str, str] = {
    "population": "Population or setting",
    "intervention": "Intervention, exposure or topic",
    "outcome": "Outcome or measure",
    "design": "Study design or publication type",
    "other": "Other or several",
}

CODERS = ("claude", "person")
CHECKS = ("", "agree", "changed")
FIELDS = ("review", "item_id", "model", "failure", "criterion", "coder", "human_check", "note")


@dataclass(frozen=True)
class Code:
    review: str
    item_id: str
    model: str
    failure: str
    criterion: str
    coder: str
    human_check: str = ""
    note: str = ""

    @property
    def key(self) -> tuple[str, str, str]:
        return (self.review, self.model, self.item_id)

    @property
    def checked(self) -> bool:
        return bool(self.human_check)


def validate(rows: Iterable[Mapping[str, str]]) -> tuple[list[Code], list[str]]:
    """Codes from CSV rows, and a list of problems (unknown types, duplicates, missing fields)."""
    codes, problems, seen = [], [], set()
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        missing = [f for f in FIELDS[:6] if not (row.get(f) or "").strip()]
        if missing:
            problems.append(f"row {n}: missing {', '.join(missing)}")
            continue
        code = Code(**{f: (row.get(f) or "").strip() for f in FIELDS})
        if code.failure not in FAILURE_TYPES:
            problems.append(f"row {n}: unknown failure type {code.failure!r}")
        if code.criterion not in CRITERIA:
            problems.append(f"row {n}: unknown criterion {code.criterion!r}")
        if code.coder not in CODERS:
            problems.append(f"row {n}: coder must be {' or '.join(CODERS)}, not {code.coder!r}")
        if code.human_check not in CHECKS:
            problems.append(f"row {n}: human_check must be blank, agree or changed, not {code.human_check!r}")
        if code.key in seen:
            problems.append(f"row {n}: {code.review} {code.model} {code.item_id} is coded twice")
        seen.add(code.key)
        codes.append(code)
    return codes, problems


def load_codes(path: str | Path) -> list[Code]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        absent = [f for f in FIELDS if f not in (reader.fieldnames or ())]
        if absent:
            raise ValueError(f"{path}: missing column(s) {', '.join(absent)}")
        codes, problems = validate(reader)
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return codes


def missed_includes(preds: Iterable[Prediction]) -> list[Prediction]:
    """The team's includes that Claude excluded: what the taxonomy codes."""
    return [p for p in preds if p.label == POSITIVE and p.decision == NEGATIVE]


@dataclass(frozen=True)
class Coverage:
    uncoded: tuple[tuple[str, str, str], ...]  # misses with no code
    stale: tuple[tuple[str, str, str], ...]  # codes for records that aren't misses in these runs

    @property
    def complete(self) -> bool:
        return not self.uncoded and not self.stale


def coverage(codes: Iterable[Code], misses: Mapping[tuple[str, str], Sequence[Prediction]]) -> Coverage:
    """Check every miss is coded, and no code points at a record that isn't a miss.

    ``misses`` maps ``(review, model)`` to that run's missed includes.
    """
    wanted = {(r, m, p.id) for (r, m), preds in misses.items() for p in preds}
    have = {c.key for c in codes if (c.review, c.model) in misses}
    return Coverage(tuple(sorted(wanted - have)), tuple(sorted(have - wanted)))


def tally(codes: Iterable[Code]) -> dict[str, Counter]:
    """Failure-type counts per model."""
    out: dict[str, Counter] = {}
    for c in codes:
        out.setdefault(c.model, Counter())[c.failure] += 1
    return out


def check_summary(codes: Sequence[Code]) -> tuple[int, int, int]:
    """``(checked by a person, of which agreed, total)``."""
    checked = [c for c in codes if c.checked]
    return len(checked), sum(c.human_check == "agree" for c in checked), len(codes)


def write_codes(path: str | Path, codes: Iterable[Code]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for c in sorted(codes, key=lambda c: c.key):
            writer.writerow({f: getattr(c, f) for f in FIELDS})


# ---------------------------------------------------------------- a second coder

SECOND_FIELDS = ("review", "item_id", "failure", "criterion", "confidence", "coder", "note")


@dataclass(frozen=True)
class SecondCode:
    """A second coder's code for one record (not per model), made without seeing the first codes."""

    review: str
    item_id: str
    failure: str
    criterion: str
    confidence: str = ""
    coder: str = ""
    note: str = ""


def load_second_pass(path: str | Path) -> list[SecondCode]:
    with open(path, newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        absent = [f for f in SECOND_FIELDS[:4] if f not in (reader.fieldnames or ())]
        if absent:
            raise ValueError(f"{path}: missing column(s) {', '.join(absent)}")
        rows = [SecondCode(**{f: (r.get(f) or "").strip() for f in SECOND_FIELDS}) for r in reader]
    bad = [r.item_id for r in rows if r.failure not in FAILURE_TYPES or r.criterion not in CRITERIA]
    if bad:
        raise ValueError(f"{path}: unknown failure type or criterion for {', '.join(bad)}")
    return rows


@dataclass(frozen=True)
class Agreement:
    records: int
    failure: int  # records where both coders chose the same failure type
    criterion: int
    both: int
    kappa: float  # Cohen's kappa on failure type
    differ: tuple[tuple[Code, SecondCode], ...]  # first code, second code, where either differs


def agreement(codes: Sequence[Code], second: Sequence[SecondCode]) -> Agreement:
    """How far a second coder agrees with the codes, record by record.

    The codes are per model; a record's first code is the most common one among the models
    that missed it (ties: the cheapest-sorting model name first).
    """
    by_record: dict[tuple[str, str], list[Code]] = {}
    for c in sorted(codes, key=lambda c: c.model):
        by_record.setdefault((c.review, c.item_id), []).append(c)
    pairs = []
    for s in second:
        group = by_record.get((s.review, s.item_id))
        if not group:
            raise ValueError(f"the second pass codes {s.review} {s.item_id}, which has no first code")
        common = Counter((c.failure, c.criterion) for c in group).most_common(1)[0][0]
        first = next(c for c in group if (c.failure, c.criterion) == common)
        pairs.append((first, s))
    same_f = [f.failure == s.failure for f, s in pairs]
    same_c = [f.criterion == s.criterion for f, s in pairs]
    return Agreement(
        records=len(pairs),
        failure=sum(same_f),
        criterion=sum(same_c),
        both=sum(a and b for a, b in zip(same_f, same_c, strict=True)),
        kappa=cohen_kappa([f.failure for f, _ in pairs], [s.failure for _, s in pairs]),
        differ=tuple(p for p, a, b in zip(pairs, same_f, same_c, strict=True) if not (a and b)),
    )
