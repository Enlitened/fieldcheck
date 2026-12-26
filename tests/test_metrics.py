"""Metric tests against values worked out by hand (see comments)."""

import math

import pytest

from fieldcheck import metrics as m

I, E, U = m.POSITIVE, m.NEGATIVE, m.UNSURE


def approx(x, rel=1e-4):
    return pytest.approx(x, rel=rel, abs=1e-4)


class TestWilson:
    def test_eight_of_ten(self):
        # p=0.8, n=10, z=1.96: centre 0.71674, half-width 0.22657
        assert m.wilson_interval(8, 10) == (approx(0.4902), approx(0.9433))

    def test_zero_successes_has_nonzero_upper_bound(self):
        # centre = half-width = 0.13877, so the interval is (0, 0.2775)
        low, high = m.wilson_interval(0, 10)
        assert low == 0.0
        assert high == approx(0.2775)

    def test_all_successes_mirrors_zero(self):
        low, high = m.wilson_interval(10, 10)
        assert (low, high) == (approx(0.7225), approx(1.0))

    def test_empty_is_nan(self):
        assert all(math.isnan(v) for v in m.wilson_interval(0, 0))

    def test_rejects_impossible_counts(self):
        with pytest.raises(ValueError):
            m.wilson_interval(11, 10)


class TestConfusion:
    truth = [I, I, I, E, E]
    pred = [I, E, I, I, E]

    def test_counts(self):
        assert m.confusion(self.truth, self.pred) == m.Confusion(tp=2, fp=1, tn=1, fn=1)

    def test_derived_rates(self):
        c = m.confusion(self.truth, self.pred)
        assert m.recall(c).value == approx(2 / 3)
        assert m.specificity(c).value == approx(1 / 2)
        assert m.precision(c).value == approx(2 / 3)
        # tn + fn = 2 of 5 items marked exclude
        assert m.workload_reduction(c).value == approx(0.4)

    def test_estimate_carries_counts(self):
        r = m.recall(m.confusion(self.truth, self.pred))
        assert (r.successes, r.total) == (2, 3)
        assert r.low < r.value < r.high

    def test_unsure_must_be_resolved_first(self):
        with pytest.raises(ValueError):
            m.confusion([I], [U])

    def test_length_mismatch(self):
        with pytest.raises(ValueError):
            m.confusion([I, E], [I])


class TestResolveUnsure:
    def test_conservative_default_keeps_unsure(self):
        assert m.resolve_unsure([I, U, E]) == [I, I, E]

    def test_can_treat_unsure_as_exclude(self):
        assert m.resolve_unsure([U], unsure_as=E) == [E]

    def test_rejects_unknown(self):
        with pytest.raises(ValueError):
            m.resolve_unsure(["maybe"])


class TestKappa:
    def test_worked_example(self):
        # 8/10 agree; both raters 4 I / 6 E, so p_e = (16 + 36)/100 = 0.52
        # kappa = (0.8 - 0.52) / 0.48 = 0.58333
        a = [I, I, E, E, I, E, E, E, I, E]
        b = [I, E, E, E, I, E, I, E, I, E]
        assert m.cohen_kappa(a, b) == approx(0.58333)

    def test_perfect_agreement(self):
        assert m.cohen_kappa([I, E, I], [I, E, I]) == 1.0

    def test_constant_identical_raters(self):
        assert math.isnan(m.cohen_kappa([E, E], [E, E]))  # one class only: undefined, not perfect

    def test_multiclass(self):
        # 2/4 agree; a = {x:2, y:1, z:1}, b = {x:2, y:2}
        # p_e = (2*2 + 1*2 + 1*0)/16 = 0.375; kappa = (0.5 - 0.375)/0.625 = 0.2
        a = ["x", "x", "y", "z"]
        b = ["x", "y", "y", "x"]
        assert m.cohen_kappa(a, b) == approx(0.2)

    def test_bootstrap_interval_brackets_point_estimate(self):
        a = [I, I, E, E, I, E, E, E, I, E] * 10
        b = [I, E, E, E, I, E, I, E, I, E] * 10
        low, high = m.bootstrap_interval(m.cohen_kappa, a, b, iterations=500, seed=1)
        assert low < m.cohen_kappa(a, b) < high

    def test_bootstrap_draws_never_change(self):
        # Published reports quote these intervals: a faster way to draw must give the same ones.
        a, b = [I, E, I, E, E] * 4, [I, E, E, E, I] * 4
        assert m.bootstrap_interval(m.cohen_kappa, a, b, 200, seed=7) == (
            -0.23711340206185566,
            0.5652173913043479,
        )

    @pytest.mark.parametrize("n, iterations", [(1, 9), (3, 60), (4, 60), (255, 20), (257, 20), (65535, 1)])
    def test_counting_draws_in_bulk_changes_no_resample(self, n, iterations):
        a = [I if i % 3 == 0 else E for i in range(n)]
        b = [U if i % 7 == 0 else a[i] for i in range(n)]
        bulk = m._resampled_kappas(a, b, iterations, seed=7)
        assert [str(k) for k in bulk] == [str(k) for k in m._resampled(m.cohen_kappa, a, b, iterations, 7)]

    @pytest.mark.parametrize("n, kinds", [(65536, 2), (600, 300)])
    def test_too_many_items_or_pairs_to_count_in_bulk(self, n, kinds):
        a, b = [str(i % kinds) for i in range(n)], [str(i % 7 % kinds) for i in range(n)]
        plain = m.bootstrap_interval(lambda x, y: m.cohen_kappa(x, y), a, b, iterations=1)
        assert m.bootstrap_interval(m.cohen_kappa, a, b, iterations=1) == plain


class TestWss:
    def test_worked_example(self):
        # 2 positives ranked 1st and 3rd. 95% recall needs ceil(1.9) = 2
        # positives, so 3 items are read: WSS = 7/10 - 0.05 = 0.65
        truth = [I, E, I, E, E, E, E, E, E, E]
        scores = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]
        assert m.wss_at_recall(truth, scores) == approx(0.65)

    def test_worst_case_ties(self):
        # all scores equal: positives are read last, so everything is read
        truth = [I, E, E, E, E, E, E, E, E, I]
        assert m.wss_at_recall(truth, [1] * 10, ties="worst") == approx(-0.05)

    def test_random_ties_use_the_expected_position(self):
        # 10 tied records, 2 positives, both needed (ceil(0.95 * 2) = 2).
        # Expected position of the 2nd positive: 2 * (10 + 1) / (2 + 1) = 7.333
        truth = [I, E, E, E, E, E, E, E, E, I]
        assert m.wss_at_recall(truth, [1] * 10) == approx((10 - 22 / 3) / 10 - 0.05)
        # a clear leader, then a tie: 1 positive found first, 1 more needed from {I, E, E}
        # expected reads in the tie: 1 * (3 + 1) / (1 + 1) = 2, so 3 read of 4
        assert m.wss_at_recall([I, I, E, E], [2, 1, 1, 1]) == approx((4 - 3) / 4 - 0.05)

    def test_tie_mode_is_checked(self):
        with pytest.raises(ValueError):
            m.wss_at_recall([I], [1], ties="best")

    def test_perfect_ranking(self):
        # 1 positive ranked first: WSS = 9/10 - 0.05
        assert m.wss_at_recall([I] + [E] * 9, list(range(10, 0, -1))) == approx(0.85)

    def test_no_positives(self):
        assert math.isnan(m.wss_at_recall([E, E], [1, 2]))


def test_threshold_sweep():
    truth = [I, I, E, E]
    scores = [5, 3, 3, 1]
    points = m.threshold_sweep(truth, scores)
    assert [p.threshold for p in points] == [5, 3, 1]
    assert [p.recall for p in points] == [0.5, 1.0, 1.0]
    assert [p.specificity for p in points] == [1.0, 0.5, 0.0]
    assert [p.screened_fraction for p in points] == [0.25, 0.75, 1.0]


class TestFlipRate:
    def test_counts_items_that_changed(self):
        runs = [[I, E, E], [I, I, E], [I, E, E]]
        r = m.flip_rate(runs)
        assert (r.successes, r.total) == (1, 3)

    def test_needs_two_runs(self):
        with pytest.raises(ValueError):
            m.flip_rate([[I]])

    def test_runs_must_align(self):
        with pytest.raises(ValueError):
            m.flip_rate([[I, E], [I]])
