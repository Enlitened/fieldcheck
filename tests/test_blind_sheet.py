"""The blind sheet gives nothing away, and its answers score correctly. Nothing is sent."""

import csv
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "dspy_gepa"))
import blind_sheet as sheet  # noqa: E402
import optimize as ex  # noqa: E402

GROUPS = (ex.SUSPECT_LABELS, ex.ARGUABLE, set(sheet.AGREED))


@pytest.fixture
def data():
    ids = sorted(set().union(*GROUPS))
    records = [
        ex.Record(ex.SEARCH_REVIEWS[n % 3], i, f"Title: T{n} <b>\n\nAbstract: about {n}", "include")
        for n, i in enumerate(ids)
    ]
    return ex.Data(records, [], [], {rv: "# Topic\n\nKeep **all**" for rv in ex.SEARCH_REVIEWS}, {})


def write_answers(path, data, decide):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["record", "decision", "reason"])
        for n, r in enumerate(sheet.sheet_records(data), 1):
            w.writerow([n, decide(r.item_id), "because"])
    return path


def test_groups_do_not_overlap():
    assert sum(map(len, GROUPS)) == len(set().union(*GROUPS)) == 24


def test_sheet_has_every_record_and_gives_nothing_away(data):
    page = sheet.build(data)
    assert page.count('<article class="record"') == 24
    assert "T0 &lt;b&gt;" in page and "@@" not in page
    for secret in (*set().union(*GROUPS), *ex.SEARCH_REVIEWS, "opus", "claude", "suspect", "label_"):
        assert secret.lower() not in page.lower()


def test_score(data, tmp_path):
    path = write_answers(tmp_path / "a.csv", data, lambda i: sheet.AGREED.get(i, "exclude"))
    text = sheet.score(data, path)
    assert "12/12" in text and "Usable." in text
    assert "Suspect labels: the reader excluded 7/7" in text
    assert "Arguable misses: the reader excluded 5/5" in text


def test_a_reader_who_excludes_everything_is_not_usable(data, tmp_path):
    assert "NOT USABLE" in sheet.score(data, write_answers(tmp_path / "a.csv", data, lambda i: "exclude"))


def test_unfinished_sheet_is_refused(data, tmp_path):
    with pytest.raises(SystemExit, match="no decision"):
        sheet.score(data, write_answers(tmp_path / "a.csv", data, lambda i: ""))
