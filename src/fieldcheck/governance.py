"""The facts a governance form needs about one run, read from its folder.

``fieldcheck governance RUN_FOLDER`` prints these as Markdown, ready to paste into
section 7 of ``docs/GOVERNANCE.md``. Everything here is offline and pure: it reads
``config.json``, ``summary.json`` and ``batches.json`` and calls nothing. Given a
``config.yaml`` instead, the CLI uses ``planned_facts`` to describe a run before it happens.

The statements about Anthropic's handling of data were checked against Anthropic's
documentation on ``CHECKED``. They change: check the linked pages again before you rely
on them.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

CHECKED = "2026-12-01"
RETENTION_URL = "https://platform.claude.com/docs/en/manage-claude/api-and-data-retention"
RESIDENCY_URL = "https://platform.claude.com/docs/en/manage-claude/data-residency"
BATCH_RETENTION_URL = "https://platform.claude.com/docs/en/build-with-claude/batch-processing#data-retention"
BATCH_RETENTION_DAYS = 29
# The same as runner.ESTIMATE_SAMPLE (a test checks): records sent to the token counter first.
PREFLIGHT_SAMPLE = 20
# The same as runner.FALLBACK_MODELS (a test checks): in sync mode, another model may answer
# a request these decline. Kept here so this module needs no API client.
FALLBACK_MODELS = frozenset({"claude-opus-5-5", "claude-sonnet-5-5"})

NEVER_SENT = (
    "record ids",
    "your team's labels (label, label_rater2, label_fulltext)",
    "every other column in items.csv",
    "file names and folder paths",
    "the run's results, predictions and report",
)


@dataclass(frozen=True)
class RunFacts:
    run: str
    name: str
    created: str
    model: str
    effort: str
    mode: str
    split: str
    endpoint: str
    inference_geo: str | None
    records_planned: int
    records_sent: int | None  # None: the run hasn't been finalised
    records_counted: int  # sent once more, before the run, for the free token count
    fields_sent: tuple[str, ...]
    prompt_version: str
    prompt_sha256: str
    items_sha256: str
    batch_ids: tuple[str, ...]
    batches_known: bool  # False: no batches.json (an exported copy, or a sync run)
    answered_by_other_model: int
    cost_usd: float | None
    exported: bool
    planned: bool = False  # made from config.yaml before any run: nothing has been sent


def planned_facts(
    cfg: dict, prompt_version: str, prompt_sha: str, items_sha: str, planned: int, endpoint: str
) -> RunFacts:
    """Facts for a run that hasn't happened yet, from its config, so the paperwork can come first."""
    return RunFacts(
        run="not run yet",
        name=cfg["name"],
        created="not run yet",
        model=cfg["model"],
        effort=cfg.get("effort", "unknown"),
        mode=cfg.get("mode", "batch"),
        split=cfg.get("split", "unknown"),
        endpoint=endpoint,
        inference_geo=cfg.get("inference_geo"),
        records_planned=planned,
        records_sent=None,
        records_counted=min(PREFLIGHT_SAMPLE, planned),
        fields_sent=("text",),
        prompt_version=prompt_version,
        prompt_sha256=prompt_sha,
        items_sha256=items_sha,
        batch_ids=(),
        batches_known=False,
        answered_by_other_model=0,
        cost_usd=None,
        exported=False,
        planned=True,
    )


def run_facts(run: str, meta: dict, summary: dict | None, batches: list | None, planned: int) -> RunFacts:
    """Collect the facts from a run folder's files, already parsed."""
    cfg = meta["config"]
    left = (summary or {}).get("what_left_this_machine", {})
    return RunFacts(
        run=run,
        name=cfg["name"],
        created=meta.get("created", "unknown"),
        model=cfg["model"],
        effort=cfg.get("effort", "unknown"),
        mode=cfg.get("mode", "batch"),
        split=cfg.get("split", "unknown"),
        endpoint=meta["endpoint"],
        inference_geo=cfg.get("inference_geo"),
        records_planned=planned,
        records_sent=left.get("records_sent") if summary else None,
        records_counted=meta.get("preflight_records", 0),
        fields_sent=tuple(left.get("fields_sent", ["text"])),
        prompt_version=meta.get("prompt_version") or cfg.get("prompt_version", "unknown"),
        prompt_sha256=meta.get("prompt_sha256", ""),
        items_sha256=meta.get("items_sha256", ""),
        batch_ids=tuple(b["id"] for b in batches or [] if b.get("id")),
        batches_known=batches is not None,
        answered_by_other_model=(summary or {}).get("served_by_other_model", 0),
        cost_usd=(summary or {}).get("cost_usd"),
        exported=bool(meta.get("exported")),
    )


def load_facts(path: str | Path) -> RunFacts:
    """Read a run folder (or an exported copy) and collect its facts."""
    path = Path(path)
    config = path / "config.json"
    if not config.exists():
        raise ValueError(f"{path} is not a fieldcheck run folder (no config.json)")

    def read(name: str):
        p = path / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    plan = read("plan.json") or []
    return run_facts(path.name, read("config.json"), read("summary.json"), read("batches.json"), len(plan))


def region_text(geo: str | None, planned: bool = False) -> str:
    if geo == "us":
        return (
            f"US only (`inference_geo: us`). Inference {'will run' if planned else 'ran'} only on US-based "
            "infrastructure, at 1.1 times the price."
        )
    if geo == "global":
        return (
            "Any available region (`inference_geo: global`). Anthropic says it may route traffic to "
            "select countries in the US, Europe, Asia and Australia."
        )
    return (
        f"Not set by fieldcheck, so your workspace's default {'will apply' if planned else 'applied'}. "
        "Unless an admin set it to `us`, that "
        "is `global`: inference may run in any available region. Check the workspace's data residency "
        "settings in the Claude Console."
    )


def mode_text(f: RunFacts) -> list[str]:
    if f.mode == "batch":
        return [
            f"Sent through **Message Batches**. Anthropic keeps each batch's requests and results for up to "
            f"{BATCH_RETENTION_DAYS} days after the batch was created, so you can download them, unless you "
            f"delete the batch sooner. Batches are **not** covered by a zero data retention agreement "
            f"([source]({BATCH_RETENTION_URL})).",
            "Anyone with an API key for the same workspace can list these batches and download their "
            "results until they are deleted or expire.",
        ]
    lines = [
        "Sent as **direct Messages API calls** (`mode: sync`). These are covered by a zero data "
        "retention agreement, if your organisation has one.",
    ]
    if f.model in FALLBACK_MODELS:
        lines.append(
            "fieldcheck turns on Anthropic's server-side fallback for this model in sync mode: if the model "
            "declines a request, another Claude model may answer it. The count below says how often."
        )
    return lines


def _count(n: int | None) -> str:
    return "not recorded (the run hasn't finished)" if n is None else f"{n:,}"


def _planned_rows(f: RunFacts) -> list[tuple[str, str]]:
    return [
        ("Status", "**Planned. Nothing has been sent yet.** Made from the run's config.yaml."),
        ("Review name", f.name),
        ("Will be sent to", f.endpoint),
        ("Model", f"{f.model}, effort {f.effort}"),
        ("Records the run will send", f"{f.records_planned:,} ({f.split} split)"),
        (
            "Sent first, after asking",
            f"the text of {f.records_counted:,} of those records, for the free token count",
        ),
        ("Fields sent per record", ", ".join(f.fields_sent) + ", with the instructions and your criteria"),
        ("Never sent", "; ".join(NEVER_SENT)),
        ("Processing region", region_text(f.inference_geo, planned=True)),
        ("How it will be sent", "Message Batches" if f.mode == "batch" else "Direct Messages API calls"),
        ("Prompt", f"{f.prompt_version}, SHA-256 `{f.prompt_sha256[:16]}…`"),
        ("Items file", f"SHA-256 `{f.items_sha256[:16]}…`"),
    ]


def render_markdown(f: RunFacts) -> str:
    """The run's facts as Markdown, for section 7 of docs/GOVERNANCE.md."""
    rows = (
        _planned_rows(f)
        if f.planned
        else [
            ("Run", f"`{f.run}`" + (" (an exported copy)" if f.exported else "")),
            ("Review name", f.name),
            ("Started", f.created),
            ("Sent to", f.endpoint),
            ("Model", f"{f.model}, effort {f.effort}"),
            ("Records in the run", f"{f.records_planned:,} ({f.split} split)"),
            ("Records sent", _count(f.records_sent)),
            (
                "Sent once more before the run",
                f"{f.records_counted:,} records' text, for the free token count",
            ),
            (
                "Fields sent per record",
                ", ".join(f.fields_sent) + ", with the instructions and your criteria",
            ),
            ("Never sent", "; ".join(NEVER_SENT)),
            ("Processing region", region_text(f.inference_geo)),
            ("How it was sent", "Message Batches" if f.mode == "batch" else "Direct Messages API calls"),
            ("Answered by another model", f"{f.answered_by_other_model:,}"),
            ("Prompt", f"{f.prompt_version}, SHA-256 `{f.prompt_sha256[:16]}…`"),
            ("Items file", f"SHA-256 `{f.items_sha256[:16]}…`"),
        ]
    )
    if f.cost_usd is not None:
        rows.append(("Cost (estimated)", f"${f.cost_usd:,.2f}"))
    out = [
        f"### {'Planned run' if f.planned else 'Run'} facts: {f.name}",
        "",
        "| | |",
        "|---|---|",
        *(f"| {k} | {v} |" for k, v in rows),
        "",
        *(f"- {line}" for line in mode_text(f)),
        '- Anthropic\'s own data store ("workspace geo") is in the US for every workspace today, '
        "whatever the processing region.",
    ]
    out += ["", "**To delete what Anthropic holds for this run:**", ""]
    if f.planned:
        out.append(
            "Nothing has been sent yet. After the run, run `fieldcheck governance` again on the run folder: "
            "it lists what was sent and the commands to delete it."
        )
    elif f.mode == "batch" and f.batch_ids:
        out += [
            "Delete each batch with the same credentials the run used (cancel it first, with "
            "`ant messages:batches cancel`, if it is still running):",
            "",
            "```sh",
            *(f"ant messages:batches delete --message-batch-id {b}" for b in f.batch_ids),
            "```",
        ]
    elif f.mode == "batch" and not f.batches_known:
        out.append(
            "This folder has no `batches.json`, so the batch ids aren't here (an exported copy leaves "
            f"them out). Use the original run folder, or list the workspace's batches. Anthropic keeps a "
            f"batch's data for up to {BATCH_RETENTION_DAYS} days after creation either way."
        )
    elif f.mode == "batch":
        out.append("No batch was submitted.")
    else:
        out.append(
            "There is nothing to delete through the API: direct calls aren't stored as batches. Other "
            "retention follows your organisation's terms (see GOVERNANCE.md section 3)."
        )
    if not f.planned:
        out += ["", "Delete the local copies too: the run folder, any report.html and any exported copies."]
    out += [
        "",
        f"*Generated by `fieldcheck governance` from the {'config file' if f.planned else 'run folder'}. "
        "Statements about Anthropic were checked "
        f"against [its retention]({RETENTION_URL}) and [data residency]({RESIDENCY_URL}) pages on {CHECKED}; "
        "check them again before you rely on them.*",
        "",
    ]
    return "\n".join(out)
