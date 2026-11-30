import pytest

from fieldcheck.assess import Prediction
from fieldcheck.taxonomy import (
    FAILURE_TYPES,
    FIELDS,
    Code,
    SecondCode,
    agreement,
    check_summary,
    coverage,
    load_codes,
    load_second_pass,
    missed_includes,
    tally,
    validate,
    write_codes,
)


def row(**kw):
    base = {
        "review": "R",
        "item_id": "W1",
        "model": "claude-haiku-5-5",
        "failure": "strict_reading",
        "criterion": "intervention",
        "coder": "claude",
        "human_check": "",
        "note": "class size one factor among several",
    }
    return base | kw


def pred(id, label, decision):
    return Prediction(id=id, split="test", label=label, status="ok", decision=decision, confidence=5)


def test_valid_rows_load():
    codes, problems = validate([row(), row(item_id="W2", failure="label_question", human_check="agree")])
    assert problems == [] and len(codes) == 2 and codes[1].checked


@pytest.mark.parametrize(
    "bad, message",
    [
        (row(failure="vibes"), "unknown failure type"),
        (row(criterion="mood"), "unknown criterion"),
        (row(coder="robot"), "coder must be"),
        (row(human_check="yes"), "human_check must be"),
        (row(failure=""), "missing failure"),
    ],
)
def test_bad_rows_are_reported(bad, message):
    _, problems = validate([bad])
    assert problems and message in problems[0]


def test_duplicates_are_reported():
    _, problems = validate([row(), row(failure="misread")])
    assert "coded twice" in problems[0]


def test_round_trip_and_load_errors(tmp_path):
    path = tmp_path / "codes.csv"
    codes, _ = validate([row(item_id="W2"), row()])
    write_codes(path, codes)
    assert [c.item_id for c in load_codes(path)] == ["W1", "W2"]  # sorted for clean diffs
    path.write_text(",".join(FIELDS) + "\nR,W1,m,nope,population,claude,,x\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown failure type"):
        load_codes(path)
    path.write_text("review,item_id\n", encoding="utf-8")
    with pytest.raises(ValueError, match="missing column"):
        load_codes(path)


def test_missed_includes_are_excluded_team_includes():
    preds = [
        pred("1", "include", "exclude"),
        pred("2", "include", "unsure"),
        pred("3", "exclude", "exclude"),
        pred("4", "include", "include"),
    ]
    assert [p.id for p in missed_includes(preds)] == ["1"]


def test_coverage_finds_uncoded_and_stale():
    codes = [
        Code("R", "W1", "m", "strict_reading", "population", "claude"),
        Code("R", "W9", "m", "misread", "design", "claude"),  # not a miss any more
        Code("Other", "W5", "m", "misread", "design", "claude"),  # a review not being checked
    ]
    misses = {("R", "m"): [pred("W1", "include", "exclude"), pred("W2", "include", "exclude")]}
    cov = coverage(codes, misses)
    assert cov.uncoded == (("R", "m", "W2"),) and cov.stale == (("R", "m", "W9"),)
    assert not cov.complete


def test_tally_and_check_summary():
    codes = [
        Code("R", "1", "a", "strict_reading", "population", "claude", "agree"),
        Code("R", "2", "a", "strict_reading", "population", "claude", "changed"),
        Code("R", "1", "b", "label_question", "population", "claude"),
    ]
    t = tally(codes)
    assert t["a"]["strict_reading"] == 2 and t["b"]["label_question"] == 1
    assert check_summary(codes) == (2, 1, 3)


def test_every_type_has_a_label_and_definition():
    assert all(label and len(defn) > 40 for label, defn in FAILURE_TYPES.values())


def test_agreement_with_a_blind_second_pass(tmp_path):
    codes = [
        Code("R", "1", "claude-haiku-5-5", "strict_reading", "outcome", "claude"),
        Code("R", "1", "claude-opus-5-5", "strict_reading", "outcome", "claude"),
        Code("R", "2", "claude-haiku-5-5", "label_question", "design", "claude"),
        Code("R", "3", "claude-haiku-5-5", "missing_information", "outcome", "claude"),
        Code("R", "4", "claude-haiku-5-5", "label_question", "outcome", "claude"),
    ]
    second = [
        SecondCode("R", "1", "strict_reading", "outcome"),  # same
        SecondCode("R", "2", "label_question", "population"),  # type agrees, criterion doesn't
        SecondCode("R", "3", "label_question", "outcome"),  # type differs
        SecondCode("R", "4", "label_question", "outcome"),  # same
    ]
    a = agreement(codes, second)
    assert (a.records, a.failure, a.criterion, a.both) == (4, 3, 3, 2)
    assert [s.item_id for _, s in a.differ] == ["2", "3"]
    # by hand: observed 3/4; first coder strict 1, label 2, missing 1; second strict 1, label 3
    # expected = (1*1 + 2*3) / 16 = 7/16, kappa = (12/16 - 7/16) / (9/16) = 5/9
    assert a.kappa == pytest.approx(5 / 9)
    with pytest.raises(ValueError, match="no first code"):
        agreement(codes, [SecondCode("R", "9", "misread", "design")])
    path = tmp_path / "second.csv"
    path.write_text("review,item_id,failure,criterion\nR,1,vibes,outcome\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unknown failure type"):
        load_second_pass(path)
