"""The report end to end: real run folders made by the runner with a fake client."""

import json
import re
from html import unescape

import pytest
from fakes import FakeClient, answer, message, record_text

from fieldcheck import cli, report, runner
from fieldcheck.config import RunConfig
from fieldcheck.metrics import proportion
from fieldcheck.verdict import CANNOT_JUDGE, NOT_YET, SOLE, Policy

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

    def test_review_topic(self):
        assert report.review_topic("You are screening.\nReview topic: Small classes\n") == "Small classes"
        assert report.review_topic("Review topic: (not given)") == "" and report.review_topic("") == ""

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
        assert dev[1].loud and "about 6.2 percentage points" in dev[1].body and "73 includes" in dev[1].body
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
        # the cautious filter keeps Study 0 (excluded at confidence 4): 10 of 10, but too few to be sure
        assert data.verdict.mode == NOT_YET
        assert data.verdict.headline in text and data.verdict.one_line in text
        assert "◐ Promising, not shown" in text and "(cautious filter)" in text
        assert "Not the final score" in text and "mixes the dev split" in text  # split: all
        assert data.limitations[0].title == "This run mixes the dev and test splits, not the final score"
        assert "Small sample: only 10 included records" in text
        # disagreements show the record's own text, escaped
        assert "Study 0 on class size reduction &lt;b&gt;bold&lt;/b&gt;" in raw
        assert "<b>bold</b>" not in raw
        assert "Not it." in text and "Criterion 1" in text
        # no human baseline: say so plainly
        assert "There is no human-vs-human baseline" in text
        assert "Does Claude's confidence mean anything here?" in text and "out of a best possible" in text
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

    def test_what_left_points_to_governance(self, tmp_path):
        html = report.write_report(make_run(tmp_path, perfect))[0].read_text(encoding="utf-8")
        text = " ".join(html.split())
        assert "docs/GOVERNANCE.md" in text and "fieldcheck governance" in text
        assert "up to 29 days" in text  # the default batch mode
        (tmp_path / "s").mkdir()
        sync_run = make_run(tmp_path / "s", perfect, mode="sync")
        sync = report.write_report(sync_run)[0].read_text(encoding="utf-8")
        assert "up to 29 days" not in sync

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
        # the verdict gets the same second-rater figures the report shows
        assert data.evidence.baseline.rater2 == data.baseline.rater2_recall
        assert data.evidence.baseline.union == data.baseline.union_recall
        html = path.read_text(encoding="utf-8")
        assert "Your second rater agreed with your main label" in html
        assert "Your second rater and Claude together" in html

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
        assert "you asked for 90%" in out and "at least 35 includes" in out
        assert f"Report: {run / 'report.html'}" in out

    def test_second_screener_flag(self, tmp_path, capsys):
        run = make_run(tmp_path, misses_one)
        assert cli.main(["report", str(run), "--second-screener-recall", "0.1"]) == 0
        assert "Suitable to try as a second screener" in capsys.readouterr().out

    def test_resume_with_dry_run_is_refused(self, tmp_path, capsys):
        assert cli.main(["run", "--resume", str(tmp_path), "--dry-run"]) == 2
        assert "can't be used with --resume" in capsys.readouterr().out

    def test_validate_missing_file_is_a_plain_error(self, tmp_path, capsys):
        assert cli.main(["validate", str(tmp_path / "nope.csv")]) == 1
        assert capsys.readouterr().out.startswith("error: ")

    def test_missing_folder(self, tmp_path, capsys):
        assert cli.main(["report", str(tmp_path / "nope")]) == 1
        assert capsys.readouterr().out.startswith("error: ")

    def test_validate_says_what_the_test_split_could_show(self, tmp_path, capsys):
        write_items(tmp_path / "items.csv")  # 40 records, 10 includes: 7 in test
        assert cli.main(["validate", str(tmp_path / "items.csv")]) == 0
        out = capsys.readouterr().out
        assert "7 includes, so at best a recall low end of 65%" in out and "can't reach 95%" in out
        assert "73 includes with none missed (110 with one missed)" in out
        assert "if Claude misses at most 1" in cli.describe_power(110)

    def test_fraction(self):
        assert cli._fraction("95") == 0.95 and cli._fraction("95%") == 0.95 and cli._fraction("0.9") == 0.9
        assert cli._fraction("1%") == 0.01

    def test_redacted_copy_elsewhere(self, tmp_path, capsys):
        run = make_run(tmp_path, misses_one)
        out = tmp_path / "share" / "example.html"
        assert cli.main(["report", str(run), "--redact", "--out", str(out)]) == 0
        html = out.read_text(encoding="utf-8")
        assert "Study 0 on class size reduction" in html  # titles stay
        assert "Abstract 0 &amp; more." not in html and "Show the abstract" not in html
        assert "Not it." not in html  # Claude's reasons can quote the abstract
        assert "This copy leaves out the abstracts and Claude's written reasons" in html
        assert not (run / "report.html").exists()

    def _setup(self, tmp_path, monkeypatch):
        import anthropic

        write_items(tmp_path / "items.csv")
        (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
        (tmp_path / "config.yaml").write_text("items: items.csv\ncriteria: criteria.md\n", encoding="utf-8")
        client = FakeClient(perfect)
        client.base_url = "https://api.example.test"
        monkeypatch.setattr(anthropic, "Anthropic", lambda **kw: client)
        return client

    def test_declining_the_token_count_sends_nothing(self, tmp_path, monkeypatch, capsys):
        client = self._setup(tmp_path, monkeypatch)
        monkeypatch.setattr("builtins.input", lambda prompt="": "n")
        assert cli.main(["run", str(tmp_path / "config.yaml")]) == 1
        out = capsys.readouterr().out
        assert "sends the prompt and the text of 12 of the 12 records" in out
        assert "Cancelled. Nothing was sent." in out
        assert client.count_calls == 0 and client.batches_created == []

    def test_dry_run_is_offline_and_never_asks(self, tmp_path, monkeypatch, capsys):
        client = self._setup(tmp_path, monkeypatch)

        def no_input(prompt=""):
            raise AssertionError("a dry run must not ask to send anything")

        monkeypatch.setattr("builtins.input", no_input)
        assert cli.main(["run", str(tmp_path / "config.yaml"), "--dry-run"]) == 0
        out = capsys.readouterr().out
        assert "rough, made offline from text length" in out
        assert "What a real run would send: the text of 12 records" in out
        assert "Dry run: nothing left this machine." in out
        assert client.count_calls == 0 and client.batches_created == []


def test_every_request_refused_cannot_be_judged(tmp_path):
    def refuse(params):
        return {"type": "succeeded", "message": message(stop_reason="refusal", text="")}

    path, data = report.write_report(make_run(tmp_path, refuse))
    assert data.verdict.mode == CANNOT_JUDGE
    assert "10 of the 10 records your team included (100%) got no answer" in data.verdict.headline
    assert "Suitable" not in path.read_text(encoding="utf-8")


def test_changed_items_file_is_not_used(tmp_path):
    run = make_run(tmp_path, perfect, rater2=True)
    with open(tmp_path / "items.csv", "a", encoding="utf-8") as fh:
        fh.write('W99,"Title: new",exclude,exclude\n')
    _, data = report.write_report(run)
    assert any("nothing is taken from it" in n for n in data.notes)
    assert data.texts == {} and data.baseline is None and data.test_positives is None


def test_exported_copy_is_redacted_by_default_from_the_cli(tmp_path, capsys):
    run = make_run(tmp_path, misses_one)
    out = runner.export_run(run, tmp_path / "copy")
    assert cli.main(["report", str(out), "--out", str(tmp_path / "r.html")]) == 0
    assert "<blockquote>" not in (tmp_path / "r.html").read_text(encoding="utf-8")


def test_exported_copy_is_redacted_by_default(tmp_path):
    run = make_run(tmp_path, misses_one)
    out = runner.export_run(run, tmp_path / "copy")
    data = report.build(out)
    assert data.redacted and report.build(out, redact=False).redacted is False


def test_table_cells_are_escaped(tmp_path):
    data = report.build(make_run(tmp_path, perfect))
    row = report.table_row(data) | {"Review": "A | B"}
    line = report.markdown_table([row]).splitlines()[2]
    assert "A \\| B" in line and line.count(" | ") == len(report.TABLE_COLUMNS) - 1
