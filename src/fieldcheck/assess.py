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
    threshold_sweep,
    workload_reduction,
    wss_at_recall,
)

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


def wss95(preds: Sequence[Prediction]) -> float:
    """Work saved over sampling at 95% recall, reading answered records in Claude's order."""
    answered = [p for p in preds if p.score is not None]
    return wss_at_recall([p.label for p in answered], [p.score for p in answered], target=0.95)


# ---------------------------------------------------------------- threshold sweep


@dataclass(frozen=True)
class ThresholdRow:
    threshold: float
    description: str
    recall: Estimate
    specificity: float
    read_count: int
    read_fraction: float


def describe_threshold(t: float) -> str:
    """What "a person reads everything scoring at least t" means, in Claude's own terms.

    The score combines decision and confidence (see ``ScreeningAnswer.inclusion_score``):
    includes score above 0.5, unsure exactly 0.5, excludes below.
    """
    steps = round(abs(t - 0.5) * 10)
    if t > 0.5:
        return "Claude's includes" if steps <= 1 else f"Claude's includes at confidence {steps} or more"
    if t == 0.5 or steps == 0:
        return "Claude's includes and unsures"
    if steps >= 5:
        return "Every answered record"
    return f"Includes and unsures, plus excludes at confidence {steps} or less"


def threshold_rows(preds: Sequence[Prediction]) -> list[ThresholdRow]:
    """Recall and reading load if a person reads every record scoring at least each threshold.

    Highest threshold (least reading) first. Unanswered records have no score and are
    left out; in real use a person would read them as well.
    """
    answered = [p for p in preds if p.score is not None]
    if not answered:
        return []
    truth = [p.label for p in answered]
    positives = sum(t == POSITIVE for t in truth)
    rows = []
    for point in threshold_sweep(truth, [p.score for p in answered]):
        found = 0 if math.isnan(point.recall) else round(point.recall * positives)
        read = round(point.screened_fraction * len(answered))
        rows.append(
            ThresholdRow(
                threshold=point.threshold,
                description=describe_threshold(point.threshold),
                recall=proportion(found, positives),
                specificity=point.specificity,
                read_count=read,
                read_fraction=point.screened_fraction,
            )
        )
    return rows


def lightest_threshold(rows: Sequence[ThresholdRow], target: float) -> ThresholdRow | None:
    """The row with the least reading whose observed recall reaches ``target``.

    ``None`` if only reading everything gets there. This is a point estimate chosen on
    the data it is measured on, so it is a suggestion to test, never a verdict.
    """
    for row in rows:  # least reading first
        if row.recall.total and row.recall.value >= target:
            return None if row.read_fraction >= 1 else row
    return None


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
    return HumanBaseline(
        n=len(both),
        kappa=cohen_kappa(truth, second),
        kappa_ci=bootstrap_interval(cohen_kappa, truth, second, iterations=iterations, seed=seed),
        rater2_recall=recall(c),
        rater2_specificity=specificity(c),
        claude_kappa=cohen_kappa(truth, claude),
        claude_kappa_ci=bootstrap_interval(cohen_kappa, truth, claude, iterations=iterations, seed=seed),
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
