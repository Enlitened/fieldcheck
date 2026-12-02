"""The verdict: which way of using Claude the evidence supports.

Everything here is a pure function of a few numbers, so the logic can be read and
tested on its own. Each way of working is judged on two things together:

- **recall**: the share of your team's includes that stay in play (are not dropped).
  Missing a relevant study is the costly error, so a way of working is named only when
  the *low end* of the two-sided 95% Wilson interval clears its bar (in effect 97.5%
  one-sided confidence), not the headline figure.
- **screening out**: the share of your team's *excludes* that Claude rules out. A way
  of working that keeps most irrelevant records saves little: a sole screener sends
  them on to full text, and a cautious filter leaves them for a person to read. So it
  must rule out at least ``Policy.min_screen_out`` of them. The 50% default is a
  judgement call, not a published standard.

The ways of working, from most to least trust placed in Claude:

- sole screener: Claude's decisions stand. Its includes go on to full text, and a
  person reads what it marks unsure or doesn't answer.
- cautious filter: Claude drops only the records it excludes with full confidence
  (5 of 5). A person screens everything else. The confidence level is fixed in the
  code, not tuned on the records being scored.
- second screener: Claude and one person both screen every record. A record goes
  forward if either says include (Claude's unsure records go forward too). Nothing is
  dropped on Claude's word alone. The verdict judges Claude's own recall against a bar
  for one human screener. What Claude adds to a person is measured only when the data
  has a second person's labels, and is then reported beside the verdict.

If none clears its bar on the low end of its interval, but at least one could on the
high end, the verdict is "not yet shown": the data can't tell either way, usually
because there are too few includes. "Not suitable" needs the evidence against: every
way of working misses its bars even at the high end of its interval (or rules out too
few excludes). So a lucky sample is unlikely to pass, and an unlucky one is unlikely to
fail. Too many unanswered records or includes, or no includes at all, give "can't judge".
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from fieldcheck.metrics import Z_95, Estimate, wilson_interval

SOLE = "sole_screener"
CAUTIOUS = "cautious_filter"
SECOND = "second_screener"
NOT_YET = "not_yet_shown"
NOT_SUITABLE = "not_suitable"
CANNOT_JUDGE = "cannot_judge"

WAYS = (SOLE, CAUTIOUS, SECOND)  # most trust in Claude first

MODE_LABELS = {
    SOLE: "Sole screener",
    CAUTIOUS: "Cautious filter",
    SECOND: "Second screener",
    NOT_YET: "Not yet shown",
    NOT_SUITABLE: "Not suitable",
    CANNOT_JUDGE: "Can't judge yet",
}

MODE_DESCRIPTIONS = {
    SOLE: "Claude's decisions stand. Its includes go on to full text; a person reads the records it marks "
    "unsure or doesn't answer.",
    CAUTIOUS: "Claude drops only the records it excludes with full confidence (5 of 5). A person screens "
    "everything else.",
    SECOND: "Claude and one person both screen every record. A record goes forward unless both exclude it, "
    "so Claude's includes, unsures and unanswered records all go forward.",
}

ONE_LINE = {
    SOLE: "Claude can screen records like these on its own, with a person checking the ones it is "
    "unsure about.",
    CAUTIOUS: "Claude can safely set aside the records it is certain are irrelevant, but a person must "
    "still screen everything else.",
    SECOND: "Claude could be tried as the second of two screeners, with a record going forward unless both "
    "exclude it. Whether it catches the studies a person misses wasn't measured.",
    NOT_YET: "The early results are promising, but there isn't enough evidence yet to rely on Claude "
    "for screening.",
    NOT_SUITABLE: "Claude's decisions on these records don't match our experts well enough to use.",
    CANNOT_JUDGE: "There isn't enough to judge from yet.",
}


# ---------------------------------------------------------------- formatting


NOT_YET_BELOW = (
    "There isn't enough evidence yet to say whether Claude is good enough for screening records like these."
)


def pct(x: float, digits: int = 0) -> str:
    """``0.75 -> "75%"``. ``nan`` becomes "n/a"."""
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{x * 100:.{digits}f}%"


def pct_bar(x: float) -> str:
    """A bar or target, with decimals only when it needs them: 95%, 97.5%."""
    for digits in (0, 1, 2):
        if abs(round(x * 100, digits) - x * 100) < 1e-9:
            return pct(x, digits)
    return pct(x, 2)


def pct_against(x: float, bar: float) -> tuple[str, str]:
    """Format a value and the bar it is compared with, adding decimals until the two
    look different, so "95% is below your 95% target" can't happen."""
    for digits in (0, 1, 2):
        a, b = pct(x, digits), pct(bar, digits)
        if a != b or x == bar:
            return a, pct_bar(bar) if digits == 0 else b
    return pct(x, 2), pct(bar, 2)


def _digits_near(e: Estimate, *bars: float | None) -> int:
    """One decimal when the value or its low end is within a point of any of the bars,
    so a rounded "95%" never sits beside "below the 95% needed"."""
    if e.total == 0:
        return 0
    near = any(abs(e.low - b) < 0.01 or abs(e.value - b) < 0.01 for b in bars if b is not None)
    return 1 if near else 0


def estimate_text(e: Estimate, digits: int = 0) -> str:
    """``"75% (95% CI 51–90%)"``."""
    if e.total == 0:
        return "n/a (nothing to measure)"
    low = pct(e.low, digits).removesuffix("%")
    return f"{pct(e.value, digits)} (95% CI {low}–{pct(e.high, digits)})"


def kept_text(e: Estimate, *bars: float | None) -> str:
    """``"12 of 16 of your team's includes (75%; 95% CI 51–90%)"``; "all 16" when none was lost.
    With ``bars``, a decimal is added when a figure is within a point of one of them."""
    d = _digits_near(e, *bars)
    count = f"all {e.total}" if e.successes == e.total else f"{e.successes} of {e.total}"
    low = pct(e.low, d).removesuffix("%")
    return f"{count} of your team's includes ({pct(e.value, d)}; 95% CI {low}–{pct(e.high, d)})"


# ---------------------------------------------------------------- sample size


def positives_needed(target: float, misses: int = 0) -> int:
    """The fewest includes that could show recall of at least ``target`` (the Wilson
    low end) when Claude misses ``misses`` of them.

    With none missed the low end is n / (n + 1.96²), so 95% needs n ≥ 19 × 1.96² = 73.
    """
    if not 0 < target < 1:
        raise ValueError("target must be between 0 and 1")
    if misses < 0:
        raise ValueError("misses must be 0 or more")
    n = max(misses + 1, math.floor(target * Z_95**2 / (1 - target)))  # the no-miss bound, from below
    while wilson_interval(n - misses, n)[0] < target:
        n += 1
    return n


def best_low_end(positives: int, target: float) -> tuple[float, int]:
    """For a set with ``positives`` includes: the highest low end it could show (none
    missed), and how many misses it could absorb while still reaching ``target``
    (-1 if it can't reach it at all)."""
    if positives <= 0:
        return math.nan, -1
    best = wilson_interval(positives, positives)[0]
    k = -1
    while k + 1 < positives and wilson_interval(positives - (k + 1), positives)[0] >= target:
        k += 1
    return best, k


def split_caveat(split: str) -> str:
    """Why a result from this split is not the final score."""
    if split == "all":
        return (
            "This run mixes the dev split, used for tuning the prompt, with the test split, so it is "
            "not a clean test. Score the test split on its own, once, when the prompt is final."
        )
    return (
        f"This is the {split} split. It is for tuning the prompt, so it is not the final score. Score "
        "the test split once, when the prompt is final."
    )


# ---------------------------------------------------------------- inputs


HUMAN_SCREENER_RECALL = 0.87  # single-reviewer sensitivity, Gartlehner et al. 2020 (86.6%)


@dataclass(frozen=True)
class Policy:
    """The bars each way of working must clear. Change them to suit your review.

    ``second_screener_recall`` stands in for what one human screener achieves. The
    default, 87%, is the single-reviewer sensitivity in Gartlehner et al. 2020 (86.6%,
    J Clin Epidemiol 121:20-28); Waffenschmidt et al. 2019 found a median of 95%, so it
    is the lenient end of the published range. Set it to your own screeners' recall if
    you know it.
    """

    recall_target: float = 0.95
    second_screener_recall: float = HUMAN_SCREENER_RECALL
    min_screen_out: float = 0.50
    max_unanswered: float = 0.05
    min_positives: int = 30

    def __post_init__(self) -> None:
        if not 0 < self.recall_target < 1:
            raise ValueError("recall target must be between 0 and 1 (for example 0.95)")
        if not 0 < self.second_screener_recall <= self.recall_target:
            raise ValueError("second-screener recall must be above 0 and no higher than the recall target")
        if not 0 <= self.min_screen_out < 1 or not 0 <= self.max_unanswered < 1:
            raise ValueError("min_screen_out and max_unanswered must be between 0 and 1")

    def bar(self, way: str) -> float:
        return self.second_screener_recall if way == SECOND else self.recall_target


@dataclass(frozen=True)
class Option:
    """One way of working, measured on a run.

    ``recall``: your team's includes that stay in play. ``ruled_out``: records Claude
    rules out (dropped unread; for a second screener, the records its vote rules out).
    ``negatives_ruled_out`` of ``negatives``: the same, among your team's excludes.
    ``to_person``: records a person reads because Claude was unsure or gave no answer.
    """

    way: str
    recall: Estimate
    ruled_out: int
    total: int
    negatives_ruled_out: int
    negatives: int
    to_person: int = 0

    @property
    def kept(self) -> int:
        return self.total - self.ruled_out

    @property
    def screen_out(self) -> float:
        return self.negatives_ruled_out / self.negatives if self.negatives else math.nan

    @property
    def saving(self) -> float:
        return self.ruled_out / self.total if self.total else math.nan

    def reading_text(self) -> str:
        n = f"{self.total:,}"
        if self.way == SOLE:
            direct = self.kept - self.to_person
            return (
                f"Claude rules out {self.ruled_out:,} of {n} ({pct(self.saving)}). "
                f"Of the {self.kept:,} kept, "
                f"{direct:,} go straight to full text and {self.to_person:,} to a person"
            )
        if self.way == CAUTIOUS:
            return (
                f"Claude rules out {self.ruled_out:,} of {n} ({pct(self.saving)}). "
                f"A person screens the other {self.kept:,}"
            )
        return f"One person screens all {n}, instead of two. Claude also sends {self.kept:,} forward"


@dataclass(frozen=True)
class Baseline:
    """What a second person's labels show, on the scored records that have them.

    ``rater2``: the main label's includes your second rater kept. ``union``: those kept
    by the second rater or Claude, which is what Claude as a second screener gives you.
    """

    rater2: Estimate
    union: Estimate


@dataclass(frozen=True)
class Evidence:
    options: tuple[Option, ...]  # one per entry in WAYS, in that order
    recall_alone: Estimate  # Claude's include/exclude only, unsure and unanswered dropped
    unanswered: int
    unanswered_positives: int
    total: int
    split: str
    test_positives: int | None = None  # includes in this file's test split, when known
    limited: bool = False  # the run scored a sample (``limit``), not the whole split
    dev_overlap: int = 0  # test records an earlier dev run already used
    baseline: Baseline | None = None  # from second-rater labels, when the scored records have them
    test_reused: int = 0  # test records an earlier test run already scored

    @property
    def has_baseline(self) -> bool:
        return self.baseline is not None

    def option(self, way: str) -> Option:
        return next(o for o in self.options if o.way == way)

    @property
    def positives(self) -> int:
        return self.options[0].recall.total if self.options else 0


# ---------------------------------------------------------------- the decision


@dataclass(frozen=True)
class Check:
    way: str
    reading: str
    kept: str
    bar: str
    passed: bool
    undecided: bool  # the interval reaches the bar, but its low end doesn't: more data could go either way
    headline_clears: bool = False  # the headline figure itself clears the bar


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


def _at_least(value: float, bar: float) -> bool:
    return not math.isnan(value) and value >= bar


def check(option: Option, policy: Policy, alone: Estimate | None = None) -> Check:
    """How one way of working did against its bars. ``alone``: Claude's own includes only."""
    bar = policy.bar(option.way)
    screens = _at_least(option.screen_out, policy.min_screen_out)
    r = option.recall
    d = _digits_near(r, bar)
    if option.way == SECOND:
        bar_text = f"Low end of recall at least {pct_bar(bar)} " + (
            "(one human screener's recall in a published trial; set your own)"
            if bar == HUMAN_SCREENER_RECALL
            else "(your stand-in for one human screener)"
        )
        kept = (
            f"Claude's includes and unsures kept {r.successes} of {r.total} includes: {estimate_text(r, d)}"
        )
        if alone is not None and alone.total:
            kept += f". Its includes alone kept {alone.successes}: {estimate_text(alone)}"
    else:
        bar_text = f"Low end of recall at least {pct_bar(bar)} (your target)"
        kept = f"{r.successes} of {r.total} includes kept: {estimate_text(r, d)}"
    bar_text += (
        f", and Claude rules out at least {pct_bar(policy.min_screen_out)} of the records your team excluded"
    )
    kept += f". It rules out {pct(option.screen_out)} of your team's excludes"
    return Check(
        way=option.way,
        reading=option.reading_text(),
        kept=kept,
        bar=bar_text,
        passed=screens and _at_least(r.low, bar),
        undecided=screens and _at_least(r.high, bar) and not _at_least(r.low, bar),
        headline_clears=screens and _at_least(r.value, bar),
    )


def decide(ev: Evidence, policy: Policy | None = None) -> Verdict:
    """Pick the most trusting way of working whose bars the evidence clears."""
    policy = policy or Policy()
    provisional = []
    if ev.split != "test":
        provisional.append(split_caveat(ev.split))
    if ev.limited:
        provisional.append(
            f"This run scored a sample of {ev.total:,} records, not the whole split. Score the whole test "
            "split for the result that counts."
        )
    if ev.dev_overlap:
        provisional.append(
            f"{ev.dev_overlap:,} of the test records were already used in an earlier dev run of this review, "
            "so this is not a clean test."
        )
    if ev.test_reused:
        provisional.append(
            f"{ev.test_reused:,} of the test records were already scored in an earlier test run of this "
            "review, so this is a re-score, not a fresh test."
        )
    positives = ev.positives
    if 0 < positives < policy.min_positives:
        provisional.append(
            f"Only {positives} records your team included were scored. That is too few to pin recall "
            f"down: showing {pct_bar(policy.recall_target)} recall takes at least "
            f"{positives_needed(policy.recall_target)} includes with none missed "
            f"({positives_needed(policy.recall_target, 1)} if one is missed)."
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
    if ev.options[0].negatives == 0:
        return Verdict(
            CANNOT_JUDGE,
            "Can't judge: none of the scored records were ones your team excluded, so there is no way "
            "to tell how much reading Claude would save.",
            ONE_LINE[CANNOT_JUDGE],
            (),
            (),
            tuple(provisional),
        )
    share = ev.unanswered / ev.total if ev.total else 0
    share_pos = ev.unanswered_positives / positives
    if share > policy.max_unanswered or share_pos > policy.max_unanswered:
        which = (
            f"{ev.unanswered_positives:,} of the {positives:,} records your team included ({pct(share_pos)})"
            if share_pos > policy.max_unanswered
            else f"{ev.unanswered:,} of {ev.total:,} records ({pct(share)})"
        )
        return Verdict(
            CANNOT_JUDGE,
            f"Can't judge: {which} got no answer from Claude. Find out why (see “Records without an "
            "answer”) and send them again before judging.",
            ONE_LINE[CANNOT_JUDGE],
            (),
            (),
            tuple(provisional),
        )

    checks = tuple(check(ev.option(w), policy, ev.recall_alone if w == SECOND else None) for w in WAYS)
    by_way = {c.way: c for c in checks}
    passed = [w for w in WAYS if by_way[w].passed]
    undecided = [w for w in WAYS if by_way[w].undecided]
    # name the way whose headline clears its bar, if any; otherwise the one whose interval reaches it
    closest = ([w for w in undecided if by_way[w].headline_clears] or undecided or [None])[0]

    if passed:
        mode = passed[0]
        headline = _passed_headline(ev, policy, mode)
    elif closest:
        mode = NOT_YET
        headline = _promising_headline(ev, policy, closest)
    else:
        mode = NOT_SUITABLE
        headline = _failed_headline(ev, policy)

    one_line = ONE_LINE[mode]
    if mode == NOT_YET and not by_way[closest].headline_clears:
        one_line = NOT_YET_BELOW
    notes = []
    if mode == SECOND and ev.baseline is None:
        provisional.append(
            "A second screener only helps if Claude misses different studies from your human screener. "
            "This data has no second person's labels, so that wasn't checked."
        )
    elif mode == SECOND:
        b = ev.baseline
        one_line = (
            "Claude could be tried as the second of two screeners, with a record going forward unless both "
            "exclude it. Your second rater's labels show what it adds to one person."
        )
        if b.union.total:
            notes.append(
                f"On the records that also have your second rater's label, your second rater alone kept "
                f"{kept_text(b.rater2)}. With Claude as a second screener beside them, {kept_text(b.union)} "
                "were kept. The verdict rests on Claude's own recall against the bar, not on these figures, "
                "so read them before deciding."
            )
        if b.union.total < policy.min_positives:
            provisional.append(
                f"Only {b.union.total} of the records with a second person's label were ones your team "
                "included. That is too few to tell whether Claude catches the studies a person misses."
            )
    cautious_named = mode == CAUTIOUS or (mode == NOT_YET and closest == CAUTIOUS)
    if ev.split != "test" and cautious_named:
        provisional.append(
            "The cautious filter relies on Claude's confidence meaning something. Its rule (drop only "
            "excludes at confidence 5) was chosen by looking at dev-split results, so on a dev split it "
            "is not independent evidence. The confidence table below shows how often each level was wrong."
        )

    sole = ev.option(SOLE)
    if ev.recall_alone.total and ev.recall_alone.successes != sole.recall.successes:
        notes.append(
            "If nobody checked the records Claude marks unsure or doesn't answer, it would have kept "
            f"{kept_text(ev.recall_alone)}."
        )
    if ev.unanswered_positives:
        notes.append(
            f"{ev.unanswered_positives} of the includes counted as kept got no answer from Claude: they are "
            "counted as kept only because a person would read them."
        )
    return Verdict(mode, headline, one_line, checks, tuple(notes), tuple(provisional))


Z_80 = 0.8416212335729143  # one-sided 80% power


def includes_needed(rate: float, bar: float, power: float | None = 0.8) -> int | None:
    """About how many includes a new test set needs for the Wilson low end to clear
    ``bar``, if Claude's true recall is ``rate``. ``None`` if the rate isn't above the bar.

    The low end equals ``bar`` when n = z² · bar(1 − bar) / (rate − bar)², so at exactly
    that size the chance of clearing the bar is about even. With ``power`` (default 80%)
    the size is raised so that a set that large clears it about that often.
    """
    if rate <= bar:
        return None
    spread = Z_95 * math.sqrt(bar * (1 - bar))
    if power is not None and rate < 1:
        spread += Z_80 * math.sqrt(rate * (1 - rate))
    return math.ceil((spread / (rate - bar)) ** 2 - 1e-9)


def _settle(ev: Evidence, policy: Policy, way: str) -> str:
    """What it would take to settle a "not yet shown" verdict, given the data available."""
    o = ev.option(way)
    bar = policy.bar(way)
    need = includes_needed(o.recall.value, bar)
    if need is None:
        return "More records won't settle it at the rate seen here."
    if need > 5_000:
        return (
            f"The rate seen here ({pct(o.recall.value)}) is barely above the {pct_bar(bar)} bar, "
            "so no realistic test set would settle it."
        )
    general = (
        f"If Claude really keeps {pct(o.recall.value)}, a test set needs about {need:,} includes for a "
        f"good (80%) chance of showing {pct_bar(bar)}."
    )
    if ev.split == "test" or ev.test_positives is None:
        return f"{general} This needs a larger set of labelled records."
    if ev.test_positives >= need:
        return f"{general} This file's test split has {ev.test_positives}, so it could settle it."
    return f"{general} This file's test split has only {ev.test_positives}, so this data can't settle it."


def _passed_headline(ev: Evidence, policy: Policy, way: str) -> str:
    o = ev.option(way)
    low, bar = pct_against(o.recall.low, policy.bar(way))
    if _digits_near(o.recall, policy.bar(way), policy.recall_target) and "." not in low:
        low = pct(o.recall.low, 1)  # match the decimals in the interval beside it
    kept = kept_text(o.recall, policy.bar(way), policy.recall_target)
    if way == SOLE:
        head = (
            "Suitable as the sole screener. Claude's decisions stand, and a person reads only the "
            f"{o.to_person:,} records it marks unsure or doesn't answer"
        )
        tail = f"Claude rules out {pct(o.saving)} of records unread."
    elif way == CAUTIOUS:
        head = (
            "Suitable as a cautious filter. Claude drops only the records it excludes with full confidence, "
            "and a person screens the rest"
        )
        sole = ev.option(SOLE)
        # Symmetric with "not suitable" overall: only when even the high end misses the target,
        # or too few excludes are ruled out. Otherwise the data can't tell either way.
        could = _at_least(sole.recall.high, policy.recall_target) and _at_least(
            sole.screen_out, policy.min_screen_out
        )
        sole_word = "Not yet shown as the sole screener" if could else "Not suitable as the sole screener"
        tail = (
            f"That spares a person {pct(o.saving)} of the reading. {sole_word}: "
            f"with all its excludes dropped, it kept {kept_text(sole.recall)}."
        )
    else:
        head = (
            "Suitable to try as a second screener alongside one person, with a record going forward unless "
            "both exclude it"
        )
        tail = _unread_not_shown(ev, policy)
    target = "your target" if way != SECOND else "the second-screener bar"
    who = "Claude's includes and unsures" if way == SECOND else "Claude's decisions"
    return f"{head}. {who} kept {kept}; even the low end, {low}, meets {target} of {bar}. {tail}"


def _unread_not_shown(ev: Evidence, policy: Policy) -> str:
    """Why neither way of dropping records unread passed, naming the bar each one missed."""
    target = pct_bar(policy.recall_target)
    recall_ok = [w for w in (SOLE, CAUTIOUS) if _at_least(ev.option(w).recall.low, policy.recall_target)]
    if not recall_ok:
        return (
            "Dropping records unread was not shown: no way of doing that reached your "
            f"{target} target at the low end of its interval."
        )
    o = ev.option(recall_ok[0])
    role = "sole screener" if o.way == SOLE else "cautious filter"
    low, _ = pct_against(o.recall.low, policy.recall_target)
    out, need = pct_against(o.screen_out, policy.min_screen_out)  # never "50%, under the 50% needed"
    return (
        f"Dropping records unread was not shown. As a {role}, Claude kept enough includes (low end "
        f"{low}, against your {target} target), but it ruled out only {out} of the records your team "
        f"excluded, under the {need} needed to save much reading."
    )


def _promising_headline(ev: Evidence, policy: Policy, way: str) -> str:
    o = ev.option(way)
    bar_value = policy.bar(way)
    low, bar = pct_against(o.recall.low, bar_value)
    role = {SOLE: "the sole screener", CAUTIOUS: "a cautious filter", SECOND: "a second screener"}[way]
    gain = "" if way == SECOND else f" and would have spared a person {pct(o.saving)} of the reading"
    who = "Claude's includes and unsures" if way == SECOND else "Claude"
    r = o.recall
    count = (
        f"all {r.total} of your team's"
        if r.successes == r.total
        else f"{r.successes} of your team's {r.total}"
    )
    asked = "you asked for" if way != SECOND else "the bar is"
    if not _at_least(r.value, bar_value):
        d = _digits_near(r, bar_value)
        below = "below the " + pct_bar(bar_value) + (" you asked for" if way != SECOND else " bar")
        return (
            f"Not yet shown. Closest: as {role}, {who} kept {count} includes ({pct(r.value, d)}), {below}"
            f"{',' if gain else ''}{gain}. With {r.total} includes the true figure could be anywhere "
            f"from {pct(r.low, d)} to {pct(r.high, d)}, so this can't tell whether it reaches "
            f"{pct_bar(bar_value)}. If Claude really "
            f"keeps {pct(r.value, d)}, more records would most likely show it falls short."
        )
    return (
        f"Not yet shown. Closest: as {role}, {who} kept {count} includes{gain}. "
        f"But {o.recall.total} includes are too few to be sure: the true figure could be as low "
        f"as {low}, and {asked} {bar}. "
        f"{_settle(ev, policy, way)}"
    )


def _failed_headline(ev: Evidence, policy: Policy) -> str:
    sole, cautious = ev.option(SOLE), ev.option(CAUTIOUS)
    if not _at_least(sole.screen_out, policy.min_screen_out):
        return (
            f"Not suitable for screening these records. Claude rules out only {pct(sole.screen_out)} of the "
            "records your team excluded, so it saves little reading and sends most of them on to full text."
        )
    # The sole screener rules out enough, so it (and the second screener, with the same recall)
    # failed on recall: even the high end of the interval is below both bars.
    second, target = policy.second_screener_recall, policy.recall_target
    high, bar = pct_against(sole.recall.high, second)
    if not _at_least(cautious.screen_out, policy.min_screen_out):
        careful = (
            f"It is also fully confident about too few of its excludes ({pct(cautious.screen_out)} of your "
            "team's excludes) for a cautious filter to save reading."
        )
    else:
        c_high, c_bar = pct_against(cautious.recall.high, target)
        careful = (
            "Dropping only the excludes it is fully confident about kept just "
            f"{kept_text(cautious.recall, target)}; even the high end, {c_high}, is below your {c_bar} "
            "target."
        )
    return (
        f"Not suitable for screening these records. With all its excludes dropped, Claude kept "
        f"{kept_text(sole.recall, second)}. Even the high end of that interval, {high}, is below the {bar} "
        f"a second screener needs. {careful}"
    )
