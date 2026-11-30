"""The comparison page end to end: run folders made by the runner with a fake client."""

import re
from html import unescape

import pytest
from fakes import FakeClient, answer, message, record_text

from fieldcheck import cli, comparison, runner
from fieldcheck.config import RunConfig
from fieldcheck.taxonomy import Code, write_codes

CRITERIA = "# Small classes\n\n## Criteria given to the screener\n\n1. Is the study about class size?\n"


@pytest.fixture
def case(tmp_path):
    rows = ["id,text,label"]
    for i in range(80):
        include = i % 4 == 0
        topic = "class size reduction" if include else "school meals"
        rows.append(
            f'W{i},"Title: Study {i} on {topic}\n\nAbstract: Text {i}.",{"include" if include else "exclude"}'
        )
    (tmp_path / "items.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
    return tmp_path


def screener(miss_every: int | None = None, everything: str | None = None):
    """Includes class-size records, but excludes every ``miss_every``-th of them."""

    def respond(params):
        text = record_text(params)
        number = int(re.search(r"Study (\d+) ", text).group(1))
        if everything:
            decision = everything
        elif "class size" in text:
            decision = "exclude" if miss_every and number % miss_every == 0 else "include"
        else:
            decision = "exclude"
        body = message(
            answer(decision, 5, ["Criterion 1"] if decision == "exclude" else []), model=params["model"]
        )
        return {"type": "succeeded", "message": body}

    return respond


def run(case, respond, **kw):
    cfg = RunConfig(
        name=kw.pop("name", "t"),
        items=case / "items.csv",
        criteria=case / "criteria.md",
        out_dir=case / "runs",
        split="test",
        **kw,
    )
    prepared = runner.prepare(cfg)
    folder = runner.RunDir.create(prepared, "https://api.example.test")
    runner.execute(FakeClient(respond), folder, prepared, echo=lambda _: None, sleep=lambda _: None)
    return folder.path


@pytest.fixture
def runs(case):
    haiku = run(case, screener(miss_every=8), model="claude-haiku-5-5")
    sonnet = run(case, screener(), model="claude-sonnet-5-5")
    steady = run(case, screener(miss_every=8), model="claude-haiku-5-5", purpose="stability")
    shaky = run(case, screener(everything="unsure"), model="claude-haiku-5-5", purpose="stability")
    return haiku, sonnet, steady, shaky


def test_comparison_puts_models_side_by_side(runs, case):
    haiku, sonnet, steady, shaky = runs
    c = comparison.build_comparison([sonnet, haiku, steady, shaky])
    assert c.models == ["claude-haiku-5-5", "claude-sonnet-5-5"]  # cheapest first
    h, s = c.totals
    assert s.recall.value == 1.0 and h.recall.value < 1.0
    assert h.served_by == {"claude-haiku-5-5": h.records}
    assert h.excludes > 0 and h.low_confidence_excludes == 0  # the fake answers at confidence 5
    pooled, per = c.pairs[0]
    assert pooled.only_a == 0 and pooled.only_b == h.recall.total - h.recall.successes
    stab, covered = c.stability["claude-haiku-5-5"]
    assert covered == ["t"] and stab.runs == 3
    assert stab.decision.successes == stab.decision.total  # the third run answered unsure to everything
    assert "claude-sonnet-5-5" not in c.stability


def test_failure_codes_are_checked_and_shown(runs, case):
    haiku, sonnet, *_ = runs
    c = comparison.build_comparison([haiku, sonnet])
    misses = c.misses[("t", "claude-haiku-5-5")]
    assert misses
    codes = [
        Code("t", p.id, "claude-haiku-5-5", "strict_reading", "intervention", "claude") for p in misses[1:]
    ]
    codes.append(Code("t", "W1", "claude-haiku-5-5", "misread", "design", "claude", "agree", "not a miss"))
    path = case / "codes.csv"
    write_codes(path, codes)
    c = comparison.build_comparison([haiku, sonnet], codes_path=path)
    assert c.coverage.uncoded == (("t", "claude-haiku-5-5", misses[0].id),)
    assert c.coverage.stale == (("t", "claude-haiku-5-5", "W1"),)
    assert c.tallies["claude-haiku-5-5"]["strict_reading"] == len(misses) - 1
    assert len(c.examples["strict_reading"]) == min(3, len(misses) - 1)
    html = unescape(comparison.render_comparison(c))
    assert "Incomplete." in html and "proposed by Claude" in html
    assert "Stricter reading than the team" in html


def test_totals_use_only_reviews_every_model_ran(case):
    a = run(case, screener(), model="claude-haiku-5-5")
    b = run(case, screener(), model="claude-sonnet-5-5")
    c_only = run(case, screener(), model="claude-haiku-5-5", name="other")
    c = comparison.build_comparison([a, b, c_only])
    assert c.common == ["t"] and c.totals[0].records == c.totals[1].records
    assert any("leave out other" in n for n in c.notes)


def test_two_main_runs_of_the_same_thing_are_refused(case):
    a = run(case, screener(), model="claude-haiku-5-5")
    b = run(case, screener(), model="claude-haiku-5-5")
    with pytest.raises(ValueError, match="two main test runs"):
        comparison.build_comparison([a, b])


def test_cli_writes_the_page(runs, tmp_path, capsys):
    out = tmp_path / "cmp.html"
    assert cli.main(["compare", *map(str, runs), "--out", str(out)]) == 0
    html = out.read_text(encoding="utf-8")
    assert "Does the cheaper model do the job?" in html and "<svg" in html
    assert "https://" not in re.sub(r'<a href="https://platform\.claude\.com[^"]*"', "", html).replace(
        "https://platform.claude.com/docs/en/about-claude/pricing", ""
    )  # no external requests besides the cited pricing link
    assert "Page:" in capsys.readouterr().out
    assert cli.main(["compare", str(tmp_path / "nope"), "--out", str(out)]) == 1


def test_failure_examples_spread_over_reviews(case):
    folders = [run(case, screener(miss_every=8), model="claude-haiku-5-5", name=n) for n in ("a", "b")]
    c = comparison.build_comparison(folders)
    codes = [
        Code(review, p.id, "claude-haiku-5-5", "strict_reading", "population", "claude")
        for (review, _), preds in c.misses.items()
        for p in preds
    ]
    assert len({c.review for c in codes}) == 2 and len(codes) >= 3
    path = case / "codes.csv"
    write_codes(path, codes)
    c = comparison.build_comparison(folders, codes_path=path)
    assert {e.code.review for e in c.examples["strict_reading"][:2]} == {"a", "b"}


def test_stability_reruns_with_another_prompt_are_left_out(case):
    main = run(case, screener(miss_every=8), model="claude-haiku-5-5")
    other = run(
        case, screener(), model="claude-haiku-5-5", purpose="stability", prompt_version="screening-v1"
    )
    c = comparison.build_comparison([main, other])
    assert c.stability == {} and any("different prompt" in n for n in c.notes)
