"""Run configuration: a small YAML file, with command-line overrides."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import yaml

from fieldcheck.pricing import PRICES
from fieldcheck.screening import PROMPT_VERSION, PROMPTS

EFFORTS = ("low", "medium", "high", "xhigh", "max")
SPLITS = ("dev", "test", "all")
MODES = ("batch", "sync")
PURPOSES = ("main", "stability")  # a stability run re-scores a fixed subset to measure flips
STABILITY_FRACTION = 0.1  # share of each label group a stability run re-scores

# Output tokens can't be counted before a run (they include Claude's thinking), so the
# cost estimate assumes a number per item. A run reports what was actually used.
#
# Measured: mean output tokens per record screening titles and abstracts with prompt
# screening-v2, through Message Batches, on the five case-study test splits (M4). Each
# value is the highest per-review mean, rounded up to the next 50, so the estimate errs
# high. They describe abstract screening; much longer records would need more.
MEASURED_OUTPUT_TOKENS = {
    ("claude-haiku-5-5", "medium"): 300,  # per-review means 187-284 (dev runs 178-221)
    ("claude-sonnet-5-5", "medium"): 200,  # per-review means 128-174
    ("claude-opus-5-5", "medium"): 250,  # per-review means 154-222
}
# Settings with no measurement fall back to this guess by effort.
OUTPUT_TOKENS_GUESS = {"low": 300, "medium": 700, "high": 1500, "xhigh": 2500, "max": 4000}


def default_output_tokens(model: str, effort: str) -> tuple[int, bool]:
    """``(tokens per record, measured?)`` for the cost estimate."""
    if (model, effort) in MEASURED_OUTPUT_TOKENS:
        return MEASURED_OUTPUT_TOKENS[(model, effort)], True
    return OUTPUT_TOKENS_GUESS[effort], False


@dataclass
class RunConfig:
    name: str
    items: Path
    criteria: Path
    model: str = "claude-haiku-5-5"
    effort: str = "medium"
    split: str = "dev"
    dev_fraction: float = 0.3
    split_seed: str = "fieldcheck"
    limit: int | None = None
    mode: str = "batch"
    max_tokens: int = 8000
    inference_geo: str | None = None
    output_tokens_guess: int | None = None
    recall_target: float = 0.95  # the report's verdict compares recall's low end with this
    prompt_version: str = PROMPT_VERSION
    purpose: str = "main"
    out_dir: Path = field(default=Path("runs"))

    def __post_init__(self) -> None:
        self.items, self.criteria, self.out_dir = Path(self.items), Path(self.criteria), Path(self.out_dir)
        problems = []
        if self.model not in PRICES:
            problems.append(f"model must be one of {', '.join(PRICES)}, not {self.model!r}")
        if self.effort not in EFFORTS:
            problems.append(f"effort must be one of {', '.join(EFFORTS)}, not {self.effort!r}")
        if self.split not in SPLITS:
            problems.append(f"split must be one of {', '.join(SPLITS)}, not {self.split!r}")
        if self.mode not in MODES:
            problems.append(f"mode must be one of {', '.join(MODES)}, not {self.mode!r}")
        if not 0 < self.dev_fraction < 1:
            problems.append("dev_fraction must be between 0 and 1")
        if self.limit is not None and self.limit < 1:
            problems.append("limit must be at least 1")
        if not 1024 <= self.max_tokens <= 16000:
            problems.append("max_tokens must be between 1024 and 16000")
        if self.prompt_version not in PROMPTS:
            problems.append(
                f"prompt_version must be one of {', '.join(PROMPTS)}, not {self.prompt_version!r}"
            )
        if not 0 < self.recall_target < 1:
            problems.append("recall_target must be between 0 and 1, for example 0.95")
        if self.purpose not in PURPOSES:
            problems.append(f"purpose must be one of {', '.join(PURPOSES)}, not {self.purpose!r}")
        if self.inference_geo not in (None, "global", "us"):
            problems.append("inference_geo must be global or us")
        if problems:
            raise ValueError("; ".join(problems))
        if self.output_tokens_guess is None:
            self.output_tokens_guess = default_output_tokens(self.model, self.effort)[0]

    def to_dict(self) -> dict:
        return {k: str(v) if isinstance(v, Path) else v for k, v in asdict(self).items()}

    @classmethod
    def from_dict(cls, d: dict) -> RunConfig:
        return cls(**d)


def load_config(path: str | Path, overrides: dict | None = None) -> RunConfig:
    """Load a run config. ``items`` and ``criteria`` are relative to the config file."""
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path}: expected a mapping of settings")
    known = {f.name for f in fields(RunConfig)}
    unknown = sorted(set(raw) - known)
    if unknown:
        raise ValueError(f"{path}: unknown setting(s): {', '.join(unknown)}")
    for key in ("items", "criteria"):
        if key not in raw:
            raise ValueError(f"{path}: missing required setting {key!r}")
        raw[key] = (path.parent / raw[key]).resolve()
    raw.setdefault("name", path.parent.name)
    raw.update({k: v for k, v in (overrides or {}).items() if v is not None})
    return RunConfig(**raw)
