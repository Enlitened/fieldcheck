"""The DSPy experiment, offline: every test uses a fake client."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from fakes import Obj, answer, message

from fieldcheck.items import load_items
from fieldcheck.screening import build_system_prompt
from fieldcheck.splits import stratified_split

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "dspy_gepa"))
import optimize as ex  # noqa: E402

BETTER = "Answer with the four fields. KEEP borderline records."


class FakeClaude:
    """Loses borderline includes until the guidance says KEEP; rewrites guidance to say so."""

    def __init__(self):
        self.screened: list[dict] = []
        self.rewrites: list[dict] = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **params):
        if params["model"] == ex.REFLECT_MODEL:
            self.rewrites.append(params)
            return Obj(message({"diagnosis": "too strict", "guidance": BETTER}, model=ex.REFLECT_MODEL))
        self.screened.append(params)
        text, system = params["messages"][0]["content"], params["system"][0]["text"]
        keep = "clear" in text or ("borderline" in text and "KEEP" in system)
        return Obj(message(answer("include" if keep else "exclude"), model=ex.SCREEN_MODEL))


@pytest.fixture
def cases(tmp_path, monkeypatch):
    """Four small reviews; half of each review's includes are borderline."""
    for review in (*ex.SEARCH_REVIEWS, ex.CHECK_REVIEW):
        folder = tmp_path / "cases" / review
        folder.mkdir(parents=True)
        (folder / "criteria.md").write_text(f"# Topic of {review}\n\nCriteria of {review}")
        (folder / "config.yaml").write_text(f"name: {review}\nitems: items.csv\ncriteria: criteria.md\n")
        with open(folder / "items.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "text", "label"])
            for n in range(40):
                w.writerow([f"p{n}", f"{'clear' if n % 2 else 'borderline'} {review} p{n}", "include"])
            for n in range(120):
                w.writerow([f"n{n}", f"offtopic {review} n{n}", "exclude"])
    monkeypatch.setattr(ex, "CASES", tmp_path / "cases")
    return tmp_path


def test_seed_prompt_is_exactly_v2():
    for path in (ex.ROOT / "cases" / "systematic-review").glob("*/criteria.md"):
        criteria = path.read_text(encoding="utf-8")
        assert ex.assemble(criteria, ex.SEED_GUIDANCE) == build_system_prompt(criteria, "screening-v2")


def test_guidance_with_braces_is_kept_as_written():
    assert "{topic} {x}" in ex.assemble("# T\n\nC", "{topic} {x}")


def test_only_dev_records_are_used_and_groups_do_not_overlap(cases):
    data = ex.load_data()
    groups = [{r.key for r in g} for g in (data.train, data.val, data.check)]
    assert not (groups[0] & groups[1] or groups[0] & groups[2] or groups[1] & groups[2])
    assert {r.review for r in data.check} == {ex.CHECK_REVIEW}
    for review, cfg in data.configs.items():
        _, test = stratified_split(load_items(cfg.items).items, cfg.dev_fraction, cfg.split_seed)
        assert not {f"{review}/{i.id}" for i in test} & set.union(*groups)


def test_score_makes_keeping_everything_worse_than_screening_well():
    assert ex.score("include", "unsure") == ex.score("include", "include") == 1
    assert ex.score("include", "exclude") == 0
    assert ex.score("exclude", "unsure") == ex.score("exclude", "include") == 0.5
    assert ex.score("exclude", "exclude") == 1


def test_answers_are_reused_and_spending_is_remembered(cases, tmp_path):
    data, fake, log = ex.load_data(), FakeClaude(), tmp_path / "a.jsonl"
    api = ex.Api(fake, log, 20)
    first = ex.Screener(api, data).decisions(ex.SEED_GUIDANCE, data.check)
    n = len(fake.screened)
    again = ex.Api(fake, log, 20)
    assert ex.Screener(again, data).decisions(ex.SEED_GUIDANCE, data.check) == first
    assert len(fake.screened) == n == len(data.check)
    assert again.spent == pytest.approx(api.spent) and api.spent > 0
    assert api.reserved == pytest.approx(0)


def test_cap_refuses_a_call_before_sending_it(cases, tmp_path):
    data, fake = ex.load_data(), FakeClaude()
    api = ex.Api(fake, tmp_path / "a.jsonl", 0.05)
    with pytest.raises(ex.BudgetExceeded):
        ex.Screener(api, data).decisions(ex.SEED_GUIDANCE, data.check)
    assert not fake.screened and api.problems


def test_labels_and_ids_are_never_sent_when_screening(cases, tmp_path):
    data, fake = ex.load_data(), FakeClaude()
    ex.Screener(ex.Api(fake, tmp_path / "a.jsonl", 20), data).decisions(ex.SEED_GUIDANCE, data.check[:1])
    sent = fake.screened[0]
    assert sent["messages"][0]["content"] == f"<record>\n{data.check[0].text}\n</record>"
    assert sent["model"] == ex.SCREEN_MODEL


@pytest.mark.parametrize(
    "reply",
    [
        message(text="not json"),
        message({"diagnosis": "", "guidance": "x" * (ex.MAX_GUIDANCE_CHARS + 1)}),
        message({"diagnosis": "", "guidance": "cut"}, stop_reason="max_tokens"),
        message({"diagnosis": "", "guidance": "bad"}, stop_reason="schema_enforcement_failed"),
    ],
)
def test_an_unusable_rewrite_keeps_the_current_guidance(tmp_path, reply):
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **_: Obj(reply)))
    proposer = ex.Proposer(ex.Api(client, tmp_path / "a.jsonl", 20), {"R": "# T\n\nC"})
    example = {
        "Inputs": {"review": "R", "record": "text"},
        "Generated Outputs": {"decision": "exclude", "confidence": 5, "rationale": "r"},
        "Feedback": "Wrong",
    }
    assert proposer.rewrite("current", [example]) == "current"


def test_rule_for_taking_a_prompt_further():
    def s(kept, ruled_out, failed=0):
        return {"kept": kept, "includes": 40, "ruled_out": ruled_out, "excludes": 60, "failed": failed}

    assert ex.worth_testing(s(30, 58), s(33, 58), s(20, 55), s(20, 52))[0]
    assert not ex.worth_testing(s(30, 58), s(32, 58), s(20, 55), s(20, 55))[0]  # gain too small
    assert not ex.worth_testing(s(30, 58), s(36, 58), s(20, 55), s(19, 55))[0]  # check got worse
    assert not ex.worth_testing(s(30, 58), s(36, 58), s(20, 55), s(24, 51))[0]  # keeps too much
    assert not ex.worth_testing(s(30, 58), s(36, 58), s(20, 55), s(24, 55, 1))[0]  # unanswered


def test_paid_phases_need_yes(cases, tmp_path, capsys):
    fake = FakeClaude()
    assert ex.main(["baseline"], client=fake, out=tmp_path / "out") == 2
    assert not fake.screened and "Add --yes" in capsys.readouterr().out


def test_whole_experiment_through_dspy(cases, tmp_path, monkeypatch, capsys):
    pytest.importorskip("dspy", reason="needs the optimize group: uv sync --group optimize")
    monkeypatch.setattr(ex, "MAX_METRIC_CALLS", 300)
    fake, out = FakeClaude(), tmp_path / "out"
    for phase in ("baseline", "optimize", "check"):
        assert ex.main([phase, "--yes"], client=fake, out=out) == 0
    result = json.loads((out / "result.json").read_text())
    assert result["complete"] and result["guidance"] == BETTER
    assert "Worth a fresh test" in capsys.readouterr().out
    # DSPy's own prompt format never reached the model.
    assert all(p["messages"][0]["content"].startswith("<record>\n") for p in fake.screened)
    rewrite = fake.rewrites[0]["messages"][0]["content"]
    assert "the team kept this record and it was lost" in rewrite and "Criteria of" in rewrite
    # The held-out review never reached the rewriter.
    assert not any(ex.CHECK_REVIEW in p["messages"][0]["content"] for p in fake.rewrites)


def test_a_search_cut_short_by_api_errors_is_marked_unusable(cases, tmp_path, capsys):
    pytest.importorskip("dspy", reason="needs the optimize group: uv sync --group optimize")
    fake, out = FakeClaude(), tmp_path / "out"
    assert ex.main(["baseline", "--yes"], client=fake, out=out) == 0
    working = fake.create

    def flaky(**params):
        if fake.rewrites and params["model"] == ex.SCREEN_MODEL:
            raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://example.test"))
        return working(**params)

    fake.messages.create = flaky
    assert ex.main(["optimize", "--yes"], client=fake, out=out) == 1
    assert "INCOMPLETE" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="incomplete"):
        ex.main(["check", "--yes"], client=fake, out=out)


def test_compare_changes_only_the_model(cases, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(ex, "REFLECT_MODEL", "unused")  # the same model as COMPARE_MODEL
    fake = FakeClaude()
    assert ex.main(["compare", "--yes"], client=fake, out=tmp_path / "out") == 0
    by_model = {}
    for params in fake.screened:
        rest = {k: v for k, v in params.items() if k != "model"}
        by_model.setdefault(params["model"], []).append(json.dumps(rest, sort_keys=True))
    assert set(by_model) == {ex.SCREEN_MODEL, ex.COMPARE_MODEL}
    assert sorted(by_model[ex.SCREEN_MODEL]) == sorted(by_model[ex.COMPARE_MODEL])
    assert "excludes ruled out fell by 0.0%" in capsys.readouterr().out
