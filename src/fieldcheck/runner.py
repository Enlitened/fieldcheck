"""Run Claude over one split of a dataset and keep every answer on disk.

A run is a folder under ``runs/``:

    config.json          the settings, versions and hashes, so the run can be reproduced
    prompt.txt           the exact system prompt
    request_example.json one complete request, for anyone checking what was sent
    plan.json            which items were sent, under which request id
    batches.json         Message Batch ids, so an interrupted run can be resumed
    responses.jsonl      every raw API result, appended as it arrives
    predictions.csv      one row per item: Claude's answer next to the human label
    summary.json         counts, tokens, cost and a first look at agreement

Requests carry an opaque id (``i00001``), never the item's own id, and only the
record's text: labels and metadata stay on this machine.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import shutil
import time
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import anthropic

from fieldcheck import __version__
from fieldcheck.assess import is_fallback
from fieldcheck.config import STABILITY_FRACTION, RunConfig, default_output_tokens
from fieldcheck.items import Item, load_items
from fieldcheck.metrics import (
    POSITIVE,
    UNSURE,
    confusion,
    proportion,
    resolve_unsure,
)
from fieldcheck.pricing import PRICES, PRICES_CHECKED, Usage, cost_usd
from fieldcheck.screening import (
    ScreeningAnswer,
    build_system_prompt,
    format_record,
    output_format,
    parse_answer,
    prompt_sha256,
)
from fieldcheck.splits import stratified_split

# Server-side refusal fallbacks re-run a declined request on another model. They are
# accepted on direct calls to these models, but not on Message Batches or on Haiku.
FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}
FALLBACK_BETA = "server-side-fallback-2026-07-01"
MIN_CACHEABLE_TOKENS = 512  # shorter prefixes are silently not cached on current models
ESTIMATE_SAMPLE = 20  # records whose text is sent to the token counter for the cost estimate

# Final outcomes are kept. Retryable ones are sent again by ``--resume``.
FINAL = {"ok", "refused", "truncated", "invalid_output", "rejected"}
RETRYABLE = {"errored", "canceled", "expired", "missing"}

Echo = Callable[[str], None]


@dataclass(frozen=True)
class PlannedItem:
    custom_id: str
    item_id: str
    split: str
    label: str


@dataclass
class Outcome:
    status: str
    answer: ScreeningAnswer | None = None
    usage: Usage = field(default_factory=Usage)
    served_by: str | None = None
    detail: str = ""


@dataclass
class CostEstimate:
    n_items: int
    prefix_tokens: int
    record_tokens: int
    output_tokens_per_item: int
    estimate_usd: float
    ceiling_usd: float

    @property
    def cacheable(self) -> bool:
        return self.prefix_tokens >= MIN_CACHEABLE_TOKENS


@dataclass
class Prepared:
    cfg: RunConfig
    system_prompt: str
    plan: list[PlannedItem]
    texts: dict[str, str]  # custom_id -> record text
    items_sha256: str


# ---------------------------------------------------------------- preparing a run


def _rank(seed: str, item_id: str) -> str:
    return hashlib.sha256(f"{seed}:{item_id}".encode()).hexdigest()


def select_items(cfg: RunConfig, items: list[Item]) -> list[tuple[Item, str]]:
    """The items this run sends, each tagged with its split, in file order.

    ``limit`` takes a deterministic pseudo-random subset, so a small trial run keeps
    roughly the dataset's mix of includes and excludes.
    """
    dev, test = stratified_split(items, cfg.dev_fraction, cfg.split_seed)
    tagged = {"dev": [(i, "dev") for i in dev], "test": [(i, "test") for i in test]}
    chosen = tagged["dev"] + tagged["test"] if cfg.split == "all" else tagged[cfg.split]
    if cfg.purpose == "stability":
        chosen = stability_subset(chosen, cfg.split_seed)
    if cfg.limit is not None and cfg.limit < len(chosen):
        # Salted differently from the split, which ranks by the same hash: otherwise a limited
        # ``split: all`` run would take only the lowest-ranked items, which are the dev split.
        salt = f"{cfg.split_seed}:limit"
        keep = {i.id for i, _ in sorted(chosen, key=lambda t: _rank(salt, t[0].id))[: cfg.limit]}
        chosen = [t for t in chosen if t[0].id in keep]
    order = {item.id: n for n, item in enumerate(items)}
    return sorted(chosen, key=lambda t: order[t[0].id])


def stability_subset(chosen: list[tuple[Item, str]], seed: str) -> list[tuple[Item, str]]:
    """A fixed ``STABILITY_FRACTION`` of each label group (at least one record per group).

    It depends only on the seed and the item ids, so every model and every rerun gets
    the same records.
    """
    salt = f"{seed}:stability"
    keep: set[str] = set()
    for label in sorted({i.label for i, _ in chosen}):
        group = sorted((i.id for i, _ in chosen if i.label == label), key=lambda x: _rank(salt, x))
        keep |= set(group[: max(1, round(STABILITY_FRACTION * len(group)))])
    return [t for t in chosen if t[0].id in keep]


def prepare(cfg: RunConfig) -> Prepared:
    result = load_items(cfg.items)
    if not result.ok:
        raise ValueError(f"{cfg.items} has problems; run `fieldcheck validate` on it first")
    system_prompt = build_system_prompt(cfg.criteria.read_text(encoding="utf-8"), cfg.prompt_version)
    plan, texts = [], {}
    for n, (item, split) in enumerate(select_items(cfg, result.items), start=1):
        cid = f"i{n:05d}"
        plan.append(PlannedItem(cid, item.id, split, item.label))
        texts[cid] = item.text
    if not plan:
        raise ValueError(
            f"the {cfg.split} split of {cfg.items} has no items; add more records or change dev_fraction"
        )
    items_sha = hashlib.sha256(cfg.items.read_bytes()).hexdigest()
    return Prepared(cfg, system_prompt, plan, texts, items_sha)


def _sent_items(folder: Path) -> dict[str, str]:
    """``{item_id: split}`` for the records an earlier run actually sent (not just planned)."""
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    by_cid = {p["custom_id"]: (p["item_id"], p.get("split", "")) for p in plan}
    sent = {r["custom_id"] for r in RunDir(folder).all_results() if _reached_api(r)}
    return {by_cid[c][0]: by_cid[c][1] for c in sent if c in by_cid}


def earlier_exposure(prepared: Prepared) -> tuple[set[str], set[str]]:
    """This run's test records that earlier runs of the same review already sent:
    ``(used in a dev run, already scored in a test run)``.

    Either means the test result is not clean. A test record counts as already scored
    when an earlier test run used the same model (a second score of the same thing) or a
    different prompt (the prompt may have changed after its test result was seen). A
    different model with the same frozen prompt is a planned comparison, not a re-score.
    It looks at run folders with the same review name in the same ``out_dir``; runs kept
    elsewhere aren't seen.
    """
    cfg = prepared.cfg
    sha = prompt_sha256(prepared.system_prompt)
    test_ids = {p.item_id for p in prepared.plan if p.split == "test"}
    dev_used: set[str] = set()
    test_used: set[str] = set()
    if not test_ids or not cfg.out_dir.exists():
        return dev_used, test_used
    for config in cfg.out_dir.glob("*/config.json"):
        try:
            meta = json.loads(config.read_text(encoding="utf-8"))
            if meta["config"]["name"] != cfg.name:
                continue
            same_model = meta["config"].get("model") == cfg.model
            same_prompt = meta.get("prompt_sha256") == sha
            sent = _sent_items(config.parent)
        except (OSError, ValueError, KeyError):
            continue
        dev_used |= {i for i, split in sent.items() if split == "dev"}
        if same_model or not same_prompt:
            test_used |= {i for i, split in sent.items() if split == "test"}
    return test_ids & dev_used, test_ids & test_used


def dev_overlap(prepared: Prepared) -> set[str]:
    """Test records an earlier dev run of the same review already sent."""
    return earlier_exposure(prepared)[0]


def build_params(cfg: RunConfig, system_prompt: str, text: str) -> dict:
    """One Messages API request. The system prompt is the cached, unchanging prefix."""
    params = {
        "model": cfg.model,
        "max_tokens": cfg.max_tokens,
        "system": [{"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}],
        "messages": [{"role": "user", "content": format_record(text)}],
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": cfg.effort, "format": output_format()},
    }
    if cfg.inference_geo:
        params["inference_geo"] = cfg.inference_geo
    return params


# ---------------------------------------------------------------- cost preflight

_COUNTABLE = ("model", "system", "messages", "thinking", "output_config")


def _count(client, params: dict) -> int:
    return client.messages.count_tokens(**{k: params[k] for k in _COUNTABLE if k in params}).input_tokens


def describe_preflight(prepared: Prepared, endpoint: str, sample_size: int = ESTIMATE_SAMPLE) -> str:
    """What the (free) cost estimate sends, shown before it sends anything."""
    n = min(sample_size, len(prepared.texts))
    return (
        f"To estimate the cost, fieldcheck first sends the prompt and the text of {n} of the "
        f"{len(prepared.texts):,} records to {endpoint} for token counting. Counting is free and "
        "nothing is answered. Item ids, labels and other columns are not sent."
    )


def estimate_cost(client, prepared: Prepared, sample_size: int = ESTIMATE_SAMPLE) -> CostEstimate:
    """Estimate a run's cost with the (free) token-counting endpoint.

    Input tokens are counted exactly for the fixed prompt and for a sample of records,
    then scaled by text length. Output tokens can't be counted in advance, so the
    estimate uses ``output_tokens_guess`` (measured per model where fieldcheck has runs).
    The worst case assumes every answer runs to ``max_tokens`` with no cache hits; it is
    still scaled from a sample, so it is an estimate, not an enforced limit, and retries
    add to it.
    """
    cfg, texts = prepared.cfg, list(prepared.texts.values())
    n = len(texts)
    prefix = _count(client, build_params(cfg, prepared.system_prompt, ""))
    step = max(1, n // sample_size)
    sample = texts[::step][:sample_size]
    sample_tokens = sum(_count(client, build_params(cfg, prepared.system_prompt, t)) - prefix for t in sample)
    per_char = sample_tokens / max(1, sum(len(t) for t in sample))
    record_tokens = round(per_char * sum(len(t) for t in texts))
    return _estimate(cfg, n, prefix, record_tokens)


# Offline estimates. Measured on the five case-study test runs: record text came to 2.8-3.3
# characters per token, and the fixed prompt to its characters / 3 plus 305-327 tokens for the
# answer schema and request framing. These round towards more tokens, so the estimate errs high.
OFFLINE_CHARS_PER_TOKEN = 2.7
OFFLINE_PREFIX_OVERHEAD = 350


def estimate_cost_offline(prepared: Prepared) -> CostEstimate:
    """A rough estimate that sends nothing: token counts guessed from text length.

    It errs high (see ``OFFLINE_CHARS_PER_TOKEN``). A real run still counts tokens exactly,
    after asking, before it sends anything for answering.
    """
    cfg, texts = prepared.cfg, list(prepared.texts.values())
    prefix = round(len(prepared.system_prompt) / OFFLINE_CHARS_PER_TOKEN) + OFFLINE_PREFIX_OVERHEAD
    record_tokens = round(sum(len(format_record(t)) for t in texts) / OFFLINE_CHARS_PER_TOKEN)
    return _estimate(cfg, len(texts), prefix, record_tokens)


def _estimate(cfg: RunConfig, n: int, prefix: int, record_tokens: int) -> CostEstimate:
    batch = cfg.mode == "batch"
    if prefix >= MIN_CACHEABLE_TOKENS:
        expected = Usage(
            input_tokens=record_tokens,
            cache_creation_input_tokens=prefix,
            cache_read_input_tokens=prefix * (n - 1),
            output_tokens=cfg.output_tokens_guess * n,
        )
        worst = Usage(
            input_tokens=record_tokens,
            cache_creation_input_tokens=prefix * n,
            output_tokens=cfg.max_tokens * n,
        )
    else:
        expected = Usage(input_tokens=record_tokens + prefix * n, output_tokens=cfg.output_tokens_guess * n)
        worst = Usage(input_tokens=record_tokens + prefix * n, output_tokens=cfg.max_tokens * n)
    return CostEstimate(
        n_items=n,
        prefix_tokens=prefix,
        record_tokens=record_tokens,
        output_tokens_per_item=cfg.output_tokens_guess,
        estimate_usd=cost_usd(cfg.model, expected, batch=batch, inference_geo=cfg.inference_geo),
        ceiling_usd=cost_usd(cfg.model, worst, batch=batch, inference_geo=cfg.inference_geo),
    )


def _output_source(cfg: RunConfig) -> str:
    tokens, measured = default_output_tokens(cfg.model, cfg.effort)
    if cfg.output_tokens_guess != tokens:
        return "your setting output_tokens_guess"
    if measured:
        return "measured on earlier abstract-screening runs with this model and effort, rounded up"
    return "a guess: thinking can't be counted in advance, and this model and effort haven't been measured"


def describe_estimate(prepared: Prepared, est: CostEstimate, endpoint: str, offline: bool = False) -> str:
    cfg = prepared.cfg
    how_counted = (
        "rough, made offline from text length; it errs high"
        if offline
        else f"tokens counted on a sample of {min(ESTIMATE_SAMPLE, est.n_items)} records"
    )
    splits = Counter(p.split for p in prepared.plan)
    includes = sum(p.label == POSITIVE for p in prepared.plan)
    how = "Message Batches (half price)" if cfg.mode == "batch" else "direct calls"
    cache = (
        "cached after the first request"
        if est.cacheable
        else f"too short to cache (minimum {MIN_CACHEABLE_TOKENS})"
    )
    geo = f", inference_geo={cfg.inference_geo}" if cfg.inference_geo else ""
    split_counts = ", ".join(f"{k} {splits[k]:,}" for k in ("dev", "test") if splits[k])
    lines = [
        f"Cost estimate for {cfg.name} ({how_counted}; prices checked {PRICES_CHECKED})",
        f"  items:          {est.n_items:,} ({split_counts}; {includes:,} human includes)",
        f"  model:          {cfg.model}, effort {cfg.effort}, {how}{geo}",
        f"  fixed prompt:   {est.prefix_tokens:,} tokens per request, {cache}",
        f"  record text:    ~{est.record_tokens:,} tokens in total",
        f"  answers:        ~{est.output_tokens_per_item:,} tokens each ({_output_source(cfg)})",
        f"  estimated cost: ${est.estimate_usd:,.2f}",
        f"  worst case:     ~${est.ceiling_usd:,.2f} (no cache hits and every answer at "
        f"max_tokens {cfg.max_tokens:,}; {'from text length' if offline else 'scaled from a sample'}, "
        "not enforced)",
        "",
        f"What {'a real run would send' if offline else 'leaves this machine'}: the text of "
        f"{est.n_items:,} records, each with the instructions and your criteria, sent to {endpoint}.",
        "Item ids, human labels and other columns are not sent.",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------- the run folder


class RunDir:
    def __init__(self, path: Path):
        self.path = Path(path)

    @classmethod
    def create(
        cls,
        prepared: Prepared,
        endpoint: str,
        preflight_records: int = 0,
        dev_overlap: int = 0,
        test_reused: int = 0,
    ) -> RunDir:
        """``preflight_records``: how many records' text the cost estimate sent for token counting.
        ``dev_overlap``: how many of this run's test records an earlier dev run already used."""
        cfg = prepared.cfg
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        base = f"{stamp}-{cfg.name}-{cfg.model.removeprefix('claude-')}-{cfg.split}"
        if cfg.purpose != "main":
            base += f"-{cfg.purpose}"
        path, n = cfg.out_dir / base, 1
        while path.exists():
            n += 1
            path = cfg.out_dir / f"{base}-{n}"
        path.mkdir(parents=True)
        run = cls(path)
        run.write_json(
            "config.json",
            {
                "config": cfg.to_dict(),
                "prompt_version": cfg.prompt_version,
                "prompt_sha256": prompt_sha256(prepared.system_prompt),
                "items_sha256": prepared.items_sha256,
                "endpoint": endpoint,
                "preflight_records": preflight_records,
                "dev_overlap": dev_overlap,
                "test_reused": test_reused,
                "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                "versions": {
                    "fieldcheck": __version__,
                    "anthropic": anthropic.__version__,
                    "python": platform.python_version(),
                },
            },
        )
        (path / "prompt.txt").write_text(prepared.system_prompt, encoding="utf-8")
        first = next(iter(prepared.texts.values()))
        run.write_json("request_example.json", build_params(cfg, prepared.system_prompt, first))
        run.write_json("plan.json", [p.__dict__ for p in prepared.plan])
        return run

    def write_json(self, name: str, data) -> None:
        tmp = self.path / f".{name}.tmp"
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(self.path / name)

    def read_json(self, name: str, default=None):
        p = self.path / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default

    def append_results(self, results: Iterable[dict]) -> int:
        path = self.path / "responses.jsonl"
        if path.exists():  # drop a cut-off last line left by an interrupted write
            data = path.read_bytes()
            if data and not data.endswith(b"\n"):
                path.write_bytes(data[: data.rfind(b"\n") + 1])
        n = 0
        with open(path, "a", encoding="utf-8") as fh:
            for r in results:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
                n += 1
        return n

    def all_results(self) -> list[dict]:
        """Every raw result in arrival order, including earlier failed attempts.

        Lines are split on newlines only (JSON may contain other line separators, such
        as U+2028). A cut-off last line, left by an interrupted write, is skipped: that
        request is sent again.
        """
        p = self.path / "responses.jsonl"
        if not p.exists():
            return []
        lines = [line for line in p.read_text(encoding="utf-8").split("\n") if line.strip()]
        out = []
        for n, line in enumerate(lines):
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                if n == len(lines) - 1:
                    break
                raise
        return out

    def latest_results(self) -> dict[str, dict]:
        """The most recent result for each request id (a retry replaces an earlier failure)."""
        return {r["custom_id"]: r for r in self.all_results()}


def config_from_meta(meta: dict) -> RunConfig:
    """The run's settings from its config.json. Runs from before ``prompt_version`` was a
    setting record it only at the top level."""
    return RunConfig.from_dict(
        {"prompt_version": meta.get("prompt_version", "screening-v1"), **meta["config"]}
    )


def resolve_paths(cfg: RunConfig, run_path: Path) -> RunConfig:
    """Relative ``items`` and ``criteria`` paths in a run's config.json are relative to
    the run folder, so a run folder can be shared or committed without a user's home path."""
    for name in ("items", "criteria"):
        value = getattr(cfg, name)
        if not value.is_absolute():
            setattr(cfg, name, (run_path / value).resolve())
    return cfg


def load_run(path: str | Path, endpoint: str | None = None) -> tuple[RunDir, Prepared]:
    """Reopen a run folder, checking the items file, the prompt and (if given) the API
    endpoint are the ones the run started with."""
    run = RunDir(Path(path))
    meta = run.read_json("config.json")
    if meta is None:
        raise ValueError(f"{path} is not a fieldcheck run folder (no config.json)")
    if meta.get("exported"):
        raise ValueError(f"{path} is an exported copy without its raw responses; it can't be resumed")
    cfg = resolve_paths(config_from_meta(meta), run.path)
    plan = [PlannedItem(**p) for p in run.read_json("plan.json")]
    if hashlib.sha256(cfg.items.read_bytes()).hexdigest() != meta["items_sha256"]:
        raise ValueError(f"{cfg.items} has changed since this run started; start a new run instead")
    by_id = {i.id: i for i in load_items(cfg.items).items}
    texts = {p.custom_id: by_id[p.item_id].text for p in plan}
    system_prompt = (run.path / "prompt.txt").read_text(encoding="utf-8")
    if prompt_sha256(system_prompt) != meta["prompt_sha256"]:
        raise ValueError(f"{run.path / 'prompt.txt'} has changed since this run started; start a new run")
    if endpoint is not None and endpoint != meta["endpoint"]:
        raise ValueError(
            f"this run was sent to {meta['endpoint']}, but the API client now points at {endpoint}; "
            "resume it with the original endpoint"
        )
    return run, Prepared(cfg, system_prompt, plan, texts, meta["items_sha256"])


# ---------------------------------------------------------------- reading results


def interpret(result: dict) -> Outcome:
    """Turn one raw result (batch or direct) into an outcome. Never raises."""
    r = result.get("result") or {}
    kind = r.get("type")
    if kind == "succeeded":
        msg = r.get("message") or {}
        usage = Usage.from_dict(msg.get("usage"))
        served_by = msg.get("model")
        stop = msg.get("stop_reason")
        if stop == "refusal":
            category = (msg.get("stop_details") or {}).get("category")
            return Outcome("refused", None, usage, served_by, f"category: {category}" if category else "")
        if stop == "max_tokens":
            return Outcome("truncated", None, usage, served_by, "answer cut off at max_tokens")
        text = next((b.get("text", "") for b in msg.get("content") or [] if b.get("type") == "text"), None)
        if text is None:
            return Outcome("invalid_output", None, usage, served_by, "no text in the answer")
        try:
            return Outcome("ok", parse_answer(text), usage, served_by)
        except ValueError as err:
            return Outcome("invalid_output", None, usage, served_by, str(err))
    if kind == "errored":
        err = r.get("error") or {}
        inner = err.get("error") if isinstance(err.get("error"), dict) else err
        etype, message = inner.get("type", "error"), inner.get("message", "")
        status = "rejected" if "invalid_request" in etype else "errored"
        return Outcome(status, detail=f"{etype}: {message}".strip(": "))
    if kind in ("canceled", "expired"):
        return Outcome(kind)
    return Outcome("errored", detail=f"unexpected result type {kind!r}")


# ---------------------------------------------------------------- sending requests


def _call_direct(client, cfg: RunConfig, custom_id: str, params: dict) -> dict:
    try:
        if cfg.model in FALLBACK_MODELS:
            msg = client.beta.messages.create(**params, betas=[FALLBACK_BETA], fallbacks="default")
        else:
            msg = client.messages.create(**params)
    except anthropic.BadRequestError as err:
        error = {"type": "invalid_request_error", "message": str(err.message)}
    except (anthropic.AuthenticationError, anthropic.PermissionDeniedError, anthropic.NotFoundError):
        raise  # wrong credentials or model: stop the whole run, don't record per item
    except anthropic.APIStatusError as err:
        error = {"type": "api_error", "message": f"HTTP {err.status_code}: {err.message}"}
    except anthropic.APIConnectionError as err:
        error = {"type": "connection_error", "message": str(err)}
    else:
        return {"custom_id": custom_id, "result": {"type": "succeeded", "message": msg.to_dict()}}
    return {"custom_id": custom_id, "result": {"type": "errored", "error": error}}


def run_direct(client, run: RunDir, prepared: Prepared, ids: list[str], echo: Echo, concurrency: int = 4):
    cfg = prepared.cfg
    pool = ThreadPoolExecutor(max_workers=concurrency)
    try:
        futures = [
            pool.submit(
                _call_direct, client, cfg, cid, build_params(cfg, prepared.system_prompt, prepared.texts[cid])
            )
            for cid in ids
        ]
        for n, fut in enumerate(as_completed(futures), start=1):
            run.append_results([fut.result()])
            if n % 25 == 0 or n == len(ids):
                echo(f"  {n:,}/{len(ids):,} answered")
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def _finished(counts) -> int:
    return counts.succeeded + counts.errored + counts.canceled + counts.expired


def run_batch(
    client,
    run: RunDir,
    prepared: Prepared,
    ids: list[str],
    echo: Echo,
    sleep: Callable[[float], None] = time.sleep,
    poll_seconds: float = 15,
) -> None:
    """Submit ``ids`` as one Message Batch (or pick up the batch already in flight), then collect."""
    batches = run.read_json("batches.json", default=[])
    if batches and batches[-1]["status"] != "collected":
        batch_id = batches[-1]["id"]
        echo(f"Picking up batch {batch_id}")
    else:
        if not ids:
            return
        cfg = prepared.cfg
        requests = [
            {"custom_id": cid, "params": build_params(cfg, prepared.system_prompt, prepared.texts[cid])}
            for cid in ids
        ]
        batch = client.messages.batches.create(requests=requests)
        batch_id = batch.id
        batches.append({"id": batch_id, "requests": len(ids), "status": "submitted"})
        run.write_json("batches.json", batches)
        echo(f"Submitted batch {batch_id} ({len(ids):,} requests). Most batches finish within an hour.")
        echo(f"Safe to stop waiting with Ctrl-C; resume with: fieldcheck run --resume {run.path}")

    last = None
    while True:
        batch = client.messages.batches.retrieve(batch_id)
        done = _finished(batch.request_counts)
        total = done + batch.request_counts.processing
        if (done, batch.processing_status) != last:
            echo(f"  {done:,}/{total:,} finished ({batch.processing_status})")
            last = (done, batch.processing_status)
        if batch.processing_status == "ended":
            break
        sleep(poll_seconds)

    n = run.append_results(r.to_dict() for r in client.messages.batches.results(batch_id))
    batches[-1]["status"] = "collected"
    run.write_json("batches.json", batches)
    echo(f"Collected {n:,} results")


def pending_ids(run: RunDir, prepared: Prepared) -> list[str]:
    latest = run.latest_results()
    return [
        p.custom_id
        for p in prepared.plan
        if p.custom_id not in latest or interpret(latest[p.custom_id]).status in RETRYABLE
    ]


def execute(
    client,
    run: RunDir,
    prepared: Prepared,
    echo: Echo = print,
    confirm: Callable[[int], bool] | None = None,
    **batch_opts,
) -> dict:
    """Send everything that has no final answer yet, then write predictions and the summary.

    On a fresh run that is every item. On ``--resume`` it first collects any batch
    still in flight. Items that failed for a temporary reason (server error, expiry)
    are sent once more; anything still failing after that is left for ``--resume``.
    ``confirm(n)``, if given, is asked before any new requests are sent; collecting a
    batch already in flight needs no confirmation.
    """
    batch = prepared.cfg.mode == "batch"
    if batch:
        run_batch(client, run, prepared, [], echo, **batch_opts)  # collect a batch in flight, if any
    for attempt in range(2):
        ids = pending_ids(run, prepared)
        if not ids:
            break
        if confirm is not None and not confirm(len(ids)):
            echo("Not sending them. Nothing new was sent.")
            break
        if attempt:
            echo(f"Sending again {len(ids):,} requests that failed for a temporary reason")
        if batch:
            run_batch(client, run, prepared, ids, echo, **batch_opts)
        else:
            echo(f"Sending {len(ids):,} requests")
            run_direct(client, run, prepared, ids, echo)
    return finalise(run, prepared)


# ---------------------------------------------------------------- predictions and summary

PREDICTION_FIELDS = [
    "id",
    "split",
    "label",
    "decision",
    "confidence",
    "inclusion_score",
    "criteria_failed",
    "rationale",
    "status",
    "detail",
    "served_by",
    "input_tokens",
    "cache_write_tokens",
    "cache_read_tokens",
    "output_tokens",
    "custom_id",
]


def finalise(run: RunDir, prepared: Prepared) -> dict:
    cfg = prepared.cfg
    latest = run.latest_results()
    outcomes = {
        p.custom_id: interpret(latest[p.custom_id]) if p.custom_id in latest else Outcome("missing")
        for p in prepared.plan
    }

    with open(run.path / "predictions.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=PREDICTION_FIELDS)
        writer.writeheader()
        for p in prepared.plan:
            o, a = outcomes[p.custom_id], outcomes[p.custom_id].answer
            writer.writerow(
                {
                    "id": p.item_id,
                    "split": p.split,
                    "label": p.label,
                    "decision": a.decision if a else "",
                    "confidence": a.confidence if a else "",
                    "inclusion_score": f"{a.inclusion_score:.1f}" if a else "",
                    "criteria_failed": "; ".join(a.criteria_failed) if a else "",
                    "rationale": a.rationale if a else "",
                    "status": o.status,
                    "detail": o.detail,
                    "served_by": o.served_by or "",
                    "input_tokens": o.usage.input_tokens,
                    "cache_write_tokens": o.usage.cache_creation_input_tokens,
                    "cache_read_tokens": o.usage.cache_read_input_tokens,
                    "output_tokens": o.usage.output_tokens,
                    "custom_id": p.custom_id,
                }
            )

    usage = sum((o.usage for o in outcomes.values()), Usage())
    # Each answer is priced at the model that served it, when that is a known model.
    cost = sum(
        cost_usd(
            o.served_by if o.served_by in PRICES else cfg.model,
            o.usage,
            batch=cfg.mode == "batch",
            inference_geo=cfg.inference_geo,
        )
        for o in outcomes.values()
    )
    sent = len({r["custom_id"] for r in run.all_results() if _reached_api(r)})
    statuses = Counter(o.status for o in outcomes.values())
    answered = [(p, outcomes[p.custom_id].answer) for p in prepared.plan if outcomes[p.custom_id].answer]
    summary = {
        "items": len(prepared.plan),
        "statuses": dict(statuses),
        "retryable": sum(statuses[s] for s in RETRYABLE),
        "served_by_other_model": sum(
            1 for o in outcomes.values() if is_fallback(o.served_by or "", cfg.model)
        ),
        "usage": usage.__dict__,
        "cost_usd": round(cost, 4),
        "cost_per_1000_items_usd": round(1000 * cost / max(1, sent), 4),  # per record sent
        "cost_note": "estimated from token counts and list prices",
        "prices_checked": PRICES_CHECKED,
        "agreement": _agreement(answered),
        "what_left_this_machine": {
            "endpoint": run.read_json("config.json")["endpoint"],
            "model": cfg.model,
            "records_sent": sent,
            "records_sent_for_token_counting": meta_preflight(run),
            "fields_sent": ["text"],
            "inference_geo": cfg.inference_geo or "not set (the API's default for your workspace)",
        },
    }
    run.write_json("summary.json", summary)
    return summary


def _r4(x: float) -> float | None:
    """Round for summary.json; an undefined value is written as null, not NaN (invalid JSON)."""
    return None if math.isnan(x) else round(x, 4)


def meta_preflight(run: RunDir) -> int:
    return (run.read_json("config.json") or {}).get("preflight_records", 0)


def _reached_api(result: dict) -> bool:
    """False for a request that failed before reaching the API (a connection error)."""
    r = result.get("result") or {}
    if r.get("type") != "errored":
        return True
    err = r.get("error") or {}
    inner = err.get("error") if isinstance(err.get("error"), dict) else err
    return inner.get("type") != "connection_error"


def _agreement(answered: list[tuple[PlannedItem, ScreeningAnswer]]) -> dict:
    """A first look at agreement on answered items, with ``unsure`` counted as include.

    This is a progress check, not the report: M3 adds the full metrics and verdict.
    """
    if not answered:
        return {}
    truth = [p.label for p, _ in answered]
    pred = resolve_unsure([a.decision for _, a in answered])
    c = confusion(truth, pred)
    rec, spec = proportion(c.tp, c.tp + c.fn), proportion(c.tn, c.tn + c.fp)
    return {
        "answered": len(answered),
        "unsure": sum(a.decision == UNSURE for _, a in answered),
        "confusion": c.__dict__,
        "recall": [_r4(rec.value), _r4(rec.low), _r4(rec.high)],
        "specificity": [_r4(spec.value), _r4(spec.low), _r4(spec.high)],
        "note": "unsure counted as include; 95% Wilson intervals",
    }


def describe_summary(run: RunDir, summary: dict) -> str:
    s, a = summary["statuses"], summary["agreement"]
    lines = [f"Run folder: {run.path}", f"  answers: {s.get('ok', 0):,} of {summary['items']:,}"]
    problems = {k: v for k, v in s.items() if k != "ok"}
    if problems:
        lines.append("  not answered: " + ", ".join(f"{k} {v:,}" for k, v in sorted(problems.items())))
    if summary["served_by_other_model"]:
        lines.append(f"  answered by a fallback model: {summary['served_by_other_model']:,}")
    u = summary["usage"]
    lines.append(
        f"  tokens: {u['input_tokens']:,} input, {u['cache_read_input_tokens']:,} cache reads, "
        f"{u['cache_creation_input_tokens']:,} cache writes, {u['output_tokens']:,} output"
    )
    lines.append(
        f"  cost: ${summary['cost_usd']:.4f} (${summary['cost_per_1000_items_usd']:.2f} per 1,000 records "
        "sent; an estimate)"
    )
    if a:

        def p(x):
            return "n/a" if x is None else f"{x:.1%}"

        r, sp = a["recall"], a["specificity"]
        lines.append(
            f"  recall {p(r[0])} ({p(r[1])}-{p(r[2])}), "
            f"specificity {p(sp[0])} ({p(sp[1])}-{p(sp[2])}), "
            f"{a['unsure']:,} unsure counted as include"
        )
    if summary["retryable"]:
        lines.append(
            f"  {summary['retryable']:,} failed for a temporary reason; send them again with: "
            f"fieldcheck run --resume {run.path}"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------- sharing a run

QUOTE_REMOVED = "(left out of this copy: Claude's reasons quote the record text)"


def export_run(src: str | Path, out: str | Path) -> Path:
    """Copy a finished run to ``out`` without anything that quotes record text.

    Keeps config.json (with item and criteria paths made relative to ``out``), the
    prompt, the plan, the summary and predictions.csv with Claude's written reasons and
    error details blanked. Leaves out the raw responses and the example request. The
    copy rebuilds the same report with ``fieldcheck report``.
    """
    src, out = Path(src), Path(out)
    run = RunDir(src)
    needed = ("config.json", "summary.json", "plan.json", "prompt.txt", "predictions.csv")
    missing = [name for name in needed if not (src / name).exists()]
    if missing:
        raise ValueError(f"{src} is not a finished fieldcheck run (missing {', '.join(missing)})")
    if out.exists() and any(out.iterdir()):
        raise ValueError(f"{out} already exists and isn't empty")
    meta = run.read_json("config.json")
    final = out
    out = out.parent / f".{out.name}.partial"  # written in full, then moved into place
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    cfg = resolve_paths(config_from_meta(meta), src)
    meta["config"]["items"] = os.path.relpath(cfg.items, out.resolve())
    meta["config"]["criteria"] = os.path.relpath(cfg.criteria, out.resolve())
    meta["config"]["out_dir"] = "runs"
    meta["config"]["prompt_version"] = cfg.prompt_version
    meta["exported"] = True
    copy = RunDir(out)
    copy.write_json("config.json", meta)
    copy.write_json("summary.json", run.read_json("summary.json"))
    copy.write_json("plan.json", run.read_json("plan.json"))
    (out / "prompt.txt").write_text((src / "prompt.txt").read_text(encoding="utf-8"), encoding="utf-8")
    with open(src / "predictions.csv", newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        if row.get("rationale"):
            row["rationale"] = QUOTE_REMOVED
        row["detail"] = ""
    with open(out / "predictions.csv", "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=PREDICTION_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    if final.exists():
        final.rmdir()  # empty, checked above
    out.rename(final)
    return final
