"""Comparing models on the same records, and measuring how stable answers are.

Pure functions over predictions, like ``assess``: nothing here reads files or writes HTML.

- **Paired comparison.** Two models scored the same test records, so each of the
  team's includes is kept by both, by one, or by neither. Only the records where they
  differ say anything about which is better; McNemar's exact test asks whether that
  split is lopsided enough not to be chance.
- **Stability.** The same records scored several times by one model. A record "flips"
  when its answers differ. Flips are grouped by the first run's answer, to see whether
  they cluster on unsure or low-confidence answers.

"Kept" means kept in play under the sole-screener and second-screener rules: anything
Claude didn't exclude (include, unsure, or no answer, which a person then reads).
"Kept by the cautious filter" also keeps excludes below full confidence.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from fieldcheck.assess import CAUTIOUS_CONFIDENCE, Prediction
from fieldcheck.metrics import NEGATIVE, POSITIVE, UNSURE, Z_95, Estimate, proportion
from fieldcheck.verdict import CANNOT_JUDGE, CAUTIOUS, NOT_SUITABLE, NOT_YET, SECOND, SOLE

NO_ANSWER = "no answer"


def kept(p: Prediction) -> bool:
    """Kept in play: Claude didn't exclude it (an unsure or unanswered record goes to a person)."""
    return p.decision != NEGATIVE


def kept_cautious(p: Prediction, confidence: int = CAUTIOUS_CONFIDENCE) -> bool:
    """Kept by the cautious filter: anything but an exclude at full confidence."""
    return not (p.decision == NEGATIVE and (p.confidence or 0) >= confidence)


# ---------------------------------------------------------------- paired comparison


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the two discordant counts.

    Under "no difference", each discordant pair is a fair coin, so the smaller count
    is Binomial(b + c, 1/2). The p-value doubles the tail and is capped at 1.
    """
    if b < 0 or c < 0:
        raise ValueError("counts must be non-negative")
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


@dataclass(frozen=True)
class Paired:
    """Two models on the same records. ``only_a``: records model A kept and B did not."""

    model_a: str
    model_b: str
    records: int
    both: int
    only_a: int
    only_b: int
    neither: int

    @property
    def p_value(self) -> float:
        return mcnemar_exact(self.only_a, self.only_b)

    @property
    def discordant(self) -> int:
        return self.only_a + self.only_b

    def difference(self) -> tuple[float, float, float]:
        """Model B's recall minus model A's on these records, with a 95% Wald interval for
        paired proportions: ``(only_b - only_a) / n ± 1.96 · √(b + c − (b − c)² / n) / n``.
        Rough with few discordant records, so the page shows it only for pooled results."""
        n = self.records
        if n == 0:
            return math.nan, math.nan, math.nan
        b, c = self.only_a, self.only_b
        d = (c - b) / n
        half = Z_95 * math.sqrt(max(b + c - (b - c) ** 2 / n, 0.0)) / n
        return d, d - half, d + half


def paired(
    a: Sequence[Prediction],
    b: Sequence[Prediction],
    model_a: str,
    model_b: str,
    label: str = POSITIVE,
    keep: Callable[[Prediction], bool] = kept,
) -> Paired:
    """Compare which of the team's ``label`` records each model kept, on the records both scored.
    ``keep`` is the rule for "kept": the sole screener's by default, or ``kept_cautious``."""
    by_id = {p.id: p for p in b}
    pairs = [(p, by_id[p.id]) for p in a if p.label == label and p.id in by_id]
    if any(p.label != q.label for p, q in pairs):
        raise ValueError("the two runs give different human labels for the same record")
    counts = Counter((keep(p), keep(q)) for p, q in pairs)
    return Paired(
        model_a,
        model_b,
        records=len(pairs),
        both=counts[(True, True)],
        only_a=counts[(True, False)],
        only_b=counts[(False, True)],
        neither=counts[(False, False)],
    )


def pool(results: Sequence[Paired]) -> Paired:
    """Add up paired results for one pair of models across reviews (every record is its own pair)."""
    if not results:
        raise ValueError("nothing to pool")
    if len({(r.model_a, r.model_b) for r in results}) != 1:
        raise ValueError("can only pool results for the same two models")
    return Paired(
        results[0].model_a,
        results[0].model_b,
        records=sum(r.records for r in results),
        both=sum(r.both for r in results),
        only_a=sum(r.only_a for r in results),
        only_b=sum(r.only_b for r in results),
        neither=sum(r.neither for r in results),
    )


def pooled_recall(preds_by_review: Mapping[str, Sequence[Prediction]]) -> Estimate:
    """The team's includes kept, added up over reviews. Large reviews weigh more."""
    positives = [p for preds in preds_by_review.values() for p in preds if p.label == POSITIVE]
    return proportion(sum(kept(p) for p in positives), len(positives))


# ---------------------------------------------------------------- which model suffices

VERDICT_ORDER = (SOLE, CAUTIOUS, SECOND, NOT_YET, NOT_SUITABLE, CANNOT_JUDGE)  # most trust first


def best_verdict(verdicts: Mapping[str, str], cheapest_first: Sequence[str]) -> tuple[str, list[str]]:
    """The most trusting verdict any model reached on one review, and the models that reached
    it, cheapest first. ``verdicts`` maps model to verdict mode."""
    if not verdicts:
        raise ValueError("no verdicts")
    best = min(verdicts.values(), key=VERDICT_ORDER.index)
    return best, [m for m in cheapest_first if verdicts.get(m) == best]


# ---------------------------------------------------------------- stability

BANDS = (
    "include, confidence 5",
    "include, confidence 4 or less",
    "unsure",
    "exclude, confidence 4 or less",
    "exclude, confidence 5",
    NO_ANSWER,
)


def band(p: Prediction) -> str:
    """Which group a record's first answer falls in, for seeing where flips cluster."""
    if p.decision is None:
        return NO_ANSWER
    if p.decision == UNSURE:
        return "unsure"
    sure = (p.confidence or 0) >= 5
    if p.decision == POSITIVE:
        return BANDS[0] if sure else BANDS[1]
    return BANDS[4] if sure else BANDS[3]


def _outcome(p: Prediction) -> str:
    return p.decision or NO_ANSWER


@dataclass(frozen=True)
class BandRow:
    band: str
    records: int
    flipped: int

    @property
    def rate(self) -> float:
        return self.flipped / self.records if self.records else math.nan


@dataclass(frozen=True)
class Stability:
    """How often one model's answers changed across ``runs`` scorings of the same records.

    ``decision``: any change among include / exclude / unsure / no answer.
    ``kept``: a change in whether the record stays in play, which is what changes a
    screening result. ``includes_kept``: the same, among the team's includes only.
    ``cautious`` and ``includes_cautious``: a change in whether the cautious filter drops
    the record, which also moves when only the confidence changes (5 against 4).
    """

    runs: int
    decision: Estimate
    kept: Estimate
    includes_kept: Estimate
    cautious: Estimate
    includes_cautious: Estimate
    by_band: tuple[BandRow, ...]
    examples: tuple[tuple[Prediction, ...], ...]  # every scoring of each flipped record, first run first


def stability(runs: Sequence[Sequence[Prediction]]) -> Stability:
    """Flip rates over the records every run scored. ``runs[0]`` sets each record's band."""
    if len(runs) < 2:
        raise ValueError("need at least two runs of the same records")
    maps = [{p.id: p for p in run} for run in runs]
    ids = [p.id for p in runs[0] if all(p.id in m for m in maps[1:])]
    if not ids:
        raise ValueError("the runs have no records in common")
    rows = [tuple(m[i] for m in maps) for i in ids]
    for row in rows:
        if len({p.label for p in row}) > 1:
            raise ValueError(f"the runs give different human labels for record {row[0].id}")

    def flips_decision(row) -> bool:
        return len({_outcome(p) for p in row}) > 1

    def flips_kept(row) -> bool:
        return len({kept(p) for p in row}) > 1

    def flips_cautious(row) -> bool:
        return len({kept_cautious(p) for p in row}) > 1

    includes = [row for row in rows if row[0].label == POSITIVE]
    by_band = []
    for name in BANDS:
        group = [row for row in rows if band(row[0]) == name]
        if group:
            by_band.append(BandRow(name, len(group), sum(flips_decision(r) for r in group)))
    flipped = [row for row in rows if flips_decision(row)]
    flipped.sort(key=lambda row: (not flips_kept(row), row[0].label != POSITIVE))
    return Stability(
        runs=len(runs),
        decision=proportion(len(flipped), len(rows)),
        kept=proportion(sum(flips_kept(r) for r in rows), len(rows)),
        includes_kept=proportion(sum(flips_kept(r) for r in includes), len(includes)),
        cautious=proportion(sum(flips_cautious(r) for r in rows), len(rows)),
        includes_cautious=proportion(sum(flips_cautious(r) for r in includes), len(includes)),
        by_band=tuple(by_band),
        examples=tuple(flipped),
    )


def unsure_or_low(row: BandRow) -> bool:
    """The bands that hold unsure answers or answers below full confidence."""
    return row.band not in (BANDS[0], BANDS[4])


def clustering(s: Stability) -> tuple[BandRow, BandRow]:
    """Flips among unsure or less-than-certain first answers, against fully confident ones."""
    low = [r for r in s.by_band if unsure_or_low(r)]
    sure = [r for r in s.by_band if not unsure_or_low(r)]
    return (
        BandRow(
            "unsure, no answer, or confidence 4 or less",
            sum(r.records for r in low),
            sum(r.flipped for r in low),
        ),
        BandRow(
            "include or exclude at confidence 5", sum(r.records for r in sure), sum(r.flipped for r in sure)
        ),
    )


# ---------------------------------------------------------------- cost


def output_tokens_per_item(rows: Sequence[Mapping[str, str]]) -> float:
    """Mean output tokens (thinking included) per answered record, from predictions.csv rows."""
    tokens = [int(r["output_tokens"]) for r in rows if r.get("status") == "ok" and r.get("output_tokens")]
    return sum(tokens) / len(tokens) if tokens else math.nan
