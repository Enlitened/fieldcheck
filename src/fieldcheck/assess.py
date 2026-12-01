"""The statistics behind the report, as pure functions over a run's predictions.

The report shows every result two ways:

- **unsure sent to a person** (``route_to_human=True``): records Claude marks
  ``unsure``, and any it didn't answer, go to a person, who keeps them in play. This
  is how fieldcheck expects Claude to be used.
- **Claude alone** (``route_to_human=False``): nobody looks at those records, so they
  count as excludes.

Rendering lives in ``report``; nothing here touches files or HTML.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from fieldcheck.metrics import (
    NEGATIVE,
    POSITIVE,
    UNSURE,
    Confusion,
    Estimate,
    bootstrap_interval,
    cohen_kappa,
    confusion,
    precision,
    proportion,
    recall,
    specificity,
    workload_reduction,
    wss_at_recall,
)
from fieldcheck.verdict import CAUTIOUS, SECOND, SOLE, Baseline, Evidence, Option

CAUTIOUS_CONFIDENCE = 5  # the cautious filter drops only excludes at this confidence or above

BOOTSTRAP_ITERATIONS = 2000


@dataclass(frozen=True)
class Prediction:
    """One row of ``predictions.csv``. ``decision`` is ``None`` when Claude gave no answer."""

    id: str
    split: str
    label: str
    status: str
    decision: str | None = None
    confidence: int | None = None
    score: float | None = None
    criteria_failed: tuple[str, ...] = ()
    rationale: str = ""
    detail: str = ""
    served_by: str = ""

    @property
    def answered(self) -> bool:
        return self.decision is not None

    @classmethod
    def from_row(cls, row: Mapping[str, str]) -> Prediction:
        decision = row.get("decision") or None
        failed = tuple(c.strip() for c in (row.get("criteria_failed") or "").split(";") if c.strip())
        return cls(
            id=row["id"],
            split=row.get("split", ""),
            label=row["label"],
            status=row.get("status", "ok" if decision else "missing"),
            decision=decision,
            confidence=int(row["confidence"]) if row.get("confidence") else None,
            score=float(row["inclusion_score"]) if row.get("inclusion_score") else None,
            criteria_failed=failed,
            rationale=row.get("rationale", ""),
            detail=row.get("detail", ""),
            served_by=row.get("served_by", ""),
        )


def to_binary(p: Prediction, route_to_human: bool) -> str:
    """Claude's decision as include/exclude under one way of working."""
    if p.decision in (POSITIVE, NEGATIVE):
        return p.decision
    if p.decision not in (None, UNSURE):
        raise ValueError(f"unknown decision {p.decision!r} for {p.id}")
    return POSITIVE if route_to_human else NEGATIVE


# ---------------------------------------------------------------- headline metrics


@dataclass(frozen=True)
class Scenario:
    route_to_human: bool
    confusion: Confusion
    recall: Estimate
    specificity: Estimate
    precision: Estimate
    workload_reduction: Estimate
    kappa: float
    kappa_ci: tuple[float, float]
    to_person: int  # records sent to a person because Claude was unsure or gave no answer

    @property
    def positives(self) -> int:
        return self.confusion.tp + self.confusion.fn


def score_scenario(
    preds: Sequence[Prediction],
    route_to_human: bool,
    iterations: int = BOOTSTRAP_ITERATIONS,
    seed: int = 0,
) -> Scenario:
    truth = [p.label for p in preds]
    pred = [to_binary(p, route_to_human) for p in preds]
    c = confusion(truth, pred)
    return Scenario(
        route_to_human=route_to_human,
        confusion=c,
        recall=recall(c),
        specificity=specificity(c),
        precision=precision(c),
        workload_reduction=workload_reduction(c),
        kappa=cohen_kappa(truth, pred),
        kappa_ci=bootstrap_interval(cohen_kappa, truth, pred, iterations=iterations, seed=seed),
        to_person=sum(1 for p in preds if p.decision in (None, UNSURE)) if route_to_human else 0,
    )


def options(
    preds: Sequence[Prediction], cautious_confidence: int = CAUTIOUS_CONFIDENCE
) -> tuple[Option, ...]:
    """The three ways of working the verdict weighs, measured on these predictions."""
    n = len(preds)
    positives = [p for p in preds if p.label == POSITIVE]
    negatives = [p for p in preds if p.label != POSITIVE]

    def dropped_all(p: Prediction) -> bool:  # sole and second screener: every exclude is ruled out
        return p.decision == NEGATIVE

    def dropped_confident(p: Prediction) -> bool:  # cautious filter
        return p.decision == NEGATIVE and (p.confidence or 0) >= cautious_confidence

    def measure(way: str, dropped) -> Option:
        return Option(
            way,
            recall=proportion(sum(1 for p in positives if not dropped(p)), len(positives)),
            ruled_out=sum(1 for p in preds if dropped(p)),
            total=n,
            negatives_ruled_out=sum(1 for p in negatives if dropped(p)),
            negatives=len(negatives),
            to_person=sum(1 for p in preds if p.decision in (None, UNSURE)) if way == SOLE else 0,
        )

    return (measure(SOLE, dropped_all), measure(CAUTIOUS, dropped_confident), measure(SECOND, dropped_all))


def evidence(
    preds: Sequence[Prediction],
    split: str,
    test_positives: int | None = None,
    limited: bool = False,
    dev_overlap: int = 0,
    baseline: Baseline | None = None,
    test_reused: int = 0,
) -> Evidence:
    truth = [p.label for p in preds]
    alone = confusion(truth, [to_binary(p, route_to_human=False) for p in preds])
    return Evidence(
        options=options(preds),
        recall_alone=recall(alone),
        unanswered=sum(1 for p in preds if not p.answered),
        unanswered_positives=sum(1 for p in preds if not p.answered and p.label == POSITIVE),
        total=len(preds),
        split=split,
        test_positives=test_positives,
        limited=limited,
        dev_overlap=dev_overlap,
        baseline=baseline,
        test_reused=test_reused,
    )


def _reading_score(p: Prediction) -> float:
    """Claude's inclusion score; a record it didn't answer is always read, so it ranks first."""
    return math.inf if p.score is None else p.score


def wss95(preds: Sequence[Prediction], ties: str = "random") -> float:
    """Work saved over sampling at 95% recall, reading records in Claude's order.

    Records Claude didn't answer rank first: a person has to read them anyway. Claude's
    scores have few levels, so ``ties`` matters: "random" gives the expected value,
    "worst" reads every irrelevant record in a tied group first.
    """
    labels, scores = [p.label for p in preds], [_reading_score(p) for p in preds]
    return wss_at_recall(labels, scores, target=0.95, ties=ties)


def best_wss95(preds: Sequence[Prediction]) -> float:
    """The highest WSS@95 any ordering could reach on these records: every include read first.

    Roughly 0.95 × (1 − inclusion rate), so it is far below 95% when includes are common.
    """
    labels = [p.label for p in preds]
    return wss_at_recall(labels, [1.0 if t == POSITIVE else 0.0 for t in labels], target=0.95)


# ---------------------------------------------------------------- how much a person reads

# Fixed cut points on the inclusion score: keep everything scoring at least this.
# 0.5 keeps includes and unsures (the sole screener); 0.1 also keeps excludes at
# confidence 4 or less (the cautious filter); 0.0 keeps everything.
CUTPOINTS = (0.5, 0.4, 0.3, 0.2, 0.1, 0.0)
SOLE_CUT = 0.5
CAUTIOUS_CUT = round(0.5 - (CAUTIOUS_CONFIDENCE - 1) / 10, 1)


@dataclass(frozen=True)
class ThresholdRow:
    threshold: float
    description: str
    recall: Estimate
    specificity: Estimate
    kept: int
    kept_fraction: float
    marks: str = ""  # "sole screener" / "cautious filter" when the row is that way of working


def describe_threshold(t: float) -> str:
    """Which records are kept at a cut point, in Claude's own terms."""
    steps = round((0.5 - t) * 10)
    if steps <= 0:
        return "Claude's includes and unsures"
    if steps >= 5:
        return "Every record"
    return f"Includes and unsures, plus excludes at confidence {steps} or less"


def threshold_rows(preds: Sequence[Prediction]) -> list[ThresholdRow]:
    """Recall and the number of records kept in play at each fixed cut point.

    "Kept" means not ruled out: read by a person or sent on to full text. Records
    Claude didn't answer are kept in every row.
    """
    if not preds:
        return []
    truth = [p.label for p in preds]
    rows = []
    for t in CUTPOINTS:
        kept = [POSITIVE if _reading_score(p) >= t - 1e-9 else NEGATIVE for p in preds]
        c = confusion(truth, kept)
        n_kept = kept.count(POSITIVE)
        marks = {SOLE_CUT: "sole screener", CAUTIOUS_CUT: "cautious filter"}.get(t, "")
        rows.append(
            ThresholdRow(
                t, describe_threshold(t), recall(c), specificity(c), n_kept, n_kept / len(preds), marks
            )
        )
    return rows


@dataclass(frozen=True)
class ConfidenceRow:
    confidence: int
    excludes: int
    missed: int  # of those excludes, how many your team included
    miss_rate: Estimate


def exclude_calibration(preds: Sequence[Prediction]) -> list[ConfidenceRow]:
    """For Claude's excludes at each confidence level, how often your team had included the record.

    Shows whether Claude's confidence means anything on this data, which the cautious
    filter relies on.
    """
    rows = []
    for level in (5, 4, 3, 2, 1):
        group = [p for p in preds if p.decision == NEGATIVE and p.confidence == level]
        missed = sum(1 for p in group if p.label == POSITIVE)
        rows.append(ConfidenceRow(level, len(group), missed, proportion(missed, len(group))))
    return rows


@dataclass(frozen=True)
class FinalIncludes:
    total: int
    sole: Estimate  # kept with unsure records checked by a person
    cautious: Estimate
    alone: Estimate  # Claude's own includes


def final_includes(preds: Sequence[Prediction], final: Mapping[str, str | None]) -> FinalIncludes | None:
    """How many of the records that made it into the final review (after full-text
    screening) Claude kept. ``final`` maps item id to its full-text label. ``None``
    when no scored record has one."""
    finals = [p for p in preds if final.get(p.id) == POSITIVE]
    if not finals:
        return None
    n = len(finals)
    # counted directly over the final includes, whatever their abstract-stage label
    return FinalIncludes(
        total=n,
        sole=proportion(sum(1 for p in finals if p.decision != NEGATIVE), n),
        cautious=proportion(
            sum(
                1
                for p in finals
                if not (p.decision == NEGATIVE and (p.confidence or 0) >= CAUTIOUS_CONFIDENCE)
            ),
            n,
        ),
        alone=proportion(sum(1 for p in finals if p.decision == POSITIVE), n),
    )


# ---------------------------------------------------------------- human baseline


@dataclass(frozen=True)
class HumanBaseline:
    n: int
    kappa: float
    kappa_ci: tuple[float, float]
    rater2_recall: Estimate
    rater2_specificity: Estimate
    claude_kappa: float  # Claude (unsure sent to a person) vs the main label, on the same items
    claude_kappa_ci: tuple[float, float]
    union_recall: Estimate  # main-label includes kept by the second rater OR Claude: a second screener


def human_baseline(
    preds: Sequence[Prediction],
    rater2: Mapping[str, str | None],
    iterations: int = BOOTSTRAP_ITERATIONS,
    seed: int = 0,
) -> HumanBaseline | None:
    """How a second person's labels compare with the main labels, on the scored items that
    have both. ``None`` when no scored item has a second rater."""
    both = [p for p in preds if rater2.get(p.id)]
    if not both:
        return None
    truth = [p.label for p in both]
    second = [rater2[p.id] for p in both]
    claude = [to_binary(p, route_to_human=True) for p in both]
    c = confusion(truth, second)
    either = [POSITIVE if POSITIVE in (h, m) else NEGATIVE for h, m in zip(second, claude, strict=True)]
    return HumanBaseline(
        n=len(both),
        kappa=cohen_kappa(truth, second),
        kappa_ci=bootstrap_interval(cohen_kappa, truth, second, iterations=iterations, seed=seed),
        rater2_recall=recall(c),
        rater2_specificity=specificity(c),
        claude_kappa=cohen_kappa(truth, claude),
        claude_kappa_ci=bootstrap_interval(cohen_kappa, truth, claude, iterations=iterations, seed=seed),
        union_recall=recall(confusion(truth, either)),
    )


# ---------------------------------------------------------------- disagreements and outcomes


@dataclass(frozen=True)
class DisagreementGroup:
    key: str
    title: str
    blurb: str
    items: tuple[Prediction, ...]


_GROUPS = (
    (
        "missed",
        POSITIVE,
        NEGATIVE,
        "Missed includes",
        "Your team kept these for full-text reading. Claude excluded them. This is the costly error.",
    ),
    (
        "unsure_include",
        POSITIVE,
        UNSURE,
        "Includes Claude was unsure about",
        "Your team kept these. Claude marked them unsure, so a person would see them.",
    ),
    (
        "extra",
        NEGATIVE,
        POSITIVE,
        "Extra includes",
        "Your team excluded these. Claude kept them, which costs extra reading but loses nothing.",
    ),
    (
        "unsure_exclude",
        NEGATIVE,
        UNSURE,
        "Excludes Claude was unsure about",
        "Your team excluded these. Claude marked them unsure, so a person would read them.",
    ),
)


def disagreements(preds: Iterable[Prediction]) -> list[DisagreementGroup]:
    """Every answered record where Claude and the label differ, missed includes first.

    Within a group, the records Claude was most confident about come first: a confident
    miss is the most worrying kind.
    """
    preds = [p for p in preds if p.answered]
    out = []
    for key, label, decision, title, blurb in _GROUPS:
        items = [p for p in preds if p.label == label and p.decision == decision]
        items.sort(key=lambda p: -(p.confidence or 0))
        out.append(DisagreementGroup(key, title, blurb, tuple(items)))
    return out


def unanswered(preds: Iterable[Prediction]) -> Counter:
    """How many records ended without an answer, by outcome (refused, truncated, ...)."""
    return Counter(p.status for p in preds if not p.answered)


def is_fallback(served_by: str, model: str) -> bool:
    """True when a different model answered (a server-side refusal fallback).

    A dated snapshot of the requested model (``claude-haiku-5-5-20261001``) is not a fallback.
    """
    return bool(served_by) and served_by != model and not served_by.startswith(f"{model}-")


def fallback_answers(preds: Iterable[Prediction], model: str) -> list[Prediction]:
    return [p for p in preds if p.answered and is_fallback(p.served_by, model)]


# ---------------------------------------------------------------- record text


def split_title(text: str) -> tuple[str, str]:
    """``("title", "abstract")`` from a record's text.

    Case-study records look like ``Title: ...\\n\\nAbstract: ...``. Anything else is
    shown with its first line as the title.
    """
    text = text.strip()
    first, _, rest = text.partition("\n")
    if first.lower().startswith("title:"):
        title = first[len("title:") :].strip()
        rest = rest.strip()
        if rest.lower().startswith("abstract:"):
            rest = rest[len("abstract:") :].strip()
        return title, rest
    if len(first) > 200:
        return first[:200].rsplit(" ", 1)[0] + "…", text
    return first, rest.strip()
