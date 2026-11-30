"""The committed example runs rebuild offline, with or without the downloaded records."""

import json
import shutil
from pathlib import Path

import pytest

from fieldcheck import report
from fieldcheck.verdict import CAUTIOUS, NOT_YET, SECOND

EXAMPLES = Path(__file__).parent.parent / "examples"
EXAMPLE = EXAMPLES / "filges-2018-dev-v1"

# The verdict each committed real run gets. If a code change moves one, the published
# results have changed: update the README's results section along with this table.
EXPECTED = {
    "butink-2023-test-v2": NOT_YET,
    "mejean-2024-test-v2": NOT_YET,
    "filges-2018-dev-v1": NOT_YET,
    "filges-2018-dev-v2": NOT_YET,
    "filges-2018-test-v2": NOT_YET,
    "sanchez-gomez-2024-dev-v2": SECOND,
    "sanchez-gomez-2024-test-v2": SECOND,
    "van-der-valk-2021-dev-v2": SECOND,
    "van-der-valk-2021-test-v2": SECOND,
}


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_published_verdicts(name):
    assert report.build(EXAMPLES / name).verdict.mode == EXPECTED[name]


def test_every_example_is_listed():
    assert {p.name for p in EXAMPLES.iterdir() if p.is_dir()} == set(EXPECTED)


def test_example_run_rebuilds(tmp_path):
    path, data = report.write_report(EXAMPLE, out=tmp_path / "report.html", redact=True)
    assert data.verdict.mode == NOT_YET
    cautious = data.evidence.option(CAUTIOUS)
    assert (cautious.recall.successes, cautious.recall.total, cautious.ruled_out) == (16, 16, 237)
    assert data.summary["cost_usd"] == 0.02
    assert "Not yet shown" in path.read_text(encoding="utf-8")


def test_example_run_without_the_records(tmp_path):
    copy = tmp_path / "run"
    shutil.copytree(EXAMPLE, copy)
    meta = json.loads((copy / "config.json").read_text(encoding="utf-8"))
    meta["config"]["items"] = "missing/items.csv"
    meta["config"]["criteria"] = str(EXAMPLE / meta["config"]["criteria"])
    (copy / "config.json").write_text(json.dumps(meta), encoding="utf-8")
    _, data = report.write_report(copy, out=tmp_path / "report.html")
    assert data.verdict.mode == NOT_YET
    assert any("wasn't found" in n for n in data.notes)


def test_results_table(capsys):
    from fieldcheck import cli

    assert cli.main(["table", str(EXAMPLE)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("| Review | Split | Model | Prompt |")
    assert out[2].startswith("| Filges_2018 | dev | Claude Haiku 5.5 | screening-v1 | 277 | 16 | 12/16 (75%")
    assert "| Not yet shown (provisional) | $0.02 |" in out[2]


def test_published_table_matches_the_runs():
    """Every row in examples/README.md's results table is what `fieldcheck table` prints now."""
    published = (EXAMPLES / "README.md").read_text(encoding="utf-8")
    rows = report.markdown_table([report.table_row(report.build(EXAMPLES / n)) for n in sorted(EXPECTED)])
    for line in rows.splitlines()[2:]:
        assert line in published, line
