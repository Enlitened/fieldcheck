import json
from pathlib import Path

import pytest

from fieldcheck.config import RunConfig, load_config
from fieldcheck.pricing import Usage, cost_usd
from fieldcheck.screening import (
    ScreeningAnswer,
    build_system_prompt,
    parse_answer,
    parse_criteria,
    prompt_sha256,
)

ROOT = Path(__file__).parent.parent

CRITERIA = """# Small classes

**Review:** Someone et al. (citation that must not reach the model)

## Criteria given to the screener

1. Is the study about class size?
2. Are the pupils K-12?

## Source wording (verbatim)

> Full-text criterion that must not reach the model.
"""


class TestCriteria:
    def test_uses_only_the_screener_section(self):
        topic, criteria = parse_criteria(CRITERIA)
        assert topic == "Small classes"
        assert criteria == "1. Is the study about class size?\n2. Are the pupils K-12?"

    def test_whole_file_when_there_is_no_screener_section(self):
        topic, criteria = parse_criteria("# My review\n\nInclude trials in adults.\n")
        assert (topic, criteria) == ("My review", "Include trials in adults.")

    def test_empty_criteria_is_an_error(self):
        with pytest.raises(ValueError):
            parse_criteria("# Title only\n")

    def test_system_prompt_has_the_criteria_and_nothing_else_from_the_file(self):
        prompt = build_system_prompt(CRITERIA)
        assert "Review topic: Small classes" in prompt
        assert "Are the pupils K-12?" in prompt
        assert "citation" not in prompt and "Full-text criterion" not in prompt

    def test_published_prompts_and_their_hashes_still_rebuild(self):
        # Runs are matched by this hash, so neither a prompt version nor the answer schema may change.
        versions = set()
        for name in ("filges-2018-dev-v1", "filges-2018-test-v2"):
            run = ROOT / "examples" / name
            meta = json.loads((run / "config.json").read_text(encoding="utf-8"))
            criteria = (run / meta["config"]["criteria"]).read_text(encoding="utf-8")
            prompt = build_system_prompt(criteria, meta["prompt_version"])
            assert prompt == (run / "prompt.txt").read_text(encoding="utf-8")
            assert prompt_sha256(prompt) == meta["prompt_sha256"] != prompt_sha256(prompt + " ")
            versions.add(meta["prompt_version"])
        assert versions == {"screening-v1", "screening-v2"}


class TestParseAnswer:
    def good(self, **kw):
        d = {"rationale": " Quote. ", "criteria_failed": [" 1 "], "decision": "exclude", "confidence": 5}
        d.update(kw)
        return json.dumps(d)

    @pytest.mark.parametrize(
        "payload",
        [
            {"decision": "include", "confidence": 5},  # missing required fields
            {"rationale": "r", "criteria_failed": [], "decision": "include", "confidence": 5, "extra": True},
        ],
    )
    def test_rejects_answers_outside_the_schema(self, payload):
        with pytest.raises(ValueError, match="schema"):
            parse_answer(json.dumps(payload))

    def test_reads_a_valid_answer(self):
        assert parse_answer(self.good()) == ScreeningAnswer("exclude", 5, ("1",), "Quote.")

    @pytest.mark.parametrize(
        "bad",
        ["not json", "[1]", '{"decision": "maybe", "confidence": 3}'],
    )
    def test_rejects_malformed(self, bad):
        with pytest.raises(ValueError):
            parse_answer(bad)

    @pytest.mark.parametrize("confidence", [0, 6, 2.5, True, "3"])
    def test_rejects_bad_confidence(self, confidence):
        with pytest.raises(ValueError):
            parse_answer(self.good(confidence=confidence))

    def test_inclusion_score_orders_decisions(self):
        scores = [
            ScreeningAnswer(d, c, (), "").inclusion_score
            for d, c in [("exclude", 5), ("exclude", 1), ("unsure", 3), ("include", 1), ("include", 5)]
        ]
        assert scores == pytest.approx([0.0, 0.4, 0.5, 0.6, 1.0])


class TestPricing:
    def test_haiku_per_million(self):
        u = Usage(input_tokens=1_000_000, output_tokens=1_000_000)
        assert cost_usd("claude-haiku-5-5", u, batch=False) == pytest.approx(0.60)
        assert cost_usd("claude-haiku-5-5", u, batch=True) == pytest.approx(0.30)
        assert cost_usd("claude-haiku-5-5", u, batch=True, inference_geo="us") == pytest.approx(0.33)

    def test_cache_prices(self):
        u = Usage(cache_creation_input_tokens=1_000_000, cache_read_input_tokens=1_000_000)
        # Opus 5.5: $5 to write, $0.20 to read (0.05x input)
        assert cost_usd("claude-opus-5-5", u, batch=False) == pytest.approx(5.20)

    def test_usage_adds_and_reads_missing_fields_as_zero(self):
        u = Usage.from_dict({"input_tokens": 3, "output_tokens": None}) + Usage(1, 2, 3, 4)
        assert u == Usage(4, 2, 3, 4)
        assert u.total_input == 9

    def test_unknown_model(self):
        with pytest.raises(ValueError, match="no price"):
            cost_usd("claude-made-up", Usage(), batch=True)


class TestConfig:
    def write(self, tmp_path, body):
        d = tmp_path / "case"
        d.mkdir()
        p = d / "config.yaml"
        p.write_text(body, encoding="utf-8")
        return p

    def test_paths_are_relative_to_the_config_file(self, tmp_path):
        p = self.write(tmp_path, "items: ../data/items.csv\ncriteria: criteria.md\n")
        cfg = load_config(p)
        assert cfg.items == (tmp_path / "data" / "items.csv").resolve()
        assert cfg.criteria == (tmp_path / "case" / "criteria.md").resolve()
        assert cfg.name == "case"
        assert cfg.output_tokens_guess == 300  # measured for Claude Haiku 5.5 at medium effort

    def test_output_guess_is_measured_where_known(self, tmp_path):
        from fieldcheck.config import MEASURED_OUTPUT_TOKENS, OUTPUT_TOKENS_GUESS, default_output_tokens

        assert default_output_tokens("claude-haiku-5-5", "medium") == (300, True)
        assert default_output_tokens("claude-haiku-5-5", "max") == (OUTPUT_TOKENS_GUESS["max"], False)
        assert all(v % 50 == 0 for v in MEASURED_OUTPUT_TOKENS.values())  # rounded up, so it errs high
        p = self.write(tmp_path, "items: i.csv\ncriteria: c.md\noutput_tokens_guess: 999\n")
        assert load_config(p).output_tokens_guess == 999  # a setting still wins

    def test_overrides_win_and_none_is_ignored(self, tmp_path):
        p = self.write(tmp_path, "items: i.csv\ncriteria: c.md\neffort: low\n")
        cfg = load_config(p, {"effort": "high", "model": None})
        assert (cfg.effort, cfg.model) == ("high", "claude-haiku-5-5")

    def test_unknown_and_missing_settings(self, tmp_path):
        with pytest.raises(ValueError, match="unknown setting"):
            load_config(self.write(tmp_path, "items: i.csv\ncriteria: c.md\ntemperature: 0\n"))

    def test_missing_setting(self, tmp_path):
        with pytest.raises(ValueError, match="missing required setting 'criteria'"):
            load_config(self.write(tmp_path, "items: i.csv\n"))

    def test_reports_every_bad_value(self, tmp_path):
        with pytest.raises(ValueError) as err:
            RunConfig(name="x", items="i", criteria="c", model="gpt", effort="huge", split="train")
        assert "model" in str(err.value) and "effort" in str(err.value) and "split" in str(err.value)

    def test_round_trips_through_a_dict(self, tmp_path):
        cfg = RunConfig(name="x", items=tmp_path / "i.csv", criteria=tmp_path / "c.md", limit=5)
        assert RunConfig.from_dict(cfg.to_dict()) == cfg


class TestPromptVersions:
    def test_versions_differ_and_default_is_latest(self):
        from fieldcheck.screening import PROMPT_VERSION, PROMPTS

        assert PROMPT_VERSION == "screening-v2" and set(PROMPTS) == {"screening-v1", "screening-v2"}
        v1, v2 = (build_system_prompt(CRITERIA, v) for v in ("screening-v1", "screening-v2"))
        assert v1 != v2 and "keep a record when in doubt" in v2 and "in doubt" not in v1
        assert build_system_prompt(CRITERIA) == v2

    def test_unknown_version(self):
        with pytest.raises(ValueError, match="unknown prompt version"):
            build_system_prompt(CRITERIA, "screening-v9")

    def test_config_checks_the_version(self, tmp_path):
        with pytest.raises(ValueError, match="prompt_version"):
            RunConfig(name="t", items=tmp_path / "i.csv", criteria=tmp_path / "c.md", prompt_version="v9")

    def test_old_runs_read_as_v1(self):
        from fieldcheck.runner import config_from_meta

        meta = {
            "prompt_version": "screening-v1",
            "config": {"name": "t", "items": "i.csv", "criteria": "c.md"},
        }
        assert config_from_meta(meta).prompt_version == "screening-v1"
