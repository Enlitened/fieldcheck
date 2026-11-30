import math

import pytest

from fieldcheck.assess import (
    Prediction,
    describe_threshold,
    disagreements,
    fallback_answers,
    human_baseline,
    is_fallback,
    lightest_threshold,
    score_scenario,
    split_title,
    threshold_rows,
    to_binary,
    unanswered,
    wss95,
)
from fieldcheck.metrics import cohen_kappa, wss_at_recall

SCORES = {("include", 5): 1.0, ("include", 4): 0.9, ("include", 3): 0.8, ("unsure", 3): 0.5}
SCORES |= {("exclude", c): round(0.5 - c / 10, 1) for c in range(1, 6)}


def pred(id, label, decision=None, confidence=None, status=None, **kw):
    score = SCORES[(decision, confidence)] if decision else None
    return Prediction(
        id=id,
        split="dev",
        label=label,
        status=status or ("ok" if decision else "errored"),
        decision=decision,
        confidence=confidence,
        score=score,
        **kw,
    )


# One of each case: I = include, E = exclude, U = unsure, - = no answer
MIXED = [
    pred("a", "include", "include", 5),
    pred("b", "include", "unsure", 3),
    pred("c", "include", "exclude", 4),
    pred("d", "exclude", "exclude", 5),
    pred("e", "exclude", "unsure", 3),
    pred("f", "exclude"),  # errored
]


class TestPrediction:
    def test_from_row(self):
        p = Prediction.from_row(
            {
                "id": "W1",
                "split": "dev",
                "label": "include",
                "decision": "exclude",
                "confidence": "4",
                "inclusion_score": "0.1",
                "criteria_failed": "Criterion 1; criterion 3 ",
                "rationale": "Because.",
                "status": "ok",
                "detail": "",
                "served_by": "claude-haiku-5-5",
            }
        )
        assert p.decision == "exclude" and p.confidence == 4 and p.score == 0.1
        assert p.criteria_failed == ("Criterion 1", "criterion 3")
        assert p.answered

    def test_from_row_without_an_answer(self):
        p = Prediction.from_row(
            {"id": "W2", "label": "exclude", "decision": "", "confidence": "", "status": "refused"}
        )
        assert not p.answered and p.confidence is None and p.score is None and p.criteria_failed == ()


class TestBinary:
    def test_routing(self):
        assert [to_binary(p, True) for p in MIXED] == [
            "include",
            "include",
            "exclude",
            "exclude",
            "include",
            "include",
        ]
        assert [to_binary(p, False) for p in MIXED] == ["include"] + ["exclude"] * 5

    def test_unknown_decision(self):
        with pytest.raises(ValueError):
            to_binary(Prediction("x", "dev", "include", "ok", decision="maybe"), True)


class TestScenario:
    def test_unsure_sent_to_a_person(self):
        s = score_scenario(MIXED, route_to_human=True, iterations=50)
        c = s.confusion
        assert (c.tp, c.fn, c.tn, c.fp) == (2, 1, 1, 2)
        assert (s.recall.successes, s.recall.total) == (2, 3)
        assert s.to_person == 3  # two unsure, one unanswered
        assert s.positives == 3

    def test_claude_alone(self):
        s = score_scenario(MIXED, route_to_human=False, iterations=50)
        c = s.confusion
        assert (c.tp, c.fn, c.tn, c.fp) == (1, 2, 3, 0)
        assert s.to_person == 0
        assert s.workload_reduction.successes == 5

    def test_kappa_matches_metrics(self):
        s = score_scenario(MIXED, route_to_human=True, iterations=200)
        truth = [p.label for p in MIXED]
        assert s.kappa == pytest.approx(cohen_kappa(truth, [to_binary(p, True) for p in MIXED]))
        lo, hi = s.kappa_ci
        assert lo <= hi

    def test_wss95_uses_answered_records_only(self):
        answered = [p for p in MIXED if p.score is not None]
        assert wss95(MIXED) == wss_at_recall([p.label for p in answered], [p.score for p in answered])


class TestThresholds:
    @pytest.mark.parametrize(
        "t, words",
        [
            (1.0, "Claude's includes at confidence 5 or more"),
            (0.9, "Claude's includes at confidence 4 or more"),
            (0.6, "Claude's includes"),
            (0.5, "Claude's includes and unsures"),
            (0.4, "Includes and unsures, plus excludes at confidence 1 or less"),
            (0.1, "Includes and unsures, plus excludes at confidence 4 or less"),
            (0.0, "Every answered record"),
        ],
    )
    def test_describe(self, t, words):
        assert describe_threshold(t) == words

    def test_rows(self):
        rows = threshold_rows(MIXED)
        # answered scores: a 1.0 (I), b 0.5 (I), e 0.5 (E), c 0.1 (I), d 0.0 (E)
        assert [r.threshold for r in rows] == [1.0, 0.5, 0.1, 0.0]
        assert [(r.recall.successes, r.recall.total) for r in rows] == [(1, 3), (2, 3), (3, 3), (3, 3)]
        assert [r.read_count for r in rows] == [1, 3, 4, 5]
        assert rows[2].read_fraction == pytest.approx(0.8)
        assert rows[2].specificity == pytest.approx(0.5)

    def test_lightest_threshold(self):
        rows = threshold_rows(MIXED)
        assert lightest_threshold(rows, 0.95).threshold == 0.1
        assert lightest_threshold(rows, 0.6).threshold == 0.5

    def test_reading_everything_is_not_a_suggestion(self):
        preds = [pred("a", "include", "exclude", 5), pred("b", "exclude", "exclude", 5)]
        assert lightest_threshold(threshold_rows(preds), 0.95) is None

    def test_no_answers(self):
        assert threshold_rows([pred("f", "exclude")]) == []


class TestHumanBaseline:
    def test_none_without_second_rater(self):
        assert human_baseline(MIXED, {}) is None
        assert human_baseline(MIXED, {"a": None}) is None

    def test_on_items_with_both_labels(self):
        rater2 = {"a": "include", "b": "exclude", "c": "include", "d": "exclude", "e": "include"}
        b = human_baseline(MIXED, rater2, iterations=50)
        assert b.n == 5
        truth = ["include", "include", "include", "exclude", "exclude"]
        assert b.kappa == pytest.approx(cohen_kappa(truth, list(rater2.values())))
        assert (b.rater2_recall.successes, b.rater2_recall.total) == (2, 3)
        assert (b.rater2_specificity.successes, b.rater2_specificity.total) == (1, 2)
        claude = ["include", "include", "exclude", "exclude", "include"]
        assert b.claude_kappa == pytest.approx(cohen_kappa(truth, claude))


class TestDisagreements:
    def test_groups_missed_first_and_confident_first(self):
        preds = [
            *MIXED,
            pred("g", "include", "exclude", 5),
            pred("h", "exclude", "include", 3),
        ]
        groups = disagreements(preds)
        assert [g.key for g in groups] == ["missed", "unsure_include", "extra", "unsure_exclude"]
        assert [p.id for p in groups[0].items] == ["g", "c"]
        assert [p.id for p in groups[1].items] == ["b"]
        assert [p.id for p in groups[2].items] == ["h"]
        assert [p.id for p in groups[3].items] == ["e"]
        assert all("f" not in [p.id for p in g.items] for g in groups)


class TestOutcomes:
    def test_unanswered_counts(self):
        preds = [*MIXED, pred("r", "include", status="refused")]
        assert unanswered(preds) == {"errored": 1, "refused": 1}

    def test_fallback(self):
        assert is_fallback("claude-opus-5", "claude-opus-5-5")
        assert not is_fallback("claude-haiku-5-5", "claude-haiku-5-5")
        assert not is_fallback("claude-haiku-5-5-20261001", "claude-haiku-5-5")
        assert not is_fallback("", "claude-haiku-5-5")
        preds = [pred("a", "include", "include", 5, served_by="claude-sonnet-5-5"), pred("b", "exclude")]
        assert [p.id for p in fallback_answers(preds, "claude-opus-5-5")] == ["a"]


class TestSplitTitle:
    def test_title_and_abstract(self):
        assert split_title("Title: Small classes\n\nAbstract: We studied.") == (
            "Small classes",
            "We studied.",
        )

    def test_title_only(self):
        assert split_title("Title: Small classes") == ("Small classes", "")

    def test_plain_text(self):
        assert split_title("First line\nmore") == ("First line", "more")
        title, body = split_title("word " * 100)
        assert title.endswith("…") and len(title) <= 201 and body.startswith("word")


def test_nan_safe_when_no_positives():
    s = score_scenario([pred("d", "exclude", "exclude", 5)], route_to_human=True, iterations=10)
    assert s.recall.total == 0 and math.isnan(s.recall.value)
