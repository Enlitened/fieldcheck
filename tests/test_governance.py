"""fieldcheck governance: a run's data-handling facts, read offline from its folder."""

import json
from pathlib import Path

from fieldcheck import cli, governance

EXAMPLES = Path(__file__).parent.parent / "examples"


def meta(**cfg):
    config = {"name": "my_review", "model": "claude-haiku-5-5", "effort": "medium", "mode": "batch"}
    config.update(cfg)
    return {
        "config": config,
        "prompt_version": "screening-v2",
        "prompt_sha256": "a" * 64,
        "items_sha256": "b" * 64,
        "endpoint": "https://api.anthropic.com",
        "preflight_records": 20,
        "created": "2026-12-01T10:00:00+11:00",
    }


SUMMARY = {
    "served_by_other_model": 0,
    "cost_usd": 0.0231,
    "what_left_this_machine": {"records_sent": 250, "fields_sent": ["text"]},
}


def test_batch_run_lists_each_batch_to_delete():
    batches = [{"id": "msgbatch_1"}, {"id": "msgbatch_2"}]
    f = governance.run_facts("run1", meta(), SUMMARY, batches, planned=253)
    assert f.records_sent == 250 and f.records_planned == 253 and f.records_counted == 20
    md = governance.render_markdown(f)
    assert "ant messages:batches delete --message-batch-id msgbatch_1" in md
    assert "ant messages:batches delete --message-batch-id msgbatch_2" in md
    assert "29 days" in md and "**not** covered by a zero data retention" in md
    assert "| Records sent | 250 |" in md
    assert "| Cost (estimated) | $0.02 |" in md


def test_labels_and_ids_are_listed_as_never_sent():
    md = governance.render_markdown(governance.run_facts("r", meta(), SUMMARY, [], 1))
    assert "record ids" in md and "your team's labels" in md
    assert "| Fields sent per record | text, with the instructions and your criteria |" in md


def test_region_follows_the_config():
    unset = governance.render_markdown(governance.run_facts("r", meta(), SUMMARY, [], 1))
    us = governance.render_markdown(governance.run_facts("r", meta(inference_geo="us"), SUMMARY, [], 1))
    glob = governance.render_markdown(governance.run_facts("r", meta(inference_geo="global"), SUMMARY, [], 1))
    assert "workspace's default applied" in unset
    assert "US only" in us and "1.1 times" in us
    assert "US, Europe, Asia and Australia" in glob


def test_sync_run_has_no_batches_and_notes_fallback_for_sonnet():
    f = governance.run_facts("r", meta(mode="sync", model="claude-sonnet-5-5"), SUMMARY, None, 1)
    md = governance.render_markdown(f)
    assert "direct Messages API calls" in md and "zero data retention agreement" in md
    assert "server-side fallback" in md
    assert "batches delete" not in md
    haiku = governance.render_markdown(governance.run_facts("r", meta(mode="sync"), SUMMARY, None, 1))
    assert "server-side fallback" not in haiku


def test_unfinished_run_says_so():
    md = governance.render_markdown(governance.run_facts("r", meta(), None, [{"id": "msgbatch_1"}], 10))
    assert "not recorded (the run hasn't finished)" in md
    assert "Cost (estimated)" not in md


def test_batch_run_without_batch_ids():
    md = governance.render_markdown(governance.run_facts("r", meta(), SUMMARY, None, 1))
    assert "no `batches.json`" in md
    empty = governance.render_markdown(governance.run_facts("r", meta(), SUMMARY, [], 1))
    assert "No batch was submitted." in empty


def test_reads_a_committed_example_offline():
    f = governance.load_facts(EXAMPLES / "van-der-valk-2021-test-v2")
    assert f.exported and f.model == "claude-haiku-5-5" and f.mode == "batch"
    assert f.records_sent == f.records_planned == 253
    assert f.fields_sent == ("text",)
    assert not f.batches_known  # exported copies leave out batch ids


def test_cli_writes_markdown(tmp_path, capsys):
    run = tmp_path / "run"
    run.mkdir()
    (run / "config.json").write_text(json.dumps(meta(inference_geo="us")), encoding="utf-8")
    (run / "summary.json").write_text(json.dumps(SUMMARY), encoding="utf-8")
    (run / "plan.json").write_text(json.dumps([{}] * 250), encoding="utf-8")
    (run / "batches.json").write_text(json.dumps([{"id": "msgbatch_x"}]), encoding="utf-8")
    out = tmp_path / "facts.md"
    assert cli.main(["governance", str(run), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text.startswith("### Run facts: my_review")
    assert "msgbatch_x" in text and "US only" in text
    assert cli.main(["governance", str(run)]) == 0
    assert "msgbatch_x" in capsys.readouterr().out


def test_cli_rejects_a_folder_that_is_not_a_run(tmp_path, capsys):
    assert cli.main(["governance", str(tmp_path)]) == 1
    assert "not a fieldcheck run folder" in capsys.readouterr().out


def test_every_example_renders():
    folders = sorted(p.parent for p in EXAMPLES.glob("*/config.json"))
    assert folders
    for folder in folders:
        f = governance.load_facts(folder)
        rows = (folder / "predictions.csv").read_text(encoding="utf-8").count("\n") - 1
        assert f.records_sent == f.records_planned == rows, folder.name
        md = governance.render_markdown(f)
        assert md.startswith(f"### Run facts: {f.name}"), folder.name
        assert f"| Records sent | {rows:,} |" in md, folder.name


def test_fallback_models_match_the_runner():
    from fieldcheck import runner

    assert governance.FALLBACK_MODELS == runner.FALLBACK_MODELS


def test_preflight_sample_matches_the_runner():
    from fieldcheck import runner

    assert governance.PREFLIGHT_SAMPLE == runner.ESTIMATE_SAMPLE


def test_facts_from_a_config_before_any_run(tmp_path, monkeypatch, capsys):
    import anthropic
    from test_report import CRITERIA, write_items

    def no_client(**kw):
        raise AssertionError("governance must not create an API client")

    monkeypatch.setattr(anthropic, "Anthropic", no_client)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)
    write_items(tmp_path / "items.csv")
    (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
    (tmp_path / "config.yaml").write_text(
        "name: my_review\nitems: items.csv\ncriteria: criteria.md\nsplit: dev\n", encoding="utf-8"
    )
    assert cli.main(["governance", str(tmp_path / "config.yaml")]) == 0
    md = capsys.readouterr().out
    assert md.startswith("### Planned run facts: my_review")
    assert "Nothing has been sent yet." in md
    assert "| Will be sent to | https://api.anthropic.com |" in md
    assert "the text of 12 of those records, for the free token count" in md
    assert "Records the run will send | 12 (dev split)" in md
    assert "ant messages:batches delete" not in md
    assert "from the config file" in md
    assert not (tmp_path / "runs").exists()
