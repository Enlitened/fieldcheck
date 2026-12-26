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
import functools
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
    ConfidenceRow,
    DisagreementGroup,
    FinalIncludes,
    HumanBaseline,
    Prediction,
    Scenario,
    ThresholdRow,
    best_wss95,
    disagreements,
    evidence,
    exclude_calibration,
    fallback_answers,
    final_includes,
    human_baseline,
    score_scenario,
    split_title,
    threshold_rows,
    unanswered,
    wss95,
)
from fieldcheck.config import RunConfig
from fieldcheck.items import load_items, normalise_label
from fieldcheck.metrics import POSITIVE, Estimate
from fieldcheck.pricing import PRICES_SOURCE
from fieldcheck.runner import config_from_meta, resolve_paths
from fieldcheck.splits import stratified_split
from fieldcheck.verdict import (
    CAUTIOUS,
    MODE_DESCRIPTIONS,
    MODE_LABELS,
    SOLE,
    Baseline,
    Evidence,
    Policy,
    Verdict,
    _digits_near,
    decide,
    estimate_text,
    pct,
    pct_bar,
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
    wss_worst: float
    best_wss: float
    sweep: list[ThresholdRow]
    calibration: list[ConfidenceRow]
    finals: FinalIncludes | None
    evidence: Evidence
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
    redacted: bool = False
    test_positives: int | None = None
    topic: str = ""
    run_display: str = ""  # how to name the run folder in "rebuild with"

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


def _display_path(path: Path) -> str:
    """The folder relative to where the command ran, or from the home folder if outside it."""
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(Path.cwd().resolve()))
    except ValueError:
        return shorten_path(str(resolved))


def review_topic(prompt: str) -> str:
    """The review topic from the prompt's "Review topic:" line, or ""."""
    for line in prompt.splitlines():
        if line.startswith("Review topic:"):
            topic = line.removeprefix("Review topic:").strip()
            return "" if topic == "(not given)" else topic
    return ""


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
        wide = ", which is why the confidence intervals are wide" if positives < policy.min_positives else ""
        out.append(
            Limitation(
                "Sample size",
                f"{positives} records your team included were scored. Each one Claude misses moves "
                f"recall by about {step:.2g} percentage points{wide}. Showing "
                f"{pct_bar(policy.recall_target)} recall takes at least "
                f"{positives_needed(policy.recall_target)} includes with none missed.",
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
            "A person's check is counted as perfect",
            "Records Claude marks unsure, or doesn't answer, count as kept because a person reads them. "
            "That assumes the person gets those hard records right. In practice some will be missed.",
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
        untested.append(
            "How often two of your own screeners disagree, and whether Claude misses the same studies "
            "your screeners do: there are no second-rater labels. A second screener only helps by "
            "catching different studies."
        )
    out.append(Limitation("What wasn't tested", "This run says nothing about:", points=tuple(untested)))
    return out


def recall_strip_svg(rows: list[tuple[str, Estimate]], policy: Policy) -> Markup:
    """A small chart: each recall estimate as a point with its 95% interval, on a 0–100%
    scale, against the recall target and the second-screener bar."""
    width, left, right = 720, 175, 610
    top, row_h = 48, 38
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
    second, target = policy.second_screener_recall, policy.recall_target
    if second == target:
        bars = [(target, f"Your target {pct_bar(target)} (also the second-screener bar)", "end", top - 18)]
    else:
        close = target - second < 0.25  # labels would collide: put them on two lines
        bars = [
            (second, f"Second screener {pct_bar(second)}", "end", top - 32 if close else top - 18),
            (
                target,
                f"Your target {pct_bar(target)}",
                "start",
                top - 18,
            ),  # room to its right: x ≤ 620 of 720
        ]
    for value, text, anchor, y in bars:
        dx = -4 if anchor == "end" else 4
        out.append(
            f'<line class="bar-line" x1="{x(value):.1f}" x2="{x(value):.1f}" y1="{y + 4}" '
            f'y2="{height - 20}"/>'
        )
        out.append(
            f'<text class="bar-label" x="{x(value) + dx:.1f}" y="{y}" '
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
        # Values sit in their own column right of the scale, so they never cross a bar line.
        out.append(
            f'<text class="value" x="{width - 8}" y="{cy + 4:.1f}" text-anchor="end">{pct(e.value)}</text>'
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
    redact: bool | None = None,
) -> ReportData:
    """Read a run folder and compute everything the report shows.

    ``recall_target`` defaults to the run config's ``recall_target`` (normally 95%).
    ``second_screener_recall`` defaults to 87%, or to the recall target if that is lower.
    ``redact`` leaves out abstracts, Claude's reasons and error details, for a copy to share;
    it defaults to on for a copy made with ``fieldcheck export``.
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
    cfg = resolve_paths(config_from_meta(meta), run_path)
    if redact is None:
        redact = bool(meta.get("exported"))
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
    final: dict[str, str | None] = {}
    file_items = None
    test_positives = None
    if cfg.items.exists() and hashlib.sha256(cfg.items.read_bytes()).hexdigest() != meta.get("items_sha256"):
        notes.append(
            f"The items file ({shorten_path(str(cfg.items))}) has changed since this run, so nothing is "
            "taken from it: no record titles, second-rater or full-text labels, or test-split size."
        )
    elif cfg.items.exists():
        loaded = load_items(cfg.items)
        file_items = len(loaded.items)
        _, test = stratified_split(loaded.items, cfg.dev_fraction, cfg.split_seed)
        test_positives = sum(1 for i in test if i.label == POSITIVE)
        for item in loaded.items:
            title, abstract = split_title(item.text)
            if redact:
                # Keep a title only when the record has one; otherwise the first line is record text.
                has_title = item.text.lstrip().lower().startswith("title:")
                title, abstract = (title if has_title else ""), ""
            texts[item.id] = (title, abstract)
            rater2[item.id] = item.label_rater2
            final[item.id] = normalise_label(item.meta.get("label_fulltext", "") or "")
    else:
        notes.append(
            f"The items file ({shorten_path(str(cfg.items))}) wasn't found, so record titles aren't shown."
        )

    routed = score_scenario(preds, route_to_human=True)
    alone = score_scenario(preds, route_to_human=False)
    sweep = threshold_rows(preds)
    baseline = human_baseline(preds, rater2)
    ev = evidence(
        preds,
        cfg.split,
        test_positives=test_positives,
        limited=cfg.limit is not None,
        dev_overlap=meta.get("dev_overlap", 0),
        baseline=Baseline(baseline.rater2_recall, baseline.union_recall) if baseline else None,
        test_reused=meta.get("test_reused", 0),
    )
    no_answer = [p for p in preds if not p.answered]
    config_display = {k: shorten_path(v) if isinstance(v, str) else v for k, v in cfg.to_dict().items()}
    prompt_file = run_path / "prompt.txt"
    prompt = prompt_file.read_text(encoding="utf-8") if prompt_file.exists() else "(prompt.txt not found)"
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
        wss_worst=wss95(preds, ties="worst"),
        best_wss=best_wss95(preds),
        sweep=sweep,
        calibration=exclude_calibration(preds),
        finals=final_includes(preds, final),
        evidence=ev,
        baseline=baseline,
        verdict=decide(ev, policy),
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
        prompt=prompt,
        file_items=file_items,
        notes=notes,
        generated=datetime.now().astimezone().isoformat(timespec="seconds"),
        redacted=redact,
        test_positives=test_positives,
        topic=review_topic(prompt),
        run_display=_display_path(run_path),
    )


# ---------------------------------------------------------------- rendering


def _money(x: float) -> str:
    if x is None or math.isnan(x):
        return "n/a"
    if 0 < x < 0.005:
        return "under $0.01"
    return f"${x:,.2f}"


@functools.cache  # so each template is compiled once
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
        pct_bar=pct_bar,
        money=_money,
    )
    return env


def render(data: ReportData) -> str:
    template = _environment().get_template("report.html.j2")
    ev = data.evidence
    strip = recall_strip_svg(
        [
            ("Sole or second screener", ev.option(SOLE).recall),
            ("Cautious filter", ev.option(CAUTIOUS).recall),
            ("Unsure not checked", ev.recall_alone),
        ],
        data.policy,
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
    )


def write_report(run_path: str | Path, out: str | Path | None = None, **options) -> tuple[Path, ReportData]:
    """Build the report and write it (by default into the run folder). ``options`` go to ``build``."""
    data = build(run_path, **options)
    out = Path(out) if out else Path(run_path) / REPORT_NAME
    out.parent.mkdir(parents=True, exist_ok=True)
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


# ---------------------------------------------------------------- results across runs

TABLE_COLUMNS = (
    "Review",
    "Split",
    "Model",
    "Prompt",
    "Records",
    "Includes",
    "Kept: includes + unsures",
    "Kept: includes only",
    "Excludes ruled out",
    "Cautious filter kept",
    "Verdict",
    "Cost",
)


def _kept(e: Estimate, bar: float | None = None) -> str:
    d = _digits_near(e, bar)  # so "low end 95%" never sits beside a verdict that missed 95%
    return f"{e.successes}/{e.total} ({pct(e.value, d)}; low end {pct(e.low, d)})"


def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def table_row(data: ReportData) -> dict[str, str]:
    """One run's headline results, for a table across runs."""
    sole, cautious = data.evidence.option(SOLE), data.evidence.option(CAUTIOUS)
    return {
        "Review": data.cfg.name,
        "Split": data.cfg.split,
        "Model": data.model_label,
        "Prompt": data.cfg.prompt_version,
        "Records": f"{len(data.preds):,}",
        "Includes": str(data.positives),
        "Kept: includes + unsures": _kept(sole.recall, data.policy.recall_target),
        "Kept: includes only": _kept(data.evidence.recall_alone),
        "Excludes ruled out": pct(sole.screen_out),
        "Cautious filter kept": _kept(cautious.recall, data.policy.recall_target),
        "Verdict": data.verdict.label + (" (provisional)" if data.verdict.is_provisional else ""),
        "Cost": _money(data.summary.get("cost_usd", math.nan)),
    }


def markdown_table(rows: list[dict[str, str]]) -> str:
    lines = ["| " + " | ".join(TABLE_COLUMNS) + " |", "|" + "---|" * len(TABLE_COLUMNS)]
    for row in rows:
        lines.append("| " + " | ".join(_cell(row[c]) for c in TABLE_COLUMNS) + " |")
    return "\n".join(lines)
