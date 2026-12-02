import math
import time

import pytest

from fieldcheck.metrics import proportion
from fieldcheck.verdict import (
    CANNOT_JUDGE,
    CAUTIOUS,
    NOT_SUITABLE,
    NOT_YET,
    NOT_YET_BELOW,
    SECOND,
    SOLE,
    WAYS,
    Baseline,
    Evidence,
    Option,
    Policy,
    best_low_end,
    check,
    decide,
    estimate_text,
    kept_text,
    pct,
    pct_against,
    pct_bar,
    positives_needed,
)


def option(way, found, negatives_ruled_out, positives, total, to_person=0):
    """Includes Claude drops are ruled out too, so ruled_out counts both."""
    return Option(
        way,
        recall=proportion(found, positives),
        ruled_out=negatives_ruled_out + (positives - found),
        total=total,
        negatives_ruled_out=negatives_ruled_out,
        negatives=total - positives,
        to_person=to_person,
    )


def evidence(
    sole,
    cautious,
    *,
    total=1000,
    positives=100,
    alone=None,
    unanswered=0,
    unanswered_positives=0,
    split="test",
    to_person=0,
    test_positives=None,
    limited=False,
    dev_overlap=0,
    baseline=None,
    test_reused=0,
):
    """``sole`` and ``cautious`` are (includes kept, team excludes ruled out). Second mirrors sole."""
    return Evidence(
        options=(
            option(SOLE, *sole, positives, total, to_person),
            option(CAUTIOUS, *cautious, positives, total),
            option(SECOND, *sole, positives, total),
        ),
        recall_alone=proportion(sole[0] if alone is None else alone, positives),
        unanswered=unanswered,
        unanswered_positives=unanswered_positives,
        total=total,
        split=split,
        test_positives=test_positives,
        limited=limited,
        dev_overlap=dev_overlap,
        baseline=baseline,
        test_reused=test_reused,
    )


BASELINE = Baseline(rater2=proportion(85, 100), union=proportion(97, 100))

# The Filges_2018 dev run: 277 records, 16 includes, 261 excludes. Claude excluded 259
# records (4 of them includes, so 255 of the team's excludes); 237 of those at confidence
# 5, none of them includes. 4 unsure. The file's test split has 38 includes.
FILGES = dict(
    sole=(12, 255),
    cautious=(16, 237),
    total=277,
    positives=16,
    alone=10,
    split="dev",
    to_person=4,
    test_positives=38,
)


class TestFormatting:
    def test_pct(self):
        assert pct(0.75) == "75%"
        assert pct(0.505, 1) == "50.5%"
        assert pct(math.nan) == "n/a"

    def test_pct_bar_keeps_needed_decimals(self):
        assert pct_bar(0.95) == "95%"
        assert pct_bar(0.975) == "97.5%"
        assert pct_bar(0.995) == "99.5%"

    def test_pct_against_adds_decimals_until_they_differ(self):
        assert pct_against(0.5, 0.8) == ("50%", "80%")
        assert pct_against(0.9504, 0.95) == ("95.04%", "95.00%")
        assert pct_against(0.95, 0.95) == ("95%", "95%")
        assert pct_against(0.96, 0.975) == ("96%", "97.5%")

    def test_estimate_text(self):
        # Wilson interval for 12 of 16, worked by hand: (0.5050, 0.8982)
        assert estimate_text(proportion(12, 16)) == "75% (95% CI 51–90%)"
        assert estimate_text(proportion(0, 0)) == "n/a (nothing to measure)"

    def test_kept_text(self):
        # 16 of 16: low end 16 / (16 + 1.96²) = 0.806
        assert kept_text(proportion(16, 16)) == "all 16 of your team's includes (100%; 95% CI 81–100%)"
        assert kept_text(proportion(12, 16)) == "12 of 16 of your team's includes (75%; 95% CI 51–90%)"

    def test_kept_text_near_the_bar_adds_a_decimal(self):
        # 100 of 101: low end 94.6%, which would round to "95" beside "below the 95% needed"
        assert "(99.0%; 95% CI 94.6–99.8%)" in kept_text(proportion(100, 101), 0.95)


class TestSampleSize:
    def test_hand_worked(self):
        # All n found: the Wilson low end is n / (n + z²), z² = 3.8415.
        # 95%: n ≥ 19 z² = 72.99 → 73.   90%: n ≥ 9 z² = 34.57 → 35.
        assert positives_needed(0.95) == 73
        assert positives_needed(0.90) == 35

    def test_with_misses(self):
        assert positives_needed(0.95, misses=1) == 110
        assert positives_needed(0.95, misses=2) == 142

    def test_extreme_target_is_fast(self):
        start = time.perf_counter()
        n = positives_needed(0.99999999)
        assert n > 300_000_000 and time.perf_counter() - start < 0.1

    def test_rejects_silly_inputs(self):
        with pytest.raises(ValueError):
            positives_needed(1.0)
        with pytest.raises(ValueError):
            positives_needed(0.9, misses=-1)

    def test_includes_needed_at_the_observed_rate(self):
        from fieldcheck.verdict import includes_needed

        assert includes_needed(1.0, 0.95) == 73  # matches positives_needed with none missed
        # Filges_2018 test as a second screener: 32 of 38 against an 80% bar.
        # Even chance: n = 1.96² · 0.8 · 0.2 / (32/38 − 0.8)² = 346.6 → 347
        assert includes_needed(32 / 38, 0.80, power=None) == 347
        # 80% chance: ((1.96 · 0.4 + 0.8416 · √(0.842 · 0.158)) / 0.0421)² = 671.1 → 672
        assert includes_needed(32 / 38, 0.80) == 672
        assert includes_needed(0.75, 0.80) is None and includes_needed(0.8, 0.8) is None

    def test_best_low_end(self):
        best, misses = best_low_end(38, 0.95)  # Filges_2018's test split
        assert best == pytest.approx(38 / (38 + 1.959963984540054**2)) and misses == -1
        assert best_low_end(110, 0.95)[1] == 1
        assert best_low_end(73, 0.95)[1] == 0
        assert math.isnan(best_low_end(0, 0.95)[0])


class TestPolicy:
    def test_defaults(self):
        p = Policy()
        assert (p.recall_target, p.second_screener_recall, p.min_screen_out, p.max_unanswered) == (
            0.95,
            0.87,  # one human screener's recall in Gartlehner et al. 2020
            0.50,
            0.05,
        )
        assert p.bar(SOLE) == p.bar(CAUTIOUS) == 0.95 and p.bar(SECOND) == 0.87

    @pytest.mark.parametrize(
        "kw",
        [
            {"recall_target": 95},
            {"recall_target": 0.9, "second_screener_recall": 0.95},
            {"min_screen_out": 1.5},
            {"max_unanswered": -0.1},
        ],
    )
    def test_rejects_bad_bars(self, kw):
        with pytest.raises(ValueError):
            Policy(**kw)


class TestDecide:
    def test_sole_screener(self):
        v = decide(evidence(sole=(200, 700), cautious=(200, 600), positives=200))  # low end 98.1%
        assert v.mode == SOLE
        assert v.headline.startswith("Suitable as the sole screener")
        assert "Claude rules out 70% of records unread" in v.headline
        assert not v.is_provisional

    def test_cautious_filter(self):
        # Sole: 96 of 100, low end 90.2%: not enough. Cautious: 100 of 100, low end 96.3%.
        v = decide(evidence(sole=(96, 800), cautious=(100, 600)))
        assert v.mode == CAUTIOUS
        assert v.headline.startswith("Suitable as a cautious filter")
        assert "spares a person 60% of the reading" in v.headline
        # Sole's high end (98.4%) reaches 95%, so it isn't shown either way, not unsuitable.
        assert "Not yet shown as the sole screener" in v.headline

    def test_cautious_filter_sole_not_suitable_when_high_end_misses(self):
        # Sole: 85 of 100, high end 90.7%, under 95% even at the top. Cautious: 100 of 100.
        v = decide(evidence(sole=(85, 800), cautious=(100, 600)))
        assert v.mode == CAUTIOUS
        assert "Not suitable as the sole screener" in v.headline

    def test_second_screener(self):
        # 95 of 100: low end 88.8%, short of 95% but above the 87% second-screener bar.
        v = decide(evidence(sole=(95, 800), cautious=(95, 600)))
        assert v.mode == SECOND
        assert "second screener" in v.headline
        assert "Dropping records unread was not shown" in v.headline
        assert any("misses different studies" in p for p in v.provisional)  # no second rater
        assert v.one_line.startswith("Claude could be tried as the second of two screeners")

    def test_filges_dev_run_is_promising_not_shown(self):
        v = decide(evidence(**FILGES))
        assert v.mode == NOT_YET
        assert v.headline.startswith(
            "Not yet shown. Closest: as a cautious filter, Claude kept all 16 of your team's includes "
            "and would have spared a person 86% of the reading."
        )
        assert "could be as low as 81%, and you asked for 95%" in v.headline
        # at 100% kept, 95% takes 73 includes; its test split has 38
        assert "a test set needs about 73 includes for a good (80%) chance of showing 95%" in v.headline
        assert "test split has only 38, so this data can't settle it" in v.headline
        # 12 of 16 (high end 90%) can't reach 95% but might reach 87%; only the cautious filter's
        # headline clears its bar, so it is the one named
        assert [c.undecided for c in v.checks] == [False, True, True]
        assert [c.headline_clears for c in v.checks] == [False, True, False]
        assert not any(c.passed for c in v.checks)
        assert any("10 of 16" in n for n in v.notes)  # if nobody checks unsure
        assert len(v.provisional) == 3
        assert "73 includes with none missed (110 if one is missed)" in v.provisional[1]
        assert "not independent evidence" in v.provisional[2]  # the cautious rule came from dev results

    def test_promising_says_when_the_test_split_could_settle_it(self):
        v = decide(evidence(**FILGES | {"test_positives": 110}))
        assert "test split has 110, so it could settle it" in v.headline

    def test_barely_above_the_bar_is_not_settleable(self):
        # Mejean_2024 test: 54 of 67 against an 80% second-screener bar
        v = decide(
            evidence(sole=(54, 250), cautious=(54, 100), total=340, positives=67),
            Policy(second_screener_recall=0.80),
        )
        assert v.mode == NOT_YET
        assert "as a second screener, Claude's includes and unsures kept 54 of your team's 67" in v.headline
        assert "barely above the 80% bar, so no realistic test set would settle it" in v.headline

    def test_promising_on_the_test_split_asks_for_more_data(self):
        v = decide(evidence(**FILGES | {"split": "test"}))
        assert v.mode == NOT_YET and "needs a larger set of labelled records" in v.headline
        assert not any("independent evidence" in p for p in v.provisional)

    def test_every_request_refused_cannot_be_judged(self):
        # Unanswered records count as kept, so recall looks perfect. It must not pass.
        v = decide(
            evidence(
                sole=(100, 0), cautious=(100, 0), unanswered=1000, unanswered_positives=100, to_person=1000
            )
        )
        assert v.mode == CANNOT_JUDGE and "got no answer" in v.headline
        assert v.checks == ()

    def test_refusing_only_the_includes_cannot_be_judged(self):
        # 80 includes in 3,800 records (2.1%), every include refused: only 2.1% unanswered overall.
        v = decide(
            evidence(
                sole=(80, 3720),
                cautious=(80, 3720),
                total=3800,
                positives=80,
                unanswered=80,
                unanswered_positives=80,
            )
        )
        assert v.mode == CANNOT_JUDGE
        assert "80 of the 80 records your team included (100%) got no answer" in v.headline

    def test_unanswered_threshold(self):
        ok = dict(sole=(200, 700), cautious=(200, 600), positives=200)
        assert decide(evidence(**ok, unanswered=50)).mode == SOLE  # 5%: allowed
        assert decide(evidence(**ok, unanswered=51)).mode == CANNOT_JUDGE

    def test_including_everything_saves_nothing(self):
        v = decide(evidence(sole=(100, 0), cautious=(100, 0)))
        assert v.mode == NOT_SUITABLE
        assert "rules out only 0% of the records your team excluded" in v.headline
        assert not any(c.passed or c.undecided for c in v.checks)

    def test_keeping_most_irrelevant_records_fails(self):
        # Perfect recall, but Claude rules out only 100 of 900 excludes: 900 go on to full text.
        v = decide(evidence(sole=(100, 100), cautious=(100, 100)))
        assert v.mode == NOT_SUITABLE and "rules out only 11%" in v.headline

    def test_a_wide_interval_below_the_bar_is_not_yet_shown(self):
        # Filges_2018 test: 32 of 38 kept (84%), cautious 36 of 38 (94.7%, 95% CI 82.7-98.5%).
        # The headline misses every bar, but the interval still reaches 95%: the data can't tell.
        v = decide(evidence(sole=(32, 600), cautious=(36, 520), total=648, positives=38))
        assert v.mode == NOT_YET and v.one_line == NOT_YET_BELOW
        assert v.headline.startswith(
            "Not yet shown. Closest: as a cautious filter, Claude kept 36 of your team's 38 includes "
            "(94.7%), below the 95% you asked for, and would have spared"
        )
        assert "anywhere from 82.7% to 98.5%, so this can't tell whether it reaches 95%" in v.headline
        assert "more records would most likely show it falls short" in v.headline
        assert [c.headline_clears for c in v.checks] == [False, False, False]

    def test_a_promising_way_is_named_before_one_that_only_might_reach_its_bar(self):
        # sole 92 of 100 might reach 95% (high end 96%); second screener's headline clears 87%
        v = decide(evidence(sole=(92, 800), cautious=(93, 600)))
        assert v.mode == NOT_YET and "as a second screener" in v.headline
        assert v.one_line.startswith("The early results are promising")

    def test_not_suitable_needs_the_high_end_below_every_bar(self):
        # Mejean_2024 Opus: 51 of 67 (95% CI 65-85%), and a cautious filter that rules out only 40%
        v = decide(evidence(sole=(51, 250), cautious=(67, 109), total=340, positives=67))
        assert v.mode == NOT_SUITABLE
        assert (
            "Even the high end of that interval, 85%, is below the 87% a second screener needs" in v.headline
        )
        assert "fully confident about too few of its excludes (40% of your team's excludes)" in v.headline
        # the same 81% from only 16 includes can't rule out 87% (high end 93%): not yet shown
        assert decide(evidence(sole=(13, 60), cautious=(13, 30), total=80, positives=16)).mode == NOT_YET

    def test_not_suitable_on_recall(self):
        v = decide(evidence(sole=(5, 200), cautious=(8, 150), total=277, positives=16))
        assert v.mode == NOT_SUITABLE
        assert "kept 5 of 16" in v.headline and "kept just 8 of 16" in v.headline

    def test_not_suitable_when_claude_is_rarely_certain(self):
        v = decide(evidence(sole=(50, 800), cautious=(100, 9)))
        assert v.mode == NOT_SUITABLE
        assert "fully confident about too few of its excludes (1% of your team's excludes)" in v.headline

    def test_cannot_judge_without_includes(self):
        ev = Evidence(
            options=tuple(Option(w, proportion(0, 0), 10, 20, 10, 20) for w in WAYS),
            recall_alone=proportion(0, 0),
            unanswered=0,
            unanswered_positives=0,
            total=20,
            split="test",
        )
        v = decide(ev)
        assert v.mode == CANNOT_JUDGE and "none of the scored records" in v.headline

    def test_target_is_configurable(self):
        ev = evidence(sole=(96, 800), cautious=(96, 700))  # low end 90.2%
        assert decide(ev, Policy(recall_target=0.90)).mode == SOLE
        assert decide(ev, Policy(recall_target=0.95)).mode == SECOND

    def test_second_screener_bar_is_configurable(self):
        ev = evidence(**FILGES)  # low end of Claude's own recall 50.5%
        assert decide(ev, Policy(second_screener_recall=0.5)).mode == SECOND
        bars = {c.way: c.bar for c in decide(ev, Policy(second_screener_recall=0.5)).checks}
        assert bars[SECOND].startswith(
            "Low end of recall at least 50% (your stand-in for one human screener)"
        )
        bars = {c.way: c.bar for c in decide(ev).checks}
        assert "87% (one human screener's recall in a published trial; set your own)" in bars[SECOND]

    def test_mixed_split_and_sampled_runs_are_provisional(self):
        ok = dict(sole=(200, 700), cautious=(200, 600), positives=200)
        assert "not a clean test" in decide(evidence(**ok, split="all")).provisional[0]
        assert "scored a sample" in decide(evidence(**ok, limited=True)).provisional[0]

    def test_dev_overlap_makes_a_test_run_provisional(self):
        v = decide(evidence(sole=(200, 700), cautious=(200, 600), positives=200, dev_overlap=5))
        assert v.mode == SOLE and "5 of the test records were already used" in v.provisional[0]

    def test_unanswered_includes_are_flagged(self):
        v = decide(evidence(sole=(200, 700), cautious=(200, 600), positives=200, unanswered_positives=3))
        assert any("3 of the includes counted as kept got no answer" in n for n in v.notes)

    def test_value_just_under_the_bar_gets_a_decimal(self):
        # 36 of 38 is 94.7%: "95%" must never sit beside a fail against a 95% bar
        assert "(94.7%; 95% CI 82.7–98.5%)" in kept_text(proportion(36, 38), 0.95)

    def test_no_excludes_cannot_be_judged(self):
        ev = Evidence(
            options=tuple(Option(w, proportion(10, 10), 0, 10, 0, 0) for w in WAYS),
            recall_alone=proportion(10, 10),
            unanswered=0,
            unanswered_positives=0,
            total=10,
            split="test",
        )
        assert "none of the scored records were ones your team excluded" in decide(ev).headline

    def test_second_screener_caveat_depends_on_a_baseline(self):
        ok = dict(sole=(95, 800), cautious=(95, 600))
        assert any("misses different studies" in p for p in decide(evidence(**ok)).provisional)
        v = decide(evidence(**ok, baseline=BASELINE))
        assert v.mode == SECOND and not v.provisional
        assert "wasn't measured" not in v.one_line and "what it adds" in v.one_line
        note = next(n for n in v.notes if "second rater alone kept" in n)
        assert note.startswith("On the records that also have your second rater's label")
        assert "85 of 100" in note and "97 of 100" in note and "not on these figures" in note

    def test_a_thin_baseline_keeps_the_second_screener_provisional(self):
        # one dual-labelled include must not lift the caveat
        thin = Baseline(rater2=proportion(1, 1), union=proportion(1, 1))
        v = decide(evidence(sole=(95, 800), cautious=(95, 600), baseline=thin))
        assert v.mode == SECOND and any("Only 1 of the records" in p for p in v.provisional)

    def test_second_screener_headline_names_the_bar_unread_dropping_missed(self):
        # 110 includes: the cautious filter keeps 109 (low end 95.03%) but rules out only 28% of excludes
        v = decide(evidence(sole=(104, 700), cautious=(109, 252), total=1110, positives=110))
        assert v.mode == SECOND
        assert "no way of doing that reached" not in v.headline
        assert "As a cautious filter, Claude kept enough includes (low end 95.03%" in v.headline
        assert "ruled out only 25% of the records your team excluded, under the 50% needed" in v.headline
        # 104 of 110 is 94.5%: never "95%" in a sentence that also names the 95% target
        assert "(94.5%; 95% CI 88.6–97.5%); even the low end, 88.6%," in v.headline

    def test_screen_out_just_under_the_rule_is_not_rounded_up(self):
        # cautious filter keeps 109 of 110 but rules out 497 of 1,000 excludes: never "50%, under the 50%"
        v = decide(evidence(sole=(104, 700), cautious=(109, 497), total=1110, positives=110))
        assert v.mode == SECOND and "ruled out only 49.7% of the records your team excluded" in v.headline

    def test_a_baseline_without_includes_gives_no_figures(self):
        empty = Baseline(rater2=proportion(0, 0), union=proportion(0, 0))
        v = decide(evidence(sole=(95, 800), cautious=(95, 600), baseline=empty))
        assert not any("second rater alone kept" in n for n in v.notes)
        assert any("Only 0 of the records" in p for p in v.provisional)

    def test_second_screener_headline_when_no_recall_reached_the_target(self):
        # 94 of 100: low end 87.5%, just over the 87% bar; the cautious filter's low end is 90.2%
        v = decide(evidence(sole=(94, 800), cautious=(96, 600)))
        assert v.mode == SECOND and "no way of doing that reached your 95% target" in v.headline

    def test_cautious_note_only_when_the_cautious_filter_is_named(self):
        # passes as a second screener while the cautious filter is merely promising, on dev
        v = decide(evidence(sole=(94, 800), cautious=(97, 600), split="dev", baseline=BASELINE))
        assert v.mode == SECOND and not any("independent evidence" in p for p in v.provisional)

    def test_rescored_test_split_is_provisional(self):
        v = decide(evidence(sole=(200, 700), cautious=(200, 600), positives=200, test_reused=12))
        assert any("re-score, not a fresh test" in p for p in v.provisional)

    def test_no_note_when_unsure_changes_nothing(self):
        assert decide(evidence(sole=(95, 800), cautious=(95, 600))).notes == ()


class TestCheck:
    def test_texts(self):
        ev = evidence(**FILGES)
        sole, cautious = (check(ev.option(w), Policy()) for w in (SOLE, CAUTIOUS))
        second = check(ev.option(SECOND), Policy(), ev.recall_alone)
        assert sole.reading == (
            "Claude rules out 259 of 277 (94%). Of the 18 kept, 14 go straight to full text and 4 to a person"
        )
        assert cautious.reading == "Claude rules out 237 of 277 (86%). A person screens the other 40"
        assert cautious.kept.startswith("16 of 16 includes kept: 100% (95% CI 81–100%)")
        assert cautious.bar.startswith("Low end of recall at least 95% (your target)")
        assert "at least 50% of the records your team excluded" in cautious.bar
        assert second.reading == "One person screens all 277, instead of two. Claude also sends 18 forward"
        assert second.kept.startswith("Claude's includes and unsures kept 12 of 16")
        assert "Its includes alone kept 10" in second.kept
        assert "one human screener's recall in a published trial" in second.bar
