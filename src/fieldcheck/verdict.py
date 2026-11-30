"""The verdict: which way of using Claude the evidence supports.

Everything here is a pure function of a few numbers, so the logic can be read and
tested on its own. The rule is deliberately conservative: a way of working is named
only when the *low end* of the recall confidence interval clears its bar, not the
headline figure. Recall is the share of your team's includes that Claude kept; a
missed relevant study is the costly error in screening.

The modes, from most to least trust placed in Claude:

- sole screener: Claude's decisions stand; a person reads only what it marks ``unsure``
- second screener: Claude screens alongside one person; a record goes forward if either
  of them says include
- first-pass filter: Claude sorts the records, and a person still checks every exclude
- not suitable
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fieldcheck.metrics import Estimate, wilson_interval

SOLE = "sole_screener"
SECOND = "second_screener"
FIRST_PASS = "first_pass"
NOT_SUITABLE = "not_suitable"
CANNOT_JUDGE = "cannot_judge"

MODE_LABELS = {
    SOLE: "Sole screener",
    SECOND: "Second screener",
    FIRST_PASS: "First-pass filter",
    NOT_SUITABLE: "Not suitable",
    CANNOT_JUDGE: "Can't judge yet",
}

MODE_DESCRIPTIONS = {
    SOLE: "Claude's decisions stand. A person reads only the records it marks unsure.",
    SECOND: "Claude and one person screen every record. A record goes forward if either says include.",
    FIRST_PASS: "Claude sorts the records. A person still checks every record Claude excludes.",
}

ONE_LINE = {
    SOLE: "Claude can screen records like these on its own, with a person checking the ones it is "
    "unsure about.",
    SECOND: "Claude can stand in for one of two human screeners, as long as a record goes forward "
    "whenever either of them says include.",
    FIRST_PASS: "Claude can sort records like these for us, but a person must still check everything "
    "it rejects.",
    NOT_SUITABLE: "Claude's decisions on these records don't match our experts well enough to use.",
    CANNOT_JUDGE: "There isn't enough labelled data to judge yet.",
}


# ---------------------------------------------------------------- formatting


def pct(x: float, digits: int = 0) -> str:
    """``0.75 -> "75%"``. ``nan`` becomes "n/a"."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{x * 100:.{digits}f}%"


def pct_against(x: float, bar: float) -> tuple[str, str]:
    """Format a value and the bar it is compared with, adding decimals until the two
    look different, so "95% is below your 95% target" can't happen."""
    for digits in (0, 1, 2):
        a, b = pct(x, digits), pct(bar, digits)
        if a != b or x == bar:
            return a, b
    return pct(x, 2), pct(bar, 2)


def estimate_text(e: Estimate, digits: int = 0) -> str:
    """``"75% (95% CI 50–90%)"``."""
    if e.total == 0:
        return "n/a (nothing to measure)"
    low = pct(e.low, digits).removesuffix("%")
    return f"{pct(e.value, digits)} (95% CI {low}–{pct(e.high, digits)})"


def kappa_words(k: float) -> str:
    """The usual plain-language bands for Cohen's kappa (Landis and Koch, 1977)."""
    if k is None or math.isnan(k):
        return "can't be measured"
    if k < 0:
        return "worse than chance"
    for limit, words in ((0.2, "slight"), (0.4, "fair"), (0.6, "moderate"), (0.8, "substantial")):
        if k <= limit:
            return words
    return "almost perfect"


# ---------------------------------------------------------------- sample size


def positives_needed(target: float) -> int:
    """The fewest includes that could show recall of at least ``target`` with 95%
    confidence, which happens only if none of them is missed.

    With every one of n includes found, the low end of the Wilson interval is
    n / (n + 1.96²), so 95% needs n ≥ 73.
    """
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1")
    n = 1
    while wilson_interval(n, n)[0] < target:
        n += 1
    return n


# ---------------------------------------------------------------- the decision


def split_caveat(split: str) -> str:
    """Why a result from this split is not the final score."""
    if split == "all":
        return (
            "This run mixes the dev split, used for tuning the prompt, with the test split, so it is "
            "not a clean test. Run the test split on its own, once, when the prompt is final, for the "
            "result that counts."
        )
    return (
        f"This is the {split} split. It is for tuning the prompt, so it is not the final score. Run "
        "the test split once, when the prompt is final, for the result that counts."
    )


@dataclass(frozen=True)
class Policy:
    """The bars each way of working must clear. Change them to suit your review."""

    recall_target: float = 0.95
    second_screener_recall: float = 0.80
    first_pass_min_kappa: float = 0.20
    min_positives: int = 30

    def __post_init__(self) -> None:
        if not 0 < self.recall_target < 1:
            raise ValueError("recall target must be between 0 and 1 (for example 0.95)")
        if not 0 < self.second_screener_recall <= self.recall_target:
            raise ValueError("second-screener recall must be above 0 and no higher than the recall target")


@dataclass(frozen=True)
class Evidence:
    """What the verdict is decided on.

    ``recall`` is measured with ``unsure`` (and any unanswered record) sent to a person,
    as it would be in real use. ``recall_alone`` counts those as excludes.
    """

    recall: Estimate
    recall_alone: Estimate
    kappa_low: float
    workload_reduction: float
    split: str


@dataclass(frozen=True)
class Check:
    mode: str
    bar: str
    measured: str
    passed: bool


@dataclass(frozen=True)
class Verdict:
    mode: str
    headline: str
    one_line: str
    checks: tuple[Check, ...]
    notes: tuple[str, ...]
    provisional: tuple[str, ...]

    @property
    def label(self) -> str:
        return MODE_LABELS[self.mode]

    @property
    def is_provisional(self) -> bool:
        return bool(self.provisional)


def _passes(value: float, bar: float) -> bool:
    return not math.isnan(value) and value >= bar


def mode_checks(ev: Evidence, policy: Policy) -> tuple[Check, ...]:
    low = ev.recall.low
    k_text = "n/a" if math.isnan(ev.kappa_low) else f"{ev.kappa_low:.2f}"
    return (
        Check(
            SOLE,
            f"Low end of recall at least {pct(policy.recall_target)} (your target)",
            f"low end {pct(low, 1)}",
            _passes(low, policy.recall_target),
        ),
        Check(
            SECOND,
            f"Low end of recall at least {pct(policy.second_screener_recall)}",
            f"low end {pct(low, 1)}",
            _passes(low, policy.second_screener_recall),
        ),
        Check(
            FIRST_PASS,
            f"Agreement clearly better than chance: low end of kappa above {policy.first_pass_min_kappa:.2f}",
            f"low end {k_text}",
            not math.isnan(ev.kappa_low) and ev.kappa_low > policy.first_pass_min_kappa,
        ),
    )


def decide(ev: Evidence, policy: Policy | None = None) -> Verdict:
    """Pick the most trusting way of working whose bar the evidence clears."""
    policy = policy or Policy()
    provisional = []
    if ev.split != "test":
        provisional.append(split_caveat(ev.split))
    positives = ev.recall.total
    if 0 < positives < policy.min_positives:
        provisional.append(
            f"Only {positives} records your team included were scored. That is too few to pin recall "
            f"down: showing {pct(policy.recall_target)} recall with confidence takes at least "
            f"{positives_needed(policy.recall_target)} includes, with none missed."
        )

    if positives == 0:
        return Verdict(
            CANNOT_JUDGE,
            "Can't judge: none of the scored records were ones your team included, so there is no way "
            "to tell how many relevant studies Claude would miss.",
            ONE_LINE[CANNOT_JUDGE],
            (),
            (),
            tuple(provisional),
        )

    checks = mode_checks(ev, policy)
    passed = {c.mode for c in checks if c.passed}
    mode = next((m for m in (SOLE, SECOND, FIRST_PASS) if m in passed), NOT_SUITABLE)

    r = estimate_text(ev.recall)
    low, target = pct_against(ev.recall.low, policy.recall_target)
    low2, second = pct_against(ev.recall.low, policy.second_screener_recall)
    if mode == SOLE:
        headline = (
            "Suitable as the sole screener, with a person checking only the records Claude marks unsure. "
            f"Recall {r} has its low end, {low}, at or above your {target} target."
        )
    elif mode == SECOND:
        headline = (
            "Suitable as a second screener alongside one person, or as a first-pass filter with a person "
            f"checking its excludes. Not suitable as the sole screener: recall {r} has a low end of {low}, "
            f"below your {target} target."
        )
    elif mode == FIRST_PASS:
        headline = (
            "Suitable only as a first-pass filter, with a person checking every record Claude excludes. "
            f"Not suitable as the sole screener or as a second screener: recall was {r}, and its low end, "
            f"{low2}, is below the {second} a second screener needs"
            + (f" and your {target} target." if policy.recall_target > policy.second_screener_recall else ".")
        )
    else:
        headline = (
            f"Not suitable for screening these records. Recall was {r}, and agreement with your team "
            "was not clearly better than chance."
        )

    notes = []
    if ev.recall_alone.total and ev.recall_alone.successes != ev.recall.successes:
        notes.append(
            f"Without a person checking the records Claude marks unsure, recall would be "
            f"{estimate_text(ev.recall_alone)}."
        )
    if mode == SOLE and ev.workload_reduction < 0.10:
        notes.append(
            f"It would cut the reading by only {pct(ev.workload_reduction)}, so it saves little work."
        )
    return Verdict(mode, headline, ONE_LINE[mode], checks, tuple(notes), tuple(provisional))
