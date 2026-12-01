import math

import pytest

from fieldcheck.assess import Prediction
from fieldcheck.compare import (
    BANDS,
    NO_ANSWER,
    Paired,
    band,
    best_verdict,
    clustering,
    kept,
    kept_cautious,
    mcnemar_exact,
    output_tokens_per_item,
    paired,
    pool,
    pooled_recall,
    stability,
)


def p(id, label, decision=None, confidence=None):
    return Prediction(
        id=id,
        split="test",
        label=label,
        status="ok" if decision else "errored",
        decision=decision,
        confidence=confidence,
    )


class TestMcNemar:
    def test_hand_worked_values(self):
        # b=1, c=6: n=7, P(X<=1) = (1 + 7) / 128 = 0.0625, doubled 0.125
        assert mcnemar_exact(1, 6) == pytest.approx(0.125)
        assert mcnemar_exact(6, 1) == pytest.approx(0.125)
        # b=0, c=5: 2 / 32
        assert mcnemar_exact(0, 5) == pytest.approx(0.0625)

    def test_no_discordant_pairs_or_an_even_split_is_one(self):
        assert mcnemar_exact(0, 0) == 1.0
        assert mcnemar_exact(3, 3) == 1.0

    def test_negative_counts_are_rejected(self):
        with pytest.raises(ValueError):
            mcnemar_exact(-1, 2)


class TestPaired:
    def test_counts_on_the_teams_includes_only(self):
        a = [
            p("1", "include", "include", 5),
            p("2", "include", "exclude", 4),
            p("3", "include", "unsure", 3),
            p("4", "include", "exclude", 5),
            p("5", "exclude", "exclude", 5),  # not an include: ignored
            p("6", "include", None),  # no answer: kept (a person reads it)
        ]
        b = [
            p("1", "include", "exclude", 5),
            p("2", "include", "include", 4),
            p("3", "include", "include", 4),
            p("4", "include", "exclude", 5),
            p("5", "exclude", "include", 5),
            p("6", "include", "exclude", 5),
            p("7", "include", "include", 5),  # only in b: ignored
        ]
        r = paired(a, b, "haiku", "sonnet")
        assert (r.records, r.both, r.only_a, r.only_b, r.neither) == (5, 1, 2, 1, 1)
        assert r.discordant == 3 and r.p_value == pytest.approx(mcnemar_exact(2, 1))

    def test_mismatched_labels_are_an_error(self):
        with pytest.raises(ValueError, match="different human labels"):
            paired([p("1", "include", "include", 5)], [p("1", "exclude", "include", 5)], "a", "b", "include")

    def test_pool_adds_reviews_up(self):
        r1 = paired([p("1", "include", "include", 5)], [p("1", "include", "exclude", 5)], "a", "b")
        r2 = paired([p("1", "include", "exclude", 5)], [p("1", "include", "exclude", 5)], "a", "b")
        pooled = pool([r1, r2])
        assert (pooled.records, pooled.only_a, pooled.neither) == (2, 1, 1)
        with pytest.raises(ValueError):
            pool([r1, paired([], [], "a", "c")])

    def test_pooled_recall(self):
        est = pooled_recall(
            {
                "r1": [p("1", "include", "include", 5), p("2", "include", "exclude", 5)],
                "r2": [p("1", "include", "unsure", 3), p("2", "exclude", "include", 4)],
            }
        )
        assert (est.successes, est.total) == (2, 3)


def test_kept_means_not_excluded():
    assert kept(p("1", "include", "include", 5)) and kept(p("1", "include", "unsure", 2))
    assert kept(p("1", "include", None)) and not kept(p("1", "include", "exclude", 1))


class TestCautiousAndDifference:
    def test_cautious_keeps_everything_but_confident_excludes(self):
        assert kept_cautious(p("1", "include", "exclude", 4))
        assert not kept_cautious(p("1", "include", "exclude", 5))
        assert kept_cautious(p("1", "include", "unsure", 2)) and kept_cautious(p("1", "include", None))

    def test_paired_under_the_cautious_rule(self):
        a = [p("1", "include", "exclude", 4), p("2", "include", "exclude", 5)]
        b = [p("1", "include", "exclude", 5), p("2", "include", "exclude", 5)]
        assert (paired(a, b, "a", "b").only_a, paired(a, b, "a", "b").neither) == (0, 2)
        r = paired(a, b, "a", "b", keep=kept_cautious)
        assert (r.only_a, r.only_b, r.neither) == (1, 0, 1)

    def test_difference_hand_worked(self):
        # b=9 (only A), c=15 (only B), n=372: d = 6/372; se = sqrt(24 - 36/372) / 372
        r = Paired("a", "b", records=372, both=320, only_a=9, only_b=15, neither=28)
        d, lo, hi = r.difference()
        half = 1.959963984540054 * math.sqrt(24 - 36 / 372) / 372
        assert d == pytest.approx(6 / 372)
        assert (lo, hi) == (pytest.approx(6 / 372 - half), pytest.approx(6 / 372 + half))
        assert round(lo * 100, 1) == -1.0 and round(hi * 100, 1) == 4.2

    def test_difference_is_printed_in_points(self):
        from fieldcheck.comparison import _points

        r = Paired("a", "b", records=372, both=320, only_a=9, only_b=15, neither=28)
        assert _points(r.difference()) == "+1.6 points (95% CI −1.0 to +4.2)"

    def test_difference_with_no_records(self):
        assert all(math.isnan(x) for x in Paired("a", "b", 0, 0, 0, 0, 0).difference())


class TestStability:
    def test_bands(self):
        assert band(p("1", "include", "include", 5)) == BANDS[0]
        assert band(p("1", "include", "include", 3)) == BANDS[1]
        assert band(p("1", "include", "unsure", 4)) == "unsure"
        assert band(p("1", "include", "exclude", 4)) == BANDS[3]
        assert band(p("1", "include", "exclude", 5)) == BANDS[4]
        assert band(p("1", "include", None)) == NO_ANSWER

    def test_flip_rates_by_hand(self):
        run1 = [
            p("a", "include", "include", 5),  # steady
            p("b", "include", "unsure", 3),  # flips to exclude: a kept flip on an include
            p("c", "exclude", "exclude", 5),  # steady
            p("d", "exclude", "exclude", 4),  # flips to unsure: a kept flip
            p("e", "exclude", "include", 4),  # flips to unsure: decision flip, still kept
        ]
        run2 = [
            p("a", "include", "include", 5),
            p("b", "include", "unsure", 3),
            p("c", "exclude", "exclude", 5),
            p("d", "exclude", "unsure", 3),
            p("e", "exclude", "unsure", 3),
        ]
        run3 = [
            p("a", "include", "include", 4),  # confidence changes are not flips
            p("b", "include", "exclude", 4),
            p("c", "exclude", "exclude", 5),
            p("d", "exclude", "exclude", 4),
            p("e", "exclude", "include", 4),
            p("z", "include", "include", 5),  # not in every run: ignored
        ]
        s = stability([run1, run2, run3])
        assert s.runs == 3
        assert (s.decision.successes, s.decision.total) == (3, 5)
        assert (s.kept.successes, s.kept.total) == (2, 5)
        assert (s.includes_kept.successes, s.includes_kept.total) == (1, 2)
        rows = {r.band: (r.records, r.flipped) for r in s.by_band}
        assert rows == {
            BANDS[0]: (1, 0),
            BANDS[1]: (1, 1),
            "unsure": (1, 1),
            BANDS[3]: (1, 1),
            BANDS[4]: (1, 0),
        }
        low, sure = clustering(s)
        assert (low.records, low.flipped, sure.records, sure.flipped) == (3, 3, 2, 0)
        assert [row[0].id for row in s.examples] == ["b", "d", "e"]  # kept flips on includes first
        assert (s.cautious.successes, s.includes_cautious.successes) == (0, 0)

    def test_confidence_alone_can_change_what_the_cautious_filter_drops(self):
        run1 = [
            p("a", "include", "exclude", 5),
            p("b", "exclude", "exclude", 5),
            p("c", "exclude", "exclude", 5),
        ]
        run2 = [
            p("a", "include", "exclude", 4),
            p("b", "exclude", "exclude", 4),
            p("c", "exclude", "exclude", 5),
        ]
        s = stability([run1, run2])
        assert s.decision.successes == 0  # not a flip: the decision never changed
        assert (s.cautious.successes, s.cautious.total) == (2, 3)
        assert (s.includes_cautious.successes, s.includes_cautious.total) == (1, 1)

    def test_needs_two_runs_with_shared_records(self):
        with pytest.raises(ValueError):
            stability([[p("a", "include", "include", 5)]])
        with pytest.raises(ValueError, match="in common"):
            stability([[p("a", "include", "include", 5)], [p("b", "include", "include", 5)]])

    def test_label_mismatch_is_an_error(self):
        with pytest.raises(ValueError, match="different human labels"):
            stability([[p("a", "include", "include", 5)], [p("a", "exclude", "include", 5)]])


def test_output_tokens_per_item_counts_answered_rows_only():
    rows = [
        {"status": "ok", "output_tokens": "100"},
        {"status": "ok", "output_tokens": "300"},
        {"status": "errored", "output_tokens": "0"},
    ]
    assert output_tokens_per_item(rows) == 200
    assert math.isnan(output_tokens_per_item([]))


def test_best_verdict_names_the_cheapest_model_that_reaches_it():
    order = ["haiku", "sonnet", "opus"]
    verdicts = {"haiku": "not_yet_shown", "sonnet": "second_screener", "opus": "second_screener"}
    assert best_verdict(verdicts, order) == ("second_screener", ["sonnet", "opus"])
    assert best_verdict({"haiku": "not_suitable", "opus": "not_yet_shown"}, order) == (
        "not_yet_shown",
        ["opus"],
    )
    with pytest.raises(ValueError):
        best_verdict({}, order)
