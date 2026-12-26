import math

import pytest

from fieldcheck.assess import (
    Prediction,
    best_wss95,
    describe_threshold,
    disagreements,
    evidence,
    exclude_calibration,
    fallback_answers,
    final_includes,
    human_baseline,
    is_fallback,
    options,
    score_scenario,
    split_title,
    threshold_rows,
    to_binary,
    unanswered,
    wss95,
)
from fieldcheck.metrics import bootstrap_interval, cohen_kappa, wss_at_recall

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
        truth, claude = [p.label for p in MIXED], [to_binary(p, True) for p in MIXED]
        assert s.kappa == pytest.approx(cohen_kappa(truth, claude))
        assert s.kappa_ci == bootstrap_interval(cohen_kappa, truth, claude, iterations=200)

    def test_wss95_reads_unanswered_records_first(self):
        scores = [math.inf if p.score is None else p.score for p in MIXED]
        assert wss95(MIXED) == wss_at_recall([p.label for p in MIXED], scores)
        assert wss95(MIXED, ties="worst") == wss_at_recall([p.label for p in MIXED], scores, ties="worst")


class TestOptions:
    def test_three_ways_of_working(self):
        sole, cautious, second = options(MIXED)
        # sole: a (include) and b (unsure) kept, c excluded. Ruled out: c, d. To a person: b, e, f.
        assert (sole.recall.successes, sole.recall.total) == (2, 3)
        assert (sole.ruled_out, sole.negatives_ruled_out, sole.negatives, sole.to_person) == (2, 1, 3, 3)
        assert sole.kept == 4 and sole.saving == pytest.approx(2 / 6)
        assert sole.screen_out == pytest.approx(1 / 3)  # of d, e, f only d is ruled out
        # cautious drops only d (exclude at confidence 5); c (confidence 4) stays in play.
        assert (cautious.recall.successes, cautious.ruled_out, cautious.negatives_ruled_out) == (3, 1, 1)
        assert (second.recall.successes, second.ruled_out, second.to_person) == (2, 2, 0)

    def test_evidence(self):
        ev = evidence(MIXED, "dev", test_positives=7, limited=True)
        assert ev.unanswered == 1 and ev.unanswered_positives == 0 and ev.total == 6 and ev.split == "dev"
        assert (ev.recall_alone.successes, ev.recall_alone.total) == (1, 3)
        assert ev.positives == 3 and ev.test_positives == 7 and ev.limited

    def test_best_wss95(self):
        # perfect order reads the 3 includes first: (6 - 3) / 6 - 0.05 = 0.45
        assert best_wss95(MIXED) == pytest.approx(0.45)


class TestThresholds:
    @pytest.mark.parametrize(
        "t, words",
        [
            (0.5, "Claude's includes and unsures"),
            (0.4, "Includes and unsures, plus excludes at confidence 1 or less"),
            (0.1, "Includes and unsures, plus excludes at confidence 4 or less"),
            (0.0, "Every record"),
        ],
    )
    def test_describe(self, t, words):
        assert describe_threshold(t) == words

    def test_rows_at_fixed_cut_points(self):
        rows = threshold_rows(MIXED)
        # scores: a 1.0 (I), b 0.5 (I), e 0.5 (E), c 0.1 (I), d 0.0 (E); f unanswered (E) is always kept
        assert [r.threshold for r in rows] == [0.5, 0.4, 0.3, 0.2, 0.1, 0.0]
        assert [r.recall.successes for r in rows] == [2, 2, 2, 2, 3, 3]
        assert [r.kept for r in rows] == [4, 4, 4, 4, 5, 6]
        assert [r.marks for r in rows] == ["sole screener", "", "", "", "cautious filter", ""]
        assert rows[4].kept_fraction == pytest.approx(5 / 6)
        assert rows[4].specificity.successes == 1  # of d, e, f only d is ruled out

    def test_unanswered_include_counts_as_found(self):
        preds = [pred("a", "include"), pred("b", "include", "exclude", 4), pred("c", "exclude", "exclude", 5)]
        rows = threshold_rows(preds)
        # a has no answer, so it is kept (and found) in every row
        assert [(r.recall.successes, r.kept) for r in rows] == [(1, 1)] * 4 + [(2, 2), (2, 3)]

    def test_no_records(self):
        assert threshold_rows([]) == []


class TestCalibration:
    def test_excludes_by_confidence(self):
        rows = exclude_calibration(MIXED)
        assert [r.confidence for r in rows] == [5, 4, 3, 2, 1]
        assert [(r.excludes, r.missed) for r in rows] == [(1, 0), (1, 1), (0, 0), (0, 0), (0, 0)]

    def test_final_includes(self):
        finals = final_includes(MIXED, {"a": "include", "c": "include", "d": "exclude"})
        # a kept by everyone; c (exclude at confidence 4) is lost by the sole screener,
        # kept by the cautious filter
        assert finals.total == 2
        assert (finals.sole.successes, finals.cautious.successes, finals.alone.successes) == (1, 2, 1)
        assert final_includes(MIXED, {}) is None

    def test_final_include_with_an_abstract_stage_exclude(self):
        # labelled exclude at the abstract stage but included at full text; Claude included it
        finals = final_includes([pred("x", "exclude", "include", 4)], {"x": "include"})
        assert (finals.sole.successes, finals.cautious.successes, finals.alone.successes) == (1, 1, 1)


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
        # either the second rater or Claude kept a, b, c: all three includes
        assert (b.union_recall.successes, b.union_recall.total) == (3, 3)

    def test_each_kappa_has_its_own_interval(self):
        truth = ["include" if i % 3 == 0 else "exclude" for i in range(60)]
        claude = ["include" if i % 6 == 0 else "exclude" for i in range(60)]
        second = ["include" if i % 5 == 0 else "exclude" for i in range(60)]
        preds = [pred(str(i), t, c, 5) for i, (t, c) in enumerate(zip(truth, claude, strict=True))]
        b = human_baseline(preds, {str(i): s for i, s in enumerate(second)}, iterations=50)
        assert b.kappa_ci == bootstrap_interval(cohen_kappa, truth, second, iterations=50)
        assert b.claude_kappa_ci == bootstrap_interval(cohen_kappa, truth, claude, iterations=50)
        assert b.kappa_ci != b.claude_kappa_ci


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
