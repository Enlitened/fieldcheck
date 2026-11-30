import math

import pytest

from fieldcheck.metrics import proportion
from fieldcheck.verdict import (
    CANNOT_JUDGE,
    FIRST_PASS,
    NOT_SUITABLE,
    SECOND,
    SOLE,
    Evidence,
    Policy,
    decide,
    estimate_text,
    kappa_words,
    mode_checks,
    pct,
    pct_against,
    positives_needed,
)


def evidence(found, positives, *, alone=None, kappa_low=0.6, workload=0.8, split="test"):
    alone = found if alone is None else alone
    return Evidence(
        recall=proportion(found, positives),
        recall_alone=proportion(alone, positives),
        kappa_low=kappa_low,
        workload_reduction=workload,
        split=split,
    )


class TestFormatting:
    def test_pct(self):
        assert pct(0.75) == "75%"
        assert pct(0.505, 1) == "50.5%"
        assert pct(math.nan) == "n/a"

    def test_pct_against_adds_decimals_until_they_differ(self):
        assert pct_against(0.5, 0.8) == ("50%", "80%")
        assert pct_against(0.9504, 0.95) == ("95.04%", "95.00%")
        assert pct_against(0.95, 0.95) == ("95%", "95%")

    def test_estimate_text(self):
        # Wilson interval for 12 of 16, worked by hand: (0.5050, 0.8982)
        assert estimate_text(proportion(12, 16)) == "75% (95% CI 51–90%)"
        assert estimate_text(proportion(0, 0)) == "n/a (nothing to measure)"

    def test_kappa_words(self):
        assert kappa_words(-0.1) == "worse than chance"
        assert kappa_words(0.15) == "slight"
        assert kappa_words(0.4) == "fair"
        assert kappa_words(0.69) == "substantial"
        assert kappa_words(0.9) == "almost perfect"
        assert kappa_words(math.nan) == "can't be measured"


class TestPositivesNeeded:
    def test_hand_worked(self):
        # All n found: the Wilson low end is n / (n + z²), z² = 3.8415.
        # 95%: n ≥ 19 z² = 72.99 → 73.   90%: n ≥ 9 z² = 34.57 → 35.
        assert positives_needed(0.95) == 73
        assert positives_needed(0.90) == 35

    def test_rejects_silly_targets(self):
        with pytest.raises(ValueError):
            positives_needed(1.0)


class TestPolicy:
    def test_defaults(self):
        p = Policy()
        assert (p.recall_target, p.second_screener_recall, p.min_positives) == (0.95, 0.80, 30)

    @pytest.mark.parametrize(
        "kw", [{"recall_target": 95}, {"recall_target": 0.9, "second_screener_recall": 0.95}]
    )
    def test_rejects_bad_bars(self, kw):
        with pytest.raises(ValueError):
            Policy(**kw)


class TestDecide:
    def test_sole_screener_needs_the_low_end_above_target(self):
        v = decide(evidence(200, 200))  # low end 98.1%
        assert v.mode == SOLE
        assert "sole screener" in v.headline
        assert not v.is_provisional

    def test_high_point_estimate_is_not_enough(self):
        # 96% measured, but the low end is 90.1%: not the sole screener.
        v = decide(evidence(96, 100))
        assert v.mode == SECOND
        assert "Not suitable as the sole screener" in v.headline
        assert "below your 95% target" in v.headline

    def test_first_pass_for_the_filges_dev_run(self):
        v = decide(evidence(12, 16, alone=10, kappa_low=0.46, split="dev"))
        assert v.mode == FIRST_PASS
        assert v.headline.startswith("Suitable only as a first-pass filter")
        assert "75% (95% CI 51–90%)" in v.headline
        assert "below the 80% a second screener needs and your 95% target" in v.headline
        assert any("62%" in n for n in v.notes)  # recall without unsure sent to a person
        assert len(v.provisional) == 2  # dev split, and only 16 includes
        assert "73 includes" in v.provisional[1]

    def test_not_suitable_when_agreement_is_near_chance(self):
        v = decide(evidence(12, 16, kappa_low=0.1))
        assert v.mode == NOT_SUITABLE
        assert v.headline.startswith("Not suitable")

    def test_nan_kappa_fails_the_first_pass_check(self):
        assert decide(evidence(5, 16, kappa_low=math.nan)).mode == NOT_SUITABLE

    def test_cannot_judge_without_includes(self):
        v = decide(evidence(0, 0))
        assert v.mode == CANNOT_JUDGE
        assert v.checks == ()

    def test_all_split_is_not_a_clean_test(self):
        v = decide(evidence(200, 200, split="all"))
        assert v.is_provisional and "not a clean test" in v.provisional[0]

    def test_target_is_configurable(self):
        ev = evidence(96, 100)  # low end 90.1%
        assert decide(ev, Policy(recall_target=0.90)).mode == SOLE
        assert decide(ev, Policy(recall_target=0.95)).mode == SECOND

    def test_second_screener_bar_is_configurable(self):
        ev = evidence(12, 16)  # low end 50.5%
        assert decide(ev, Policy(second_screener_recall=0.5)).mode == SECOND

    def test_checks_report_each_mode(self):
        checks = mode_checks(evidence(12, 16, kappa_low=0.46), Policy())
        assert [c.mode for c in checks] == [SOLE, SECOND, FIRST_PASS]
        assert [c.passed for c in checks] == [False, False, True]
        assert checks[0].measured == "low end 50.5%"

    def test_sole_screener_that_saves_little_says_so(self):
        v = decide(evidence(200, 200, workload=0.05))
        assert any("saves little" in n for n in v.notes)

    def test_no_note_when_unsure_changes_nothing(self):
        assert decide(evidence(96, 100)).notes == ()
