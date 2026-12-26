"""Evaluation metrics for comparing Claude's labels with human labels.

Everything here is a pure function over plain Python sequences, so it can be
checked by hand. Binary tasks use the strings ``"include"`` (positive) and
``"exclude"`` (negative); ``resolve_unsure`` maps the third ``"unsure"``
decision onto one of those, depending on how the tool would be used.
"""

from __future__ import annotations

import math
import random
import struct
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from operator import itemgetter

POSITIVE = "include"
NEGATIVE = "exclude"
UNSURE = "unsure"

Z_95 = 1.959963984540054


@dataclass(frozen=True)
class Estimate:
    """A proportion with a 95% confidence interval."""

    value: float
    low: float
    high: float
    successes: int
    total: int

    def __str__(self) -> str:
        return f"{self.value:.1%} ({self.low:.1%}–{self.high:.1%}, {self.successes}/{self.total})"


@dataclass(frozen=True)
class Confusion:
    tp: int
    fp: int
    tn: int
    fn: int

    @property
    def total(self) -> int:
        return self.tp + self.fp + self.tn + self.fn


def wilson_interval(successes: int, total: int, z: float = Z_95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion.

    Preferred over the normal approximation because it behaves sensibly at
    0%, 100% and small n, which are common in screening (few positives).
    """
    if total <= 0:
        return (math.nan, math.nan)
    if not 0 <= successes <= total:
        raise ValueError(f"successes={successes} must be within 0..{total}")
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def proportion(successes: int, total: int) -> Estimate:
    low, high = wilson_interval(successes, total)
    value = successes / total if total else math.nan
    return Estimate(value, low, high, successes, total)


def resolve_unsure(decisions: Sequence[str], unsure_as: str = POSITIVE) -> list[str]:
    """Map ``unsure`` to a binary decision.

    ``unsure_as="include"`` models "unsure goes to a human, who keeps it in
    play", the conservative default for screening, where a missed study is the
    costly error.
    """
    if unsure_as not in (POSITIVE, NEGATIVE):
        raise ValueError(f"unsure_as must be {POSITIVE!r} or {NEGATIVE!r}")
    out = []
    for d in decisions:
        if d == UNSURE:
            out.append(unsure_as)
        elif d in (POSITIVE, NEGATIVE):
            out.append(d)
        else:
            raise ValueError(f"unknown decision {d!r}")
    return out


def _check_pair(truth: Sequence[str], pred: Sequence[str]) -> None:
    if len(truth) != len(pred):
        raise ValueError(f"length mismatch: {len(truth)} labels vs {len(pred)} predictions")


def confusion(truth: Sequence[str], pred: Sequence[str]) -> Confusion:
    _check_pair(truth, pred)
    tp = fp = tn = fn = 0
    for t, p in zip(truth, pred, strict=True):
        for v in (t, p):
            if v not in (POSITIVE, NEGATIVE):
                raise ValueError(f"binary metrics need {POSITIVE!r}/{NEGATIVE!r}, got {v!r}")
        if t == POSITIVE:
            tp, fn = (tp + 1, fn) if p == POSITIVE else (tp, fn + 1)
        else:
            fp, tn = (fp + 1, tn) if p == POSITIVE else (fp, tn + 1)
    return Confusion(tp, fp, tn, fn)


def recall(c: Confusion) -> Estimate:
    """Sensitivity: share of truly relevant items the model kept."""
    return proportion(c.tp, c.tp + c.fn)


def specificity(c: Confusion) -> Estimate:
    return proportion(c.tn, c.tn + c.fp)


def precision(c: Confusion) -> Estimate:
    return proportion(c.tp, c.tp + c.fp)


def workload_reduction(c: Confusion) -> Estimate:
    """Share of all items the model marked exclude, i.e. that a human would
    not need to read if the model's excludes were trusted."""
    return proportion(c.tn + c.fn, c.total)


def cohen_kappa(a: Sequence[str], b: Sequence[str]) -> float:
    """Cohen's kappa for two raters over any set of categories.

    Undefined (``nan``) when chance agreement is 1, i.e. both raters used one and the
    same category for everything: there is no variation to agree about.
    """
    _check_pair(a, b)
    n = len(a)
    if n == 0:
        return math.nan
    return _kappa(Counter(zip(a, b, strict=True)), n)


def _kappa(pairs: Mapping[tuple[str, str], int], n: int) -> float:
    """Kappa from how often each pair of labels (first rater's, second rater's) occurs in ``n`` items."""
    agree, ca, cb = 0, {}, {}
    for (x, y), count in pairs.items():
        ca[x] = ca.get(x, 0) + count
        cb[y] = cb.get(y, 0) + count
        if x == y:
            agree += count
    observed = agree / n
    expected = sum(count * cb.get(k, 0) for k, count in ca.items()) / (n * n)
    if expected == 1:
        return math.nan
    return (observed - expected) / (1 - expected)


def _resampled(
    statistic: Callable[[list[str], list[str]], float],
    a: Sequence[str],
    b: Sequence[str],
    iterations: int,
    seed: int,
) -> Iterator[float]:
    """``statistic`` on each bootstrap resample of the pairs."""
    n = len(a)
    rng = random.Random(seed)
    for _ in range(iterations):
        idx = [rng.randrange(n) for _ in range(n)]
        yield statistic([a[i] for i in idx], [b[i] for i in idx])


def _resampled_kappas(a: Sequence[str], b: Sequence[str], iterations: int, seed: int) -> Iterator[float]:
    """``_resampled(cohen_kappa, ...)``, with exactly the same numbers, in a fraction of the time.

    Kappa needs only how often each pair of labels was drawn, so draws are counted in bulk.
    ``rng.randrange(n)`` takes a 32-bit word from the generator, keeps its top
    ``n.bit_length()`` bits, and takes another word if that comes to n or more. Here a table
    maps the top 16 bits of a word straight to the number of the drawn item's pair, or to 0
    for "take another". The draws are the same ones, so published intervals don't move.
    """
    n = len(a)
    pairs = list(zip(a, b, strict=True))
    numbers = {pair: k for k, pair in enumerate(dict.fromkeys(pairs), start=1)}
    table = bytearray(1 << 16)
    width = len(table) >> n.bit_length()  # how many 16-bit values share the same top bits
    for i, pair in enumerate(pairs):
        table[i * width : (i + 1) * width] = bytes([numbers[pair]]) * width
    words = max(4096, 1 << n.bit_length())  # taken at a time: enough for about n draws or more
    top_halves = struct.Struct("<" + "2xH" * words)
    rng = random.Random(seed)
    drawn, start = b"", 0
    for _ in range(iterations):
        end = start + n
        while len(drawn) < end:
            looked_up = bytes(itemgetter(*top_halves.unpack(rng.randbytes(4 * words)))(table))
            drawn = drawn[start:] + looked_up.translate(None, b"\0")
            start, end = 0, n
        yield _kappa({pair: drawn.count(k, start, end) for pair, k in numbers.items()}, n)
        start = end


def bootstrap_interval(
    statistic: Callable[[list[str], list[str]], float],
    a: Sequence[str],
    b: Sequence[str],
    iterations: int = 2000,
    seed: int = 0,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Percentile bootstrap CI for a paired statistic such as kappa."""
    _check_pair(a, b)
    n = len(a)
    if n == 0:
        return (math.nan, math.nan)
    if statistic is cohen_kappa and n < 1 << 16 and len(set(zip(a, b, strict=True))) < 256:
        resampled = _resampled_kappas(a, b, iterations, seed)
    else:
        resampled = _resampled(statistic, a, b, iterations, seed)
    values = [v for v in resampled if not math.isnan(v)]
    if not values:
        return (math.nan, math.nan)
    values.sort()
    lo = values[int((alpha / 2) * (len(values) - 1))]
    hi = values[int((1 - alpha / 2) * (len(values) - 1))]
    return (lo, hi)


@dataclass(frozen=True)
class ThresholdPoint:
    threshold: float
    recall: float
    specificity: float
    screened_fraction: float


def threshold_sweep(truth: Sequence[str], scores: Sequence[float]) -> list[ThresholdPoint]:
    """Recall/specificity at every distinct score threshold (include if score >= t),
    highest threshold first."""
    _check_pair(truth, scores)
    positives = sum(t == POSITIVE for t in truth)
    negatives = len(truth) - positives
    points = []
    for t in sorted(set(scores), reverse=True):
        kept = [s >= t for s in scores]
        tp = sum(k and y == POSITIVE for k, y in zip(kept, truth, strict=True))
        tn = sum((not k) and y != POSITIVE for k, y in zip(kept, truth, strict=True))
        points.append(
            ThresholdPoint(
                threshold=t,
                recall=tp / positives if positives else math.nan,
                specificity=tn / negatives if negatives else math.nan,
                screened_fraction=sum(kept) / len(truth),
            )
        )
    return points


def wss_at_recall(
    truth: Sequence[str], scores: Sequence[float], target: float = 0.95, ties: str = "random"
) -> float:
    """Work Saved over Sampling at a target recall (Cohen et al., 2006).

    Items are read in descending score order until ``target`` of the positives are
    found. WSS = (items not read) / N - (1 - target); the ``-(1 - target)`` term is
    the saving random reading would give at that recall, so 0 means no better than
    random.

    Scores with few levels have large ties. ``ties="random"`` (the default) reads each
    tied group in random order and returns the expected value: if r more positives are
    needed from a group of g records holding g₊ positives, the expected number read is
    r(g + 1)/(g₊ + 1). ``ties="worst"`` reads every negative in a tied group first.
    """
    _check_pair(truth, scores)
    if ties not in ("random", "worst"):
        raise ValueError("ties must be 'random' or 'worst'")
    n = len(truth)
    positives = sum(t == POSITIVE for t in truth)
    if n == 0 or positives == 0:
        return math.nan
    needed = math.ceil(target * positives - 1e-9)
    groups: dict[float, list[int]] = {}
    for s_, t in zip(scores, truth, strict=True):
        g = groups.setdefault(s_, [0, 0])
        g[0] += 1
        g[1] += t == POSITIVE
    read, found = 0.0, 0
    for score in sorted(groups, reverse=True):
        size, pos = groups[score]
        if found + pos < needed:
            read, found = read + size, found + pos
            continue
        r = needed - found
        if ties == "random":
            read += r * (size + 1) / (pos + 1)
        else:
            read += size - pos + r
        return (n - read) / n - (1 - target)
    return math.nan  # unreachable: all positives are eventually read


def flip_rate(runs: Sequence[Sequence[str]]) -> Estimate:
    """Share of items whose decision differs across repeated runs.

    ``runs`` is one sequence of decisions per run, aligned by item.
    """
    if len(runs) < 2:
        raise ValueError("need at least two runs")
    n = len(runs[0])
    if any(len(r) != n for r in runs):
        raise ValueError("all runs must cover the same items")
    flipped = sum(len({r[i] for r in runs}) > 1 for i in range(n))
    return proportion(flipped, n)
