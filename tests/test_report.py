"""The report end to end: real run folders made by the runner with a fake client."""

import json
import re
from html import unescape

import pytest
from fakes import FakeClient, answer, message, record_text

from fieldcheck import cli, report, runner
from fieldcheck.config import RunConfig
from fieldcheck.metrics import proportion
from fieldcheck.verdict import FIRST_PASS, SOLE, Policy

CRITERIA = "# Small classes\n\n## Criteria given to the screener\n\n1. Is the study about class size?\n"


def write_items(path, n=40, rater2=False):
    rows = ["id,text,label" + (",label_rater2" if rater2 else "")]
    for i in range(n):
        include = i % 4 == 0
        topic = "class size reduction" if include else "school meals"
        text = f'"Title: Study {i} on {topic} <b>bold</b>\n\nAbstract: Abstract {i} & more."'
        label = "include" if include else "exclude"
        extra = "," + ("exclude" if i % 8 == 0 else label) if rater2 else ""
        rows.append(f"W{i},{text},{label}{extra}")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")


def make_run(tmp_path, respond, rater2=False, **kw):
    write_items(tmp_path / "items.csv", rater2=rater2)
    (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
    kw.setdefault("split", "all")  # every record scored, so the planted miss is always in
    cfg = RunConfig(
        name="t",
        items=tmp_path / "items.csv",
        criteria=tmp_path / "criteria.md",
        out_dir=tmp_path / "runs",
        **kw,
    )
    client = FakeClient(respond)
    prepared = runner.prepare(cfg)
    run = runner.RunDir.create(prepared, "https://api.example.test")
    runner.execute(client, run, prepared, echo=lambda _: None, sleep=lambda _: None)
    return run.path


def misses_one(params):
    """Includes every class-size record except Study 0, which it confidently excludes."""
    text = record_text(params)
    if "Study 0 " in text:
        return {"type": "succeeded", "message": message(answer("exclude", 4, ["Criterion 1"], "Not it."))}
    if "Study 4 " in text:
        return {"type": "succeeded", "message": message(answer("unsure", 3))}
    inc = "class size" in text
    return {"type": "succeeded", "message": message(answer("include" if inc else "exclude", 5))}


def perfect(params):
    inc = "class size" in record_text(params)
    return {"type": "succeeded", "message": message(answer("include" if inc else "exclude", 5))}


class TestPureHelpers:
    def test_model_label(self):
        assert report.model_label("claude-haiku-5-5") == "Claude Haiku 5.5"
        assert report.model_label("claude-opus-5-5-20261001") == "Claude Opus 5.5"
        assert report.model_label("something-else") == "something-else"

    def test_shorten_path(self):
        assert report.shorten_path("/home/ann/dev/x.csv", home="/home/ann") == "~/dev/x.csv"
        assert report.shorten_path("/data/x.csv", home="/home/ann") == "/data/x.csv"

    def test_limitations_always_present(self):
        kw = dict(has_baseline=False, model="claude-haiku-5-5", effort="medium", prompt_version="v1")
        dev = report.limitations(split="dev", positives=16, policy=Policy(), **kw)
        titles = [lim.title for lim in dev]
        assert titles[0] == "This is the dev split, not the final score" and dev[0].loud
        assert any("seen these records" in t for t in titles)
        assert "Results may not carry over" in titles
        assert dev[1].loud and "about 6 percentage points" in dev[1].body and "73 includes" in dev[1].body
        untested = dev[-1].points
        assert any("second-rater" in p for p in untested) and any("Repeat runs" in p for p in untested)

        test = report.limitations(split="test", positives=200, policy=Policy(), **kw | {"has_baseline": True})
        assert not test[0].loud and not test[1].loud
        assert not any("second-rater" in p for p in test[-1].points)
        assert any("seen these records" in lim.title for lim in test)

    def test_strip_svg(self):
        svg = report.recall_strip_svg([("A <x>", proportion(12, 16))], Policy())
        assert svg.startswith("<svg") and "A &lt;x&gt;" in svg
        assert "Your target 95%" in svg and "Second screener 80%" in svg
        assert "75%" in svg


class TestReport:
    def test_end_to_end(self, tmp_path):
        run = make_run(tmp_path, misses_one)
        path, data = report.write_report(run)
        raw = " ".join(path.read_text(encoding="utf-8").split())  # template line breaks don't matter
        text = unescape(raw)
        assert path == run / "report.html"

        # 9 of 10 includes kept with unsure sent to a person (low end 59.6%), 8 of 10 alone.
        assert (data.routed.recall.successes, data.routed.recall.total) == (9, 10)
        assert data.alone.recall.successes == 8
        assert data.verdict.is_provisional
        assert data.verdict.headline in text and data.verdict.one_line in text
        assert "Not the final score" in text and "mixes the dev split" in text  # split: all
        assert data.limitations[0].title == "This run mixes the dev and test splits, not the final score"
        assert "Small sample: only 10 included records" in text
        # disagreements show the record's own text, escaped
        assert "Study 0 on class size reduction &lt;b&gt;bold&lt;/b&gt;" in raw
        assert "<b>bold</b>" not in raw
        assert "Not it." in text and "Criterion 1" in text
        # no human baseline: say so plainly
        assert "There is no human-vs-human baseline" in text
        # every limitation, what left the machine, and the appendix
        for phrase in ("seen these records", "What wasn't tested", "https://api.example.test", "Prompt hash"):
            assert phrase in text
        assert json.loads((run / "config.json").read_text())["prompt_sha256"] in text
        assert "Every one of the" in text  # all answered

    def test_self_contained(self, tmp_path):
        html = report.write_report(make_run(tmp_path, perfect))[0].read_text(encoding="utf-8")
        assert not re.search(r"<(script|img|iframe)[^>]+src=", html)
        assert "<link" not in html and "@import" not in html and "url(" not in html
        assert html.count("<script>") == 1  # only the inline print helper

    def test_no_home_folder_in_report(self, tmp_path, monkeypatch):
        monkeypatch.setattr(report.Path, "home", classmethod(lambda cls: tmp_path))
        html = report.write_report(make_run(tmp_path, perfect))[0].read_text(encoding="utf-8")
        assert str(tmp_path) not in html

    def test_test_split_perfect_run(self, tmp_path):
        _, data = report.write_report(make_run(tmp_path, perfect, split="test"), recall_target=0.5)
        # 7 of 7 test includes: low end 64.6%, above a 50% target
        assert data.verdict.mode == SOLE
        assert not any("test split" in p for p in data.verdict.provisional)

    def test_recall_target_from_config(self, tmp_path):
        _, data = report.write_report(make_run(tmp_path, perfect, split="test", recall_target=0.5))
        assert data.policy.recall_target == 0.5
        assert data.policy.second_screener_recall == 0.5  # the default bar never sits above the target

    def test_contradictory_bars_are_refused(self, tmp_path):
        with pytest.raises(ValueError, match="second-screener"):
            report.write_report(make_run(tmp_path, perfect), recall_target=0.7, second_screener_recall=0.9)

    def test_human_baseline(self, tmp_path):
        path, data = report.write_report(make_run(tmp_path, perfect, rater2=True))
        assert data.baseline is not None and data.baseline.n == len(data.preds)
        html = path.read_text(encoding="utf-8")
        assert "Your two raters agreed" in html

    def test_unanswered_and_fallback(self, tmp_path):
        def respond(params):
            text = record_text(params)
            if "Study 1 " in text:
                return {"type": "succeeded", "message": message(stop_reason="refusal", text="")}
            if "Study 2 " in text:
                return {"type": "succeeded", "message": message(answer("exclude", 5), model="claude-other")}
            return perfect(params)

        path, data = report.write_report(make_run(tmp_path, respond))
        html = path.read_text(encoding="utf-8")
        assert data.unanswered == {"refused": 1}
        assert "Refused (Claude declined to answer)" in html
        assert [p.id for p in data.fallbacks] == ["W2"]
        assert "1 answer came from a different model" in html

    def test_items_file_gone(self, tmp_path):
        run = make_run(tmp_path, perfect)
        (tmp_path / "items.csv").unlink()
        _, data = report.write_report(run)
        assert any("wasn't found" in n for n in data.notes)

    def test_items_file_changed(self, tmp_path):
        run = make_run(tmp_path, perfect)
        with open(tmp_path / "items.csv", "a", encoding="utf-8") as fh:
            fh.write('W99,"Title: new",exclude\n')
        _, data = report.write_report(run)
        assert any("has changed" in n for n in data.notes)

    def test_not_a_run_folder(self, tmp_path):
        with pytest.raises(ValueError, match="missing config.json"):
            report.build(tmp_path)


class TestCli:
    def test_report_command(self, tmp_path, capsys):
        run = make_run(tmp_path, misses_one)
        assert cli.main(["report", str(run), "--recall-target", "90%"]) == 0
        out = capsys.readouterr().out
        assert out.startswith("Verdict (provisional): ")
        assert "your 90% target" in out
        assert f"Report: {run / 'report.html'}" in out

    def test_second_screener_flag(self, tmp_path, capsys):
        run = make_run(tmp_path, misses_one)
        assert cli.main(["report", str(run), "--second-screener-recall", "0.1"]) == 0
        assert "Suitable as a second screener" in capsys.readouterr().out

    def test_missing_folder(self, tmp_path, capsys):
        assert cli.main(["report", str(tmp_path / "nope")]) == 1
        assert capsys.readouterr().out.startswith("error: ")

    def test_fraction(self):
        assert cli._fraction("95") == 0.95 and cli._fraction("95%") == 0.95 and cli._fraction("0.9") == 0.9


def test_first_pass_on_a_weak_run(tmp_path):
    _, data = report.write_report(make_run(tmp_path, misses_one))
    assert data.verdict.mode == FIRST_PASS
