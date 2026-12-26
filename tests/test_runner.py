import csv
import json
import math
from pathlib import Path

import anthropic
import httpx2
import pytest
from fakes import FakeClient, answer, message, record_text

from fieldcheck import runner
from fieldcheck.config import RunConfig

CRITERIA = "# Small classes\n\n## Criteria given to the screener\n\n1. Is the study about class size?\n"
ENDPOINT = "https://api.example.test"


@pytest.fixture
def case(tmp_path):
    rows = ["id,text,label,secret_note"]
    for n in range(40):
        include = n % 4 == 0
        topic = "class size reduction" if include else "school meals"
        rows.append(f"W{n},Title: Study {n} on {topic},{'include' if include else 'exclude'},note{n}")
    (tmp_path / "items.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
    return tmp_path


def make_cfg(case, **kw):
    kw.setdefault("split", "all")
    return RunConfig(
        name="t", items=case / "items.csv", criteria=case / "criteria.md", out_dir=case / "runs", **kw
    )


def by_topic(params):
    """A perfect screener: include exactly the class-size records."""
    inc = "class size" in record_text(params)
    return {"type": "succeeded", "message": message(answer("include" if inc else "exclude", 5))}


def start(client, cfg):
    prepared = runner.prepare(cfg)
    run = runner.RunDir.create(prepared, ENDPOINT)
    return run, prepared


def read_predictions(run):
    with open(run.path / "predictions.csv", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def no_sleep(_):
    pass


class TestRequests:
    def test_params(self, case):
        cfg = make_cfg(case, effort="low")
        p = runner.build_params(cfg, "SYSTEM", "Title: x")
        assert p["system"] == [{"type": "text", "text": "SYSTEM", "cache_control": {"type": "ephemeral"}}]
        assert p["messages"] == [{"role": "user", "content": "<record>\nTitle: x\n</record>"}]
        assert p["thinking"] == {"type": "adaptive"}
        assert p["output_config"]["effort"] == "low"
        assert p["output_config"]["format"]["type"] == "json_schema"
        assert "inference_geo" not in p and "temperature" not in p
        assert runner.build_params(make_cfg(case, inference_geo="us"), "S", "x")["inference_geo"] == "us"

    def test_only_record_text_leaves_the_machine(self, case):
        client = FakeClient(by_topic)
        run, prepared = start(client, make_cfg(case))
        runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        sent = json.dumps(client.batches_created)
        assert "W1," not in sent and '"W1"' not in sent
        for r in client.batches_created[0]:
            assert set(r) == {"custom_id", "params"}
            assert r["custom_id"].startswith("i") and "W" not in r["custom_id"]
            assert "secret_note" not in json.dumps(r) and "note" not in record_text(r["params"])


class TestSelection:
    def test_limit_is_deterministic_and_keeps_file_order(self, case):
        prepared_a = runner.prepare(make_cfg(case, limit=10))
        prepared_b = runner.prepare(make_cfg(case, limit=10))
        ids = [p.item_id for p in prepared_a.plan]
        assert ids == [p.item_id for p in prepared_b.plan]
        assert len(ids) == 10
        assert ids == sorted(ids, key=lambda i: int(i[1:]))

    def test_dev_split_only(self, case):
        prepared = runner.prepare(make_cfg(case, split="dev"))
        assert {p.split for p in prepared.plan} == {"dev"}
        assert len(prepared.plan) == 12  # 30% of 40, stratified


class TestEstimate:
    def test_counts_a_sample_and_brackets_the_cost(self, case):
        client = FakeClient()
        prepared = runner.prepare(make_cfg(case))
        est = runner.estimate_cost(client, prepared, sample_size=5)
        assert client.count_calls == 6  # the fixed prompt plus five records
        assert est.n_items == 40
        assert 0 < est.estimate_usd < est.ceiling_usd
        text = runner.describe_estimate(prepared, est, ENDPOINT)
        assert "40 (dev 12, test 28; 10 human includes)" in text
        assert "Item ids, human labels and other columns are not sent." in text
        assert "~300 tokens each (measured on earlier" in text  # Haiku at medium is measured

    def test_says_when_the_output_length_is_only_a_guess(self, case):
        client = FakeClient()
        for cfg, words in (
            (make_cfg(case, effort="max"), "a guess"),
            (make_cfg(case, output_tokens_guess=999), "your setting"),
        ):
            prepared = runner.prepare(cfg)
            est = runner.estimate_cost(client, prepared, sample_size=2)
            assert words in runner.describe_estimate(prepared, est, ENDPOINT)


class TestBatchRun:
    def test_end_to_end(self, case):
        client = FakeClient(by_topic, polls_before_end=2)
        run, prepared = start(client, make_cfg(case))
        lines = []
        summary = runner.execute(client, run, prepared, echo=lines.append, sleep=no_sleep)

        assert len(client.batches_created) == 1
        assert summary["statuses"] == {"ok": 40}
        assert summary["agreement"]["recall"][0] == 1.0
        assert summary["agreement"]["specificity"][0] == 1.0
        assert summary["usage"]["output_tokens"] == 40 * 200
        assert summary["what_left_this_machine"]["fields_sent"] == ["text"]
        assert summary["cost_usd"] > 0
        rows = read_predictions(run)
        assert [r["id"] for r in rows] == [f"W{n}" for n in range(40)]
        assert all(r["decision"] == r["label"] for r in rows)
        assert run.read_json("batches.json")[0]["status"] == "collected"
        assert any("finished (ended)" in line for line in lines)
        for name in ("config.json", "prompt.txt", "request_example.json", "plan.json", "summary.json"):
            assert (run.path / name).exists()

    def test_resume_retries_only_temporary_failures(self, case):
        attempts = {}

        def flaky(params):
            text = record_text(params)
            attempts[text] = attempts.get(text, 0) + 1
            if "Study 3 " in text:
                return {
                    "type": "errored",
                    "error": {"type": "error", "error": {"type": "invalid_request_error", "message": "bad"}},
                }
            if "Study 5 " in text and attempts[text] == 1:
                return {"type": "errored", "error": {"type": "error", "error": {"type": "overloaded_error"}}}
            if "Study 7 " in text and attempts[text] == 1:
                return {"type": "expired"}
            return by_topic(params)

        client = FakeClient(flaky)
        run, prepared = start(client, make_cfg(case))
        # The first attempt and its one automatic retry both happen inside execute().
        summary = runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        assert len(client.batches_created) == 2
        retried = sorted(record_text(r["params"]) for r in client.batches_created[1])
        assert len(retried) == 2 and "Study 5 " in retried[0] + retried[1] and "Study 7 " in "".join(retried)
        assert summary["statuses"] == {"ok": 39, "rejected": 1}
        assert summary["retryable"] == 0

        # Nothing left to retry: resuming sends nothing new.
        run2, prepared2 = runner.load_run(run.path)
        runner.execute(client, run2, prepared2, echo=no_sleep, sleep=no_sleep)
        assert len(client.batches_created) == 2

    def test_resume_collects_a_batch_still_in_flight(self, case):
        client = FakeClient(by_topic, polls_before_end=3)
        run, prepared = start(client, make_cfg(case))

        def interrupt(_):
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            runner.execute(client, run, prepared, echo=no_sleep, sleep=interrupt)
        assert run.read_json("batches.json")[0]["status"] == "submitted"

        run2, prepared2 = runner.load_run(run.path)
        summary = runner.execute(client, run2, prepared2, echo=no_sleep, sleep=no_sleep)
        assert len(client.batches_created) == 1  # picked up, not resubmitted
        assert summary["statuses"] == {"ok": 40}

    def test_load_run_refuses_changed_items(self, case):
        client = FakeClient()
        run, _ = start(client, make_cfg(case))
        with open(case / "items.csv", "a", encoding="utf-8") as fh:
            fh.write("W99,Title: new,exclude,x\n")
        with pytest.raises(ValueError, match="has changed"):
            runner.load_run(run.path)


class TestDirectRun:
    def test_haiku_uses_plain_messages(self, case):
        client = FakeClient(by_topic)
        run, prepared = start(client, make_cfg(case, mode="sync", limit=5))
        summary = runner.execute(client, run, prepared, echo=no_sleep)
        assert summary["statuses"] == {"ok": 5}
        assert all("fallbacks" not in c for c in client.direct_calls)

    def test_opus_and_sonnet_ask_for_server_side_fallbacks(self, case):
        for model in ("claude-opus-5-5", "claude-sonnet-5-5"):
            client = FakeClient(
                lambda p: {"type": "succeeded", "message": message(answer(), model="claude-opus-5")}
            )
            run, prepared = start(client, make_cfg(case, mode="sync", limit=3, model=model))
            summary = runner.execute(client, run, prepared, echo=no_sleep)
            asked = [(c["fallbacks"], c["betas"]) for c in client.direct_calls]
            assert asked == [("default", [runner.FALLBACK_BETA])] * 3
            assert summary["served_by_other_model"] == 3

    def test_connection_errors_are_recorded_then_retried(self, case):
        failures = {}

        def respond(params):
            # The first record fails twice: once on the first attempt, once on the
            # automatic retry. It is left for --resume.
            text = record_text(params)
            failures.setdefault("text", text)
            if text == failures["text"] and failures.get("n", 0) < 2:
                failures["n"] = failures.get("n", 0) + 1
                raise anthropic.APIConnectionError(request=httpx2.Request("POST", ENDPOINT))
            return by_topic(params)

        client = FakeClient(respond)
        run, prepared = start(client, make_cfg(case, mode="sync", limit=4))
        summary = runner.execute(client, run, prepared, echo=no_sleep)
        assert summary["statuses"] == {"ok": 3, "errored": 1}
        assert len(client.direct_calls) == 5  # four, plus one retry
        summary = runner.execute(client, *runner.load_run(run.path), echo=no_sleep)
        assert summary["statuses"] == {"ok": 4}


class TestInterpret:
    def ok(self, **kw):
        return {"custom_id": "i1", "result": {"type": "succeeded", "message": message(answer(), **kw)}}

    def test_ok(self):
        o = runner.interpret(self.ok())
        assert o.status == "ok" and o.answer.decision == "include" and o.usage.output_tokens == 200

    def test_refusal_keeps_its_category(self):
        o = runner.interpret(
            self.ok(stop_reason="refusal", stop_details={"type": "refusal", "category": "bio"})
        )
        assert (o.status, o.detail, o.answer) == ("refused", "category: bio", None)

    def test_truncated_and_invalid(self):
        assert runner.interpret(self.ok(stop_reason="max_tokens")).status == "truncated"
        bad = {"custom_id": "i1", "result": {"type": "succeeded", "message": message(text="{oops")}}
        assert runner.interpret(bad).status == "invalid_output"

    @pytest.mark.parametrize(
        "result,status",
        [
            (
                {"type": "errored", "error": {"type": "error", "error": {"type": "invalid_request_error"}}},
                "rejected",
            ),
            ({"type": "errored", "error": {"type": "error", "error": {"type": "api_error"}}}, "errored"),
            ({"type": "errored", "error": {"type": "invalid_request_error", "message": "x"}}, "rejected"),
            ({"type": "expired"}, "expired"),
            ({"type": "canceled"}, "canceled"),
            ({"type": "weird"}, "errored"),
        ],
    )
    def test_failures(self, result, status):
        assert runner.interpret({"custom_id": "i1", "result": result}).status == status


class TestM3Fixes:
    def test_limited_all_split_draws_from_dev_and_test(self, case):
        cfg = make_cfg(case, split="all", limit=20)
        splits = {split for _, split in runner.select_items(cfg, runner.load_items(cfg.items).items)}
        assert splits == {"dev", "test"}

    def test_connection_errors_never_left_the_machine(self, case):
        def respond(params):
            if "Study 1 " in record_text(params):
                return {"type": "errored", "error": {"type": "connection_error", "message": "offline"}}
            return by_topic(params)

        client = FakeClient(respond)
        run, prepared = start(client, make_cfg(case))
        summary = runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        assert summary["what_left_this_machine"]["records_sent"] == 39

    def test_dated_snapshot_is_not_a_fallback(self, case):
        client = FakeClient(
            lambda p: {"type": "succeeded", "message": message(answer(), model="claude-haiku-5-5-20261001")}
        )
        run, prepared = start(client, make_cfg(case, limit=3))
        summary = runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        assert summary["served_by_other_model"] == 0

    def test_preflight_says_what_the_estimate_sends(self, case):
        prepared = runner.prepare(make_cfg(case))
        text = runner.describe_preflight(prepared, ENDPOINT)
        assert "the text of 20 of the 40 records" in text and "not sent" in text


class TestReviewFixes:
    def test_line_separators_inside_answers_dont_break_the_log(self, case):
        def respond(params):
            return {"type": "succeeded", "message": message(answer(rationale="a\u2028b\u2029c"))}

        client = FakeClient(respond)
        run, prepared = start(client, make_cfg(case))
        runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        assert len(run.latest_results()) == 40

    def test_cut_off_last_line_is_skipped(self, case):
        client = FakeClient(by_topic)
        run, prepared = start(client, make_cfg(case))
        runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
        with open(run.path / "responses.jsonl", "a", encoding="utf-8") as fh:
            fh.write('{"custom_id": "i00001", "resu')
        assert len(run.all_results()) == 40

    def test_resume_refuses_a_changed_prompt_or_endpoint(self, case):
        client = FakeClient(by_topic)
        run, _ = start(client, make_cfg(case))
        with pytest.raises(ValueError, match="endpoint"):
            runner.load_run(run.path, endpoint="https://elsewhere.test")
        runner.load_run(run.path, endpoint=ENDPOINT)  # the same endpoint is fine
        (run.path / "prompt.txt").write_text("something else", encoding="utf-8")
        with pytest.raises(ValueError, match="prompt.txt has changed"):
            runner.load_run(run.path)

    def test_declining_on_resume_sends_nothing_new(self, case):
        client = FakeClient(by_topic)
        run, prepared = start(client, make_cfg(case))
        asked = []
        runner.execute(
            client, run, prepared, echo=no_sleep, sleep=no_sleep, confirm=lambda n: asked.append(n)
        )
        assert asked == [40] and client.batches_created == []

    def test_empty_split_is_refused_before_anything_is_sent(self, tmp_path):
        (tmp_path / "items.csv").write_text("id,text,label\nA,one,include\nB,two,exclude\n", encoding="utf-8")
        (tmp_path / "criteria.md").write_text(CRITERIA, encoding="utf-8")
        cfg = RunConfig(name="t", items=tmp_path / "items.csv", criteria=tmp_path / "criteria.md")
        with pytest.raises(ValueError, match="dev split .* has no items"):
            runner.prepare(cfg)

    def test_preflight_count_is_recorded(self, case):
        prepared = runner.prepare(make_cfg(case))
        run = runner.RunDir.create(prepared, ENDPOINT, preflight_records=20)
        assert run.read_json("config.json")["preflight_records"] == 20

    def test_undefined_numbers_are_null_in_json(self):
        assert runner._r4(math.nan) is None and runner._r4(0.123456) == 0.1235


def test_dev_overlap_finds_test_records_used_in_an_earlier_dev_run(case):
    client = FakeClient(by_topic)
    dev_run, dev_prepared = start(client, make_cfg(case, split="dev"))
    test_prepared = runner.prepare(make_cfg(case, split="test"))
    assert runner.dev_overlap(test_prepared) == set()  # planned but never sent: nothing used yet
    runner.execute(client, dev_run, dev_prepared, echo=no_sleep, sleep=no_sleep)
    assert runner.dev_overlap(test_prepared) == set()  # same file, same split: clean
    # the file changes: dropping rows shrinks each group's dev share, so some dev records move to test
    lines = (case / "items.csv").read_text(encoding="utf-8").splitlines()
    (case / "items.csv").write_text("\n".join(lines[:21]) + "\n", encoding="utf-8")
    moved = runner.dev_overlap(runner.prepare(make_cfg(case, split="test")))
    dev_ids = {p["item_id"] for p in dev_run.read_json("plan.json")}
    assert moved and moved <= dev_ids


def test_export_drops_quoted_text_and_rebuilds(case, tmp_path):
    from fieldcheck import report

    client = FakeClient(by_topic)
    run, prepared = start(client, make_cfg(case))
    runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    out = runner.export_run(run.path, tmp_path / "shared" / "run")
    assert sorted(p.name for p in out.iterdir()) == [
        "config.json",
        "plan.json",
        "predictions.csv",
        "prompt.txt",
        "summary.json",
    ]
    meta = json.loads((out / "config.json").read_text())
    assert not meta["config"]["items"].startswith("/")
    assert "Because." not in (out / "predictions.csv").read_text()
    original, copy = report.build(run.path), report.build(out)
    assert copy.verdict == original.verdict and copy.texts  # same verdict; items found via the relative path
    with pytest.raises(ValueError, match="isn't empty"):
        runner.export_run(run.path, out)


def test_rescoring_a_test_split_is_flagged(case):
    client = FakeClient(by_topic)
    run, prepared = start(client, make_cfg(case, split="test"))
    runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    dev_used, test_used = runner.earlier_exposure(runner.prepare(make_cfg(case, split="test")))
    assert dev_used == set() and test_used == {p.item_id for p in prepared.plan}


def test_another_model_on_the_same_frozen_prompt_is_not_a_rescore(case):
    client = FakeClient(by_topic)
    run, prepared = start(client, make_cfg(case, split="test"))
    runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    other = runner.prepare(make_cfg(case, split="test", model="claude-sonnet-5-5"))
    assert runner.earlier_exposure(other) == (set(), set())
    # a different prompt is not clean, whichever model scored it first
    changed = runner.prepare(
        make_cfg(case, split="test", model="claude-sonnet-5-5", prompt_version="screening-v1")
    )
    assert runner.earlier_exposure(changed)[1] == {p.item_id for p in prepared.plan}


def test_append_repairs_a_cut_off_line_first(case):
    client = FakeClient(by_topic)
    run, prepared = start(client, make_cfg(case, limit=3))
    runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    with open(run.path / "responses.jsonl", "a", encoding="utf-8") as fh:
        fh.write('{"custom_id": "i00001", "resu')  # interrupted write
    run.append_results([{"custom_id": "i00002", "result": {"type": "expired"}}])
    results = run.all_results()  # would raise if the fragment were left mid-file
    assert len(results) == 4 and results[-1]["custom_id"] == "i00002"


def test_exported_copy_cannot_be_resumed(case, tmp_path):
    client = FakeClient(by_topic)
    run, prepared = start(client, make_cfg(case, limit=3))
    runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    out = runner.export_run(run.path, tmp_path / "copy")
    with pytest.raises(ValueError, match="exported copy"):
        runner.load_run(out)


def test_export_refuses_an_unfinished_run(case, tmp_path):
    client = FakeClient(by_topic)
    run, _ = start(client, make_cfg(case, limit=3))  # created, never finished
    with pytest.raises(ValueError, match="missing"):
        runner.export_run(run.path, tmp_path / "copy")
    assert not (tmp_path / "copy").exists()


def test_cost_uses_the_serving_model(case):
    def respond(params):
        return {"type": "succeeded", "message": message(answer(), model="claude-opus-5-5")}

    client = FakeClient(respond)
    run, prepared = start(client, make_cfg(case, limit=2))
    summary = runner.execute(client, run, prepared, echo=no_sleep, sleep=no_sleep)
    usage = runner.Usage(input_tokens=50, cache_read_input_tokens=600, output_tokens=200)
    expected = 2 * runner.cost_usd("claude-opus-5-5", usage, batch=True)
    assert summary["cost_usd"] == round(expected, 4)


def test_stability_runs_rescore_a_fixed_tenth_of_each_label(case):
    main = runner.prepare(make_cfg(case, split="test"))
    sub = runner.prepare(make_cfg(case, split="test", purpose="stability"))
    other = runner.prepare(make_cfg(case, split="test", purpose="stability", model="claude-opus-5-5"))
    ids = [p.item_id for p in sub.plan]
    assert ids == [p.item_id for p in other.plan]  # same records for every model
    assert set(ids) < {p.item_id for p in main.plan}
    for label in ("include", "exclude"):
        group = sum(p.label == label for p in main.plan)
        assert sum(p.label == label for p in sub.plan) == max(1, round(0.1 * group))
    run = runner.RunDir.create(sub, ENDPOINT)
    assert run.path.name.endswith("-test-stability")
    assert run.read_json("config.json")["config"]["purpose"] == "stability"


def test_purpose_is_checked(case):
    with pytest.raises(ValueError, match="purpose"):
        make_cfg(case, purpose="vibes")


def test_offline_estimate_errs_high_on_every_case_study_run():
    """The offline guess must not undercount: compare it with what each committed test run used."""
    data = Path(__file__).parent.parent / "data" / "cases"
    examples = sorted((Path(__file__).parent.parent / "examples").glob("*-test-v2"))
    checked = 0
    for ex in examples:
        meta = json.loads((ex / "config.json").read_text(encoding="utf-8"))
        cfg = runner.resolve_paths(runner.config_from_meta(meta), ex)
        if not cfg.items.exists():
            continue  # the records' text isn't in the repo; `fieldcheck data synergy` downloads it
        usage = json.loads((ex / "summary.json").read_text(encoding="utf-8"))["usage"]
        est = runner.estimate_cost_offline(runner.prepare(cfg))
        n = est.n_items
        assert est.record_tokens >= usage["input_tokens"], ex.name
        assert est.prefix_tokens >= usage["cache_read_input_tokens"] / (n - 1), ex.name
        checked += 1
    if not checked:
        pytest.skip(f"case-study records not downloaded to {data}")
