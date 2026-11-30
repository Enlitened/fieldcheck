"""``fieldcheck report RUN_FOLDER``: one self-contained HTML report for a run.

The report is written for a program lead, not an ML engineer: the verdict comes first,
every number has a plain-language gloss, and the limitations are always shown.

All statistics come from ``assess`` and ``verdict`` (pure, tested functions). This
module only reads the run folder, puts those results together and renders the
template. The HTML makes no external requests: styles and the one chart are inline,
so it works offline and prints cleanly.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from jinja2 import Environment, PackageLoader, StrictUndefined, select_autoescape
from markupsafe import Markup, escape

from fieldcheck import __version__
from fieldcheck.assess import (
    DisagreementGroup,
    HumanBaseline,
    Prediction,
    Scenario,
    ThresholdRow,
    disagreements,
    fallback_answers,
    human_baseline,
    lightest_threshold,
    score_scenario,
    split_title,
    threshold_rows,
    unanswered,
    wss95,
)
from fieldcheck.config import RunConfig
from fieldcheck.items import load_items
from fieldcheck.metrics import POSITIVE, Estimate
from fieldcheck.pricing import PRICES_SOURCE
from fieldcheck.verdict import (
    MODE_DESCRIPTIONS,
    MODE_LABELS,
    Evidence,
    Policy,
    Verdict,
    decide,
    estimate_text,
    kappa_words,
    pct,
    positives_needed,
)

REPORT_NAME = "report.html"
EXAMPLES_PER_GROUP = 12

STATUS_WORDS = {
    "refused": "Refused (Claude declined to answer)",
    "truncated": "Cut off (the answer ran past the length limit)",
    "invalid_output": "Unreadable (the answer didn't fit the format)",
    "rejected": "Rejected by the API (the request was invalid)",
    "errored": "Errored (a server or connection error)",
    "expired": "Expired (the batch ended before this request ran)",
    "canceled": "Cancelled",
    "missing": "No result recorded",
}


@dataclass(frozen=True)
class Limitation:
    title: str
    body: str
    loud: bool = False
    points: tuple[str, ...] = ()


@dataclass
class ReportData:
    run_name: str
    cfg: RunConfig
    meta: dict
    summary: dict
    model_label: str
    policy: Policy
    preds: list[Prediction]
    routed: Scenario
    alone: Scenario
    wss: float
    sweep: list[ThresholdRow]
    lightest: ThresholdRow | None
    baseline: HumanBaseline | None
    verdict: Verdict
    groups: list[DisagreementGroup]
    texts: dict[str, tuple[str, str]]
    unanswered: Counter
    unanswered_items: list[Prediction]
    fallbacks: list[Prediction]
    limitations: list[Limitation]
    config_display: dict
    prompt: str
    file_items: int | None
    notes: list[str] = field(default_factory=list)
    generated: str = ""

    @property
    def positives(self) -> int:
        return self.routed.positives

    @property
    def small_sample(self) -> bool:
        return self.positives < self.policy.min_positives

    @property
    def needed(self) -> int:
        return positives_needed(self.policy.recall_target)


# ---------------------------------------------------------------- pure helpers


def model_label(model_id: str) -> str:
    """``claude-haiku-5-5 -> "Claude Haiku 5.5"``."""
    parts = model_id.split("-")
    if len(parts) >= 3 and parts[0] == "claude":
        version = ".".join(p for p in parts[2:] if p.isdigit() and len(p) < 4)
        return f"Claude {parts[1].capitalize()} {version}".strip()
    return model_id


def shorten_path(value: str, home: str | None = None) -> str:
    """Show paths relative to the home folder, so a shared report doesn't carry a user name."""
    home = home if home is not None else str(Path.home())
    if home and value.startswith(home):
        return "~" + value[len(home) :]
    return value


def limitations(
    *,
    split: str,
    positives: int,
    policy: Policy,
    has_baseline: bool,
    model: str,
    effort: str,
    prompt_version: str,
) -> list[Limitation]:
    """The limitations section. Always present, whatever the results."""
    out = []
    if split == "test":
        out.append(
            Limitation(
                "This is the test split",
                "Score the test split once, after the prompt is final. If the prompt or criteria "
                "change after this run, this result no longer counts as a clean test.",
            )
        )
    else:
        title = "This run mixes the dev and test splits" if split == "all" else f"This is the {split} split"
        out.append(
            Limitation(
                f"{title}, not the final score",
                "The dev split is for trying out and improving the prompt. Results on data used for "
                "tuning look better than they will on new records. Freeze the prompt, then run the test "
                "split on its own, once: that is the score to quote.",
                loud=True,
            )
        )
    if positives:
        step = 100 / positives
        out.append(
            Limitation(
                "Sample size",
                f"{positives} records your team included were scored. Each one Claude misses moves "
                f"recall by about {step:.0f} percentage points, which is why the confidence intervals "
                f"are wide. Showing {pct(policy.recall_target)} recall with confidence takes at least "
                f"{positives_needed(policy.recall_target)} includes, with none missed.",
                loud=positives < policy.min_positives,
            )
        )
    out.append(
        Limitation(
            "Claude may have seen these records before",
            "If these records, or the review they come from, are public, they may be in Claude's "
            "training data. That can make results look better than they would be on new work, and "
            "fieldcheck can't rule it out from this run. The fair check is a set of records published "
            "after the model's training cutoff.",
        )
    )
    out.append(
        Limitation(
            "Results may not carry over",
            "These results hold for records like these, judged against these criteria. A different "
            "topic, database, language or wording of the criteria can give different results. Check "
            "again before relying on Claude for a different review.",
        )
    )
    out.append(
        Limitation(
            "Your labels are not perfect either",
            "The comparison treats your team's labels as correct. Some disagreements will be mistakes "
            "or judgement calls in the labels, not errors by Claude, so read the disagreements in "
            "this report before concluding either way.",
        )
    )
    untested = [
        f"Other models: only {model_label(model)} at {effort} effort was run.",
        "Repeat runs: Claude can give a different answer to the same record, and this run doesn't "
        "measure how often.",
        f"Other wordings of the prompt or criteria: only prompt version {prompt_version} was used.",
        "Full-text screening: this is the title and abstract stage only.",
    ]
    if not has_baseline:
        untested.append("How often two of your own screeners disagree: there are no second-rater labels.")
    out.append(Limitation("What wasn't tested", "This run says nothing about:", points=tuple(untested)))
    return out


def recall_strip_svg(rows: list[tuple[str, Estimate]], policy: Policy) -> Markup:
    """A small chart: each recall estimate as a point with its 95% interval, on a 0–100%
    scale, against the recall target and the second-screener bar."""
    width, left, right = 700, 150, 600
    top, row_h = 34, 38
    height = top + row_h * len(rows) + 22

    def x(v: float) -> float:
        return left + (right - left) * v

    out = [
        f'<svg class="strip" viewBox="0 0 {width} {height}" role="img" '
        'aria-labelledby="strip-title" xmlns="http://www.w3.org/2000/svg">',
        '<title id="strip-title">Recall with its 95% confidence interval, compared with the bars '
        "each way of working must clear</title>",
    ]
    for tick in (0, 0.25, 0.5, 0.75, 1):
        out.append(
            f'<line class="grid" x1="{x(tick):.1f}" x2="{x(tick):.1f}" y1="{top - 6}" y2="{height - 20}"/>'
        )
        out.append(
            f'<text class="axis" x="{x(tick):.1f}" y="{height - 6}" text-anchor="middle">{pct(tick)}</text>'
        )
    bars = [
        (policy.second_screener_recall, f"Second screener {pct(policy.second_screener_recall)}", "end"),
        (policy.recall_target, f"Your target {pct(policy.recall_target)}", "start"),
    ]
    for value, text, anchor in bars:
        dx = -4 if anchor == "end" else 4
        out.append(
            f'<line class="bar-line" x1="{x(value):.1f}" x2="{x(value):.1f}" y1="{top - 14}" '
            f'y2="{height - 20}"/>'
        )
        out.append(
            f'<text class="bar-label" x="{x(value) + dx:.1f}" y="{top - 18}" '
            f'text-anchor="{anchor}">{escape(text)}</text>'
        )
    for n, (label, e) in enumerate(rows):
        cy = top + row_h * n + row_h / 2
        out.append(f'<text class="row-label" x="0" y="{cy + 4:.1f}">{escape(label)}</text>')
        out.append(f'<line class="track" x1="{left}" x2="{right}" y1="{cy:.1f}" y2="{cy:.1f}"/>')
        if e.total == 0 or math.isnan(e.value):
            continue
        tip = escape(f"{label}: {estimate_text(e)}, {e.successes} of {e.total} includes kept")
        lo, hi = x(e.low), x(e.high)
        out.append(
            f'<g class="mark"><title>{tip}</title>'
            f'<rect class="ci" x="{lo:.1f}" y="{cy - 4:.1f}" width="{max(hi - lo, 2):.1f}" '
            'height="8" rx="4"/>'
            f'<circle class="point" cx="{x(e.value):.1f}" cy="{cy:.1f}" r="6"/></g>'
        )
        value_x = lo - 6
        anchor = "end"
        if value_x < left + 60:
            value_x, anchor = hi + 6, "start"
        out.append(
            f'<text class="value" x="{value_x:.1f}" y="{cy + 4:.1f}" text-anchor="{anchor}">'
            f"{pct(e.value)}</text>"
        )
    out.append("</svg>")
    return Markup("".join(out))


# ---------------------------------------------------------------- loading a run


def read_predictions(path: Path) -> list[Prediction]:
    with open(path, newline="", encoding="utf-8") as fh:
        return [Prediction.from_row(row) for row in csv.DictReader(fh)]


def build(
    run_path: str | Path,
    recall_target: float | None = None,
    second_screener_recall: float | None = None,
) -> ReportData:
    """Read a run folder and compute everything the report shows.

    ``recall_target`` defaults to the run config's ``recall_target`` (normally 95%).
    ``second_screener_recall`` defaults to 80%, or to the recall target if that is lower.
    """
    run_path = Path(run_path)
    files = {name: run_path / name for name in ("config.json", "summary.json", "predictions.csv")}
    missing = [n for n, p in files.items() if not p.exists()]
    if missing:
        raise ValueError(
            f"{run_path} is missing {', '.join(missing)}. Is it a finished fieldcheck run? "
            f"If its batch is still running, collect it with: fieldcheck run --resume {run_path}"
        )
    meta = json.loads(files["config.json"].read_text(encoding="utf-8"))
    summary = json.loads(files["summary.json"].read_text(encoding="utf-8"))
    cfg = RunConfig.from_dict(meta["config"])
    target = cfg.recall_target if recall_target is None else recall_target
    if second_screener_recall is None:
        second_screener_recall = min(Policy.second_screener_recall, target)
    policy = Policy(recall_target=target, second_screener_recall=second_screener_recall)
    preds = read_predictions(files["predictions.csv"])
    if not preds:
        raise ValueError(f"{run_path}/predictions.csv has no rows")

    notes: list[str] = []
    texts: dict[str, tuple[str, str]] = {}
    rater2: dict[str, str | None] = {}
    file_items = None
    if cfg.items.exists():
        if hashlib.sha256(cfg.items.read_bytes()).hexdigest() != meta.get("items_sha256"):
            notes.append(
                "The items file has changed since this run. The record text shown below may not match "
                "what Claude saw."
            )
        loaded = load_items(cfg.items)
        file_items = len(loaded.items)
        for item in loaded.items:
            texts[item.id] = split_title(item.text)
            rater2[item.id] = item.label_rater2
    else:
        notes.append(
            f"The items file ({shorten_path(str(cfg.items))}) wasn't found, so record text isn't shown."
        )

    routed = score_scenario(preds, route_to_human=True)
    alone = score_scenario(preds, route_to_human=False)
    sweep = threshold_rows(preds)
    baseline = human_baseline(preds, rater2)
    evidence = Evidence(
        recall=routed.recall,
        recall_alone=alone.recall,
        kappa_low=routed.kappa_ci[0],
        workload_reduction=routed.workload_reduction.value,
        split=cfg.split,
    )
    no_answer = [p for p in preds if not p.answered]
    config_display = {k: shorten_path(v) if isinstance(v, str) else v for k, v in cfg.to_dict().items()}
    prompt_file = run_path / "prompt.txt"
    return ReportData(
        run_name=run_path.name,
        cfg=cfg,
        meta=meta,
        summary=summary,
        model_label=model_label(cfg.model),
        policy=policy,
        preds=preds,
        routed=routed,
        alone=alone,
        wss=wss95(preds),
        sweep=sweep,
        lightest=lightest_threshold(sweep, policy.recall_target),
        baseline=baseline,
        verdict=decide(evidence, policy),
        groups=disagreements(preds),
        texts=texts,
        unanswered=unanswered(preds),
        unanswered_items=no_answer,
        fallbacks=fallback_answers(preds, cfg.model),
        limitations=limitations(
            split=cfg.split,
            positives=routed.positives,
            policy=policy,
            has_baseline=baseline is not None,
            model=cfg.model,
            effort=cfg.effort,
            prompt_version=meta.get("prompt_version", "unknown"),
        ),
        config_display=config_display,
        prompt=prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else "(prompt.txt not found)",
        file_items=file_items,
        notes=notes,
        generated=datetime.now().astimezone().isoformat(timespec="seconds"),
    )


# ---------------------------------------------------------------- rendering


def _money(x: float) -> str:
    if x is None or math.isnan(x):
        return "n/a"
    if 0 < x < 0.01:
        return f"${x:.4f}"
    return f"${x:,.2f}"


def _environment() -> Environment:
    env = Environment(
        loader=PackageLoader("fieldcheck", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters.update(
        pct=pct,
        est=estimate_text,
        kappa=lambda k: "n/a" if k is None or math.isnan(k) else f"{k:.2f}",
        kappa_words=kappa_words,
        money=_money,
    )
    return env


def render(data: ReportData) -> str:
    template = _environment().get_template("report.html.j2")
    strip = recall_strip_svg(
        [("Unsure sent to a person", data.routed.recall), ("Claude alone", data.alone.recall)], data.policy
    )
    return template.render(
        d=data,
        strip=strip,
        mode_labels=MODE_LABELS,
        mode_descriptions=MODE_DESCRIPTIONS,
        status_words=STATUS_WORDS,
        examples_per_group=EXAMPLES_PER_GROUP,
        prices_source=PRICES_SOURCE,
        fieldcheck_version=__version__,
        POSITIVE=POSITIVE,
    )


def write_report(run_path: str | Path, **bars) -> tuple[Path, ReportData]:
    """Build the report and write it into the run folder. ``bars`` go to ``build``."""
    data = build(run_path, **bars)
    out = Path(run_path) / REPORT_NAME
    out.write_text(render(data), encoding="utf-8")
    return out, data


def describe(data: ReportData, path: Path) -> str:
    """The verdict for the terminal."""
    v = data.verdict
    lines = [
        f"Verdict{' (provisional)' if v.is_provisional else ''}: {v.headline}",
        f"In one sentence: {v.one_line}",
    ]
    lines += [f"  {n}" for n in v.notes]
    lines += [f"warning: {p}" for p in v.provisional]
    lines.append(f"Report: {path}")
    return "\n".join(lines)
