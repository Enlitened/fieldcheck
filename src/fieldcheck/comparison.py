"""``fieldcheck compare RUN...``: one page comparing models across reviews.

It reads finished run folders (or exported copies), so it rebuilds offline. Main test
runs give each model's results per review; stability runs (``--stability``) give the
flip rates; a codes file gives the failure taxonomy. The statistics come from
``assess``, ``compare``, ``taxonomy`` and ``verdict``; this module only puts them
together and renders ``compare.html.j2``.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from itertools import combinations
from pathlib import Path

from markupsafe import Markup, escape

from fieldcheck import __version__
from fieldcheck.assess import Prediction
from fieldcheck.compare import (
    Paired,
    Stability,
    best_verdict,
    clustering,
    kept,
    kept_cautious,
    output_tokens_per_item,
    paired,
    pool,
    pooled_recall,
    stability,
)
from fieldcheck.metrics import NEGATIVE, POSITIVE, Estimate, proportion
from fieldcheck.pricing import PRICES, PRICES_SOURCE
from fieldcheck.report import ReportData, _environment, build, model_label, read_predictions
from fieldcheck.taxonomy import (
    CRITERIA,
    FAILURE_TYPES,
    Agreement,
    Code,
    Coverage,
    agreement,
    check_summary,
    coverage,
    load_codes,
    load_second_pass,
    missed_includes,
    tally,
)
from fieldcheck.verdict import CAUTIOUS, MODE_LABELS, SOLE, WAYS, _digits_near, estimate_text

COMPARE_NAME = "compare.html"
EXAMPLES_PER_TYPE = 3


def model_order(model: str) -> tuple[float, str]:
    """Cheapest model first."""
    price = PRICES.get(model)
    return (price.output if price else math.inf, model)


@dataclass
class ModelResult:
    review: str
    model: str
    data: ReportData
    output_tokens: float  # mean per answered record, thinking included

    @property
    def sole(self):
        return self.data.evidence.option(SOLE)

    @property
    def cost(self) -> float:
        return self.data.summary.get("cost_usd", math.nan)

    @property
    def cost_per_1000(self) -> float:
        return self.data.summary.get("cost_per_1000_items_usd", math.nan)

    @property
    def served_by(self) -> Counter:
        return Counter(p.served_by or "(not recorded)" for p in self.data.preds if p.answered)


@dataclass
class ModelTotal:
    model: str
    reviews: int
    records: int
    recall: Estimate  # includes kept with unsure checked, pooled
    recall_alone: Estimate
    screen_out: Estimate  # team excludes Claude excluded, pooled
    cost: float
    output_tokens: float
    served_by: Counter
    excludes: int = 0
    low_confidence_excludes: int = 0  # the prompt says these should have been "unsure"

    @property
    def cost_per_1000(self) -> float:
        return 1000 * self.cost / self.records if self.records else math.nan


@dataclass
class FailureExample:
    code: Code
    pred: Prediction
    title: str


@dataclass
class Comparison:
    models: list[str]
    reviews: list[str]
    common: list[str]  # reviews every model ran; the totals use only these
    results: dict[tuple[str, str], ModelResult]
    totals: list[ModelTotal]
    pairs: list[tuple[Paired, list[tuple[str, Paired]]]]  # pooled, then per review
    stability: dict[str, tuple[Stability, list[str]]]  # model -> result, reviews covered
    codes: list[Code]
    coverage: Coverage | None
    tallies: dict[str, Counter]
    criteria_tallies: dict[str, Counter]
    examples: dict[str, list[FailureExample]]
    misses: dict[tuple[str, str], list[Prediction]]
    redacted: bool
    second_pass: Agreement | None = None
    cautious_pairs: list[Paired] = field(default_factory=list)  # pooled, under the cautious filter's rule
    notes: list[str] = field(default_factory=list)
    generated: str = ""

    def result(self, review: str, model: str) -> ModelResult | None:
        return self.results.get((review, model))

    def best(self, review: str) -> tuple[str, list[str]]:
        """The most trusting verdict any model reached on ``review``, and who reached it, cheapest first."""
        verdicts = {m: res.data.verdict.mode for m in self.models if (res := self.result(review, m))}
        return best_verdict(verdicts, self.models)

    def lone_pass(self, review: str) -> bool:
        """True when a way of working was named for ``review`` by only one of several models.

        Taking the best of several tries favours a lucky result, so such a verdict is
        provisional: it needs repeating on new records."""
        best, who = self.best(review)
        ran = sum(1 for m in self.models if self.result(review, m))
        return best in WAYS and len(who) == 1 and ran > 1


def _meta(folder: Path) -> dict:
    path = folder / "config.json"
    if not path.exists():
        raise ValueError(f"{folder} is not a fieldcheck run folder (no config.json)")
    return json.loads(path.read_text(encoding="utf-8"))


def _prefixed(review: str, preds: list[Prediction]) -> list[Prediction]:
    return [replace(p, id=f"{review}/{p.id}") for p in preds]


def _examples(
    codes: list[Code],
    misses: dict[tuple[str, str], list[Prediction]],
    results: dict[tuple[str, str], ModelResult],
    n: int,
) -> list[FailureExample]:
    """Up to ``n`` examples, one record each, spread over reviews: person-checked codes and
    cheaper models first, then one per review before a second from any review."""
    ordered = sorted(codes, key=lambda c: (not c.checked, model_order(c.model), c.review, c.item_id))
    chosen: list[FailureExample] = []
    seen: set[tuple[str, str]] = set()
    for one_per_review in (True, False):
        for c in ordered:
            if len(chosen) == n:
                return chosen
            if (c.review, c.item_id) in seen or (
                one_per_review and any(e.code.review == c.review for e in chosen)
            ):
                continue
            pred = next((p for p in misses[(c.review, c.model)] if p.id == c.item_id), None)
            if pred is None:
                continue
            title = (results[(c.review, c.model)].data.texts.get(c.item_id) or ("", ""))[0]
            chosen.append(FailureExample(c, pred, title))
            seen.add((c.review, c.item_id))
    return chosen


def build_comparison(
    folders: list[str | Path],
    codes_path: str | Path | None = None,
    redact: bool | None = None,
    second_pass_path: str | Path | None = None,
) -> Comparison:
    """Gather main test runs, stability runs and failure codes into one comparison."""
    results: dict[tuple[str, str], ModelResult] = {}
    stab_runs: dict[tuple[str, str], list[tuple[str, str, list[Prediction]]]] = {}
    notes: list[str] = []
    exported = []
    for folder in map(Path, folders):
        meta = _meta(folder)
        cfg = meta["config"]
        review, model = cfg["name"], cfg["model"]
        exported.append(bool(meta.get("exported")))
        if cfg.get("purpose", "main") == "stability":
            stab_runs.setdefault((review, model), []).append(
                (folder.name, meta.get("prompt_sha256", ""), read_predictions(folder / "predictions.csv"))
            )
            continue
        if cfg["split"] != "test" or cfg.get("limit") is not None:
            notes.append(f"Left out {folder.name}: only whole test-split runs are compared.")
            continue
        if (review, model) in results:
            raise ValueError(
                f"two main test runs of {review} with {model}: {results[(review, model)].data.run_name} "
                f"and {folder.name}. Pass one."
            )
        with open(folder / "predictions.csv", newline="", encoding="utf-8") as fh:
            tokens = output_tokens_per_item(list(csv.DictReader(fh)))
        data = build(folder, redact=redact)
        results[(review, model)] = ModelResult(review, model, data, tokens)
    if not results:
        raise ValueError("no main test runs among the folders given")
    # Reruns in folder-name order (their start time), whatever order the folders were given in,
    # and only those made with the main run's prompt.
    stab: dict[tuple[str, str], list[list[Prediction]]] = {}
    for key, runs in stab_runs.items():
        main = results.get(key)
        same = [r for r in sorted(runs) if main and r[1] == main.data.meta.get("prompt_sha256")]
        if main and len(same) < len(runs):
            notes.append(
                f"Left out {len(runs) - len(same)} stability rerun(s) of {key[0]} with "
                f"{model_label(key[1])}: a different prompt from the main run."
            )
        if same:
            stab[key] = [preds for _, _, preds in same]
    if redact is None:
        redact = any(exported)

    models = sorted({m for _, m in results}, key=model_order)
    reviews = sorted({r for r, _ in results})

    # Totals add up only the reviews every model ran, so they compare like with like.
    common = [r for r in reviews if all((r, m) in results for m in models)]
    if not common:
        raise ValueError("no review was run with every model, so there is nothing to compare like with like")
    if len(common) < len(reviews):
        left_out = ", ".join(r for r in reviews if r not in common)
        notes.append(f"The totals leave out {left_out}: not every model was run on it.")
    totals = []
    for m in models:
        rs = [results[(r, m)] for r in common]
        preds = {r.review: r.data.preds for r in rs}
        negatives = [p for r in rs for p in r.data.preds if p.label != POSITIVE]
        positives = [p for r in rs for p in r.data.preds if p.label == POSITIVE]
        records = sum(len(r.data.preds) for r in rs)
        answered = sum(sum(p.answered for p in r.data.preds) for r in rs)
        tokens = sum(r.output_tokens * sum(p.answered for p in r.data.preds) for r in rs)
        totals.append(
            ModelTotal(
                model=m,
                reviews=len(rs),
                records=records,
                recall=pooled_recall(preds),
                recall_alone=proportion(sum(p.decision == POSITIVE for p in positives), len(positives)),
                screen_out=proportion(sum(p.decision == NEGATIVE for p in negatives), len(negatives)),
                cost=sum(r.cost for r in rs),
                output_tokens=tokens / answered if answered else math.nan,
                served_by=sum((r.served_by for r in rs), Counter()),
                excludes=sum(p.decision == NEGATIVE for r in rs for p in r.data.preds),
                low_confidence_excludes=sum(
                    p.decision == NEGATIVE and (p.confidence or 0) <= 3 for r in rs for p in r.data.preds
                ),
            )
        )

    pairs, cautious_pairs = [], []
    for a, b in combinations(models, 2):
        both = [r for r in reviews if (r, a) in results and (r, b) in results]
        per = [(r, paired(results[(r, a)].data.preds, results[(r, b)].data.preds, a, b)) for r in both]
        if per:
            pairs.append((pool([p for _, p in per]), per))
            preds = [(results[(r, a)].data.preds, results[(r, b)].data.preds) for r in both]
            cautious_pairs.append(pool([paired(pa, pb, a, b, keep=kept_cautious) for pa, pb in preds]))

    flips: dict[str, tuple[Stability, list[str]]] = {}
    for m in models:
        covered, runs_by_index = [], {}
        for r in reviews:
            reruns = stab.get((r, m), [])
            if not reruns or (r, m) not in results:
                continue
            covered.append(r)
            subset = {p.id for p in reruns[0]}
            first = [p for p in results[(r, m)].data.preds if p.id in subset]
            for i, run in enumerate([first, *reruns]):
                runs_by_index.setdefault(i, []).extend(_prefixed(r, run))
        if covered and len(runs_by_index) >= 2:
            ks = {len(stab[(r, m)]) for r in covered}
            if len(ks) > 1:
                notes.append(
                    f"{model_label(m)}: reviews have different numbers of stability reruns, so the flip "
                    "rates count only the records every rerun scored."
                )
            flips[m] = (stability([runs_by_index[i] for i in sorted(runs_by_index)]), covered)

    misses = {key: missed_includes(res.data.preds) for key, res in results.items()}
    codes: list[Code] = []
    cov = None
    tallies: dict[str, Counter] = {}
    criteria_tallies: dict[str, Counter] = {}
    examples: dict[str, list[FailureExample]] = {}
    if codes_path is not None:
        codes = [c for c in load_codes(codes_path) if (c.review, c.model) in results]
        cov = coverage(codes, misses)
        tallies = tally(codes)
        for c in codes:
            criteria_tallies.setdefault(c.model, Counter())[c.criterion] += 1
        for failure in FAILURE_TYPES:
            examples[failure] = _examples(
                [c for c in codes if c.failure == failure], misses, results, EXAMPLES_PER_TYPE
            )

    second = None
    if second_pass_path is not None:
        if not codes:
            raise ValueError("a second pass needs the codes it is compared with (--codes)")
        second = agreement(codes, load_second_pass(second_pass_path))

    return Comparison(
        models=models,
        reviews=reviews,
        common=common,
        results=results,
        totals=totals,
        pairs=pairs,
        cautious_pairs=cautious_pairs,
        stability=flips,
        codes=codes,
        coverage=cov,
        tallies=tallies,
        criteria_tallies=criteria_tallies,
        examples=examples,
        misses=misses,
        redacted=redact,
        second_pass=second,
        notes=notes,
        generated=datetime.now().astimezone().isoformat(timespec="seconds"),
    )


# ---------------------------------------------------------------- the chart

SERIES = ("var(--series-1)", "var(--series-2)", "var(--series-3)")


def cost_recall_svg(c: Comparison) -> Markup:
    """Small multiples, one panel per review plus "all reviews": cost per 1,000 records
    (log scale) across, includes kept (unsure checked) up, with 95% intervals."""
    panels: list[tuple[str, list[tuple[str, float, Estimate]]]] = [
        (
            "All reviews" if c.common == c.reviews else "Reviews all models ran",
            [(t.model, t.cost_per_1000, t.recall) for t in c.totals],
        )
    ]
    for r in c.reviews:
        pts = [(m, res.cost_per_1000, res.sole.recall) for m in c.models if (res := c.result(r, m))]
        panels.append((r, pts))
    costs = [x for _, pts in panels for _, x, _ in pts if x and x > 0 and not math.isnan(x)]
    lo_cost = 10 ** math.floor(math.log10(min(costs))) if costs else 0.01
    hi_cost = 10 ** math.ceil(math.log10(max(costs))) if costs else 100
    if hi_cost <= lo_cost:
        hi_cost = lo_cost * 10
    lows = [e.low for _, pts in panels for _, _, e in pts if not math.isnan(e.low)]
    y_min = max(0.0, math.floor(min(lows, default=0.5) * 10) / 10)

    pw, ph, gap = 250, 190, 18
    left, top, bottom = 46, 26, 34
    cols = 3
    rows = math.ceil(len(panels) / cols)
    width = cols * (pw + gap) - gap + left
    height = rows * (ph + top + bottom)
    out = [
        f'<svg class="chart" viewBox="0 0 {width} {height}" role="img" '
        'aria-labelledby="cr-title cr-desc" xmlns="http://www.w3.org/2000/svg">',
        '<title id="cr-title">Cost against includes kept, per model and review</title>',
        '<desc id="cr-desc">For each review, each model is a dot: across is the cost per 1,000 records on a '
        "log scale, up is the share of the team's includes kept with unsure records checked, with its 95% "
        "interval. The table below gives the same numbers.</desc>",
    ]
    decades = []
    d = lo_cost
    while d <= hi_cost * 1.0001:
        decades.append(d)
        d *= 10

    def sx(x0: float, v: float) -> float:
        return (
            x0
            + 10
            + (pw - 20) * (math.log10(v) - math.log10(lo_cost)) / (math.log10(hi_cost) - math.log10(lo_cost))
        )

    def sy(y0: float, v: float) -> float:
        return y0 + ph - ph * (v - y_min) / (1 - y_min)

    for i, (name, pts) in enumerate(panels):
        x0 = left + (i % cols) * (pw + gap)
        y0 = top + (i // cols) * (ph + top + bottom)
        out.append(f'<text class="panel-title" x="{x0}" y="{y0 - 9}">{escape(name)}</text>')
        out.append(f'<rect class="panel" x="{x0}" y="{y0}" width="{pw}" height="{ph}"/>')
        for t in range(int(y_min * 10), 11):
            v = t / 10
            y = sy(y0, v)
            out.append(f'<line class="grid" x1="{x0}" x2="{x0 + pw}" y1="{y:.1f}" y2="{y:.1f}"/>')
            if i % cols == 0 and t % 1 == 0:
                out.append(
                    f'<text class="axis" x="{x0 - 6}" y="{y + 4:.1f}" text-anchor="end">{t * 10}%</text>'
                )
        y95 = sy(y0, 0.95)
        out.append(f'<line class="bar-line" x1="{x0}" x2="{x0 + pw}" y1="{y95:.1f}" y2="{y95:.1f}"/>')
        for dv in decades:
            x = sx(x0, dv)
            out.append(f'<line class="grid" x1="{x:.1f}" x2="{x:.1f}" y1="{y0}" y2="{y0 + ph}"/>')
            label = f"${dv:g}" if dv >= 1 else f"${dv:.2f}".rstrip("0").rstrip(".")
            out.append(
                f'<text class="axis" x="{x:.1f}" y="{y0 + ph + 15}" text-anchor="middle">{label}</text>'
            )
        for m, cost, e in pts:
            if not cost or math.isnan(cost) or math.isnan(e.value):
                continue
            k = c.models.index(m)
            x = sx(x0, cost)
            colour = SERIES[k % len(SERIES)]
            tip = (
                f"{model_label(m)}, {name}: kept {e.successes} of {e.total} includes ({e.value:.0%}; "
                f"95% CI {e.low:.0%}–{e.high:.0%}); ${cost:.2f} per 1,000 records"
            )
            out.append(f'<g class="mark"><title>{escape(tip)}</title>')
            out.append(
                f'<line class="ci" style="stroke:{colour}" x1="{x:.1f}" x2="{x:.1f}" '
                f'y1="{sy(y0, e.low):.1f}" y2="{sy(y0, e.high):.1f}"/>'
            )
            out.append(
                f'<circle class="dot" style="fill:{colour}" cx="{x:.1f}" cy="{sy(y0, e.value):.1f}" r="5"/>'
            )
            out.append(f'<circle class="hit" cx="{x:.1f}" cy="{sy(y0, e.value):.1f}" r="12"/></g>')
    out.append(
        f'<text class="axis" x="{left + (width - left) / 2:.0f}" y="{height - 4}" text-anchor="middle">'
        "Cost per 1,000 records (log scale)</text>"
    )
    out.append("</svg>")
    return Markup("".join(out))


# ---------------------------------------------------------------- rendering


def _p_value(p: float) -> str:
    if math.isnan(p):
        return "n/a"
    if p < 0.001:
        return "p < 0.001"
    return f"p = {p:.3f}" if p < 0.01 else f"p = {p:.2f}"


def _points(diff: tuple[float, float, float]) -> str:
    """A paired difference in percentage points: ``"+1.6 points (95% CI −1.0 to +4.2)"``."""
    d, lo, hi = (f"{x * 100:+.1f}".replace("-", "−") for x in diff)
    return f"{d} points (95% CI {lo} to {hi})"


def render_comparison(c: Comparison) -> str:
    env = _environment()
    env.filters.update(
        p_value=_p_value,
        model=model_label,
        points=_points,
        near=lambda e, bar: estimate_text(e, _digits_near(e, bar)),
    )
    template = env.get_template("compare.html.j2")
    return template.render(
        c=c,
        chart=cost_recall_svg(c),
        failure_types=FAILURE_TYPES,
        criteria=CRITERIA,
        check=check_summary(c.codes) if c.codes else None,
        clustering={m: clustering(s) for m, (s, _) in c.stability.items()},
        kept=kept,
        mode_labels=MODE_LABELS,
        SOLE=SOLE,
        CAUTIOUS=CAUTIOUS,
        prices_source=PRICES_SOURCE,
        fieldcheck_version=__version__,
    )


def write_comparison(
    folders: list[str | Path],
    out: str | Path,
    codes_path: str | Path | None = None,
    redact: bool | None = None,
    second_pass_path: str | Path | None = None,
) -> tuple[Path, Comparison]:
    c = build_comparison(folders, codes_path=codes_path, redact=redact, second_pass_path=second_pass_path)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_comparison(c), encoding="utf-8")
    return out, c
