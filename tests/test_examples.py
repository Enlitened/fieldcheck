"""The committed example runs rebuild offline, with or without the downloaded records."""

import functools
import json
import re
import shutil
from pathlib import Path

import pytest

from fieldcheck import report
from fieldcheck.verdict import CAUTIOUS, NOT_SUITABLE, NOT_YET, SECOND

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
    "sanchez-gomez-2024-dev-v2": NOT_YET,
    "sanchez-gomez-2024-test-v2": NOT_YET,
    "van-der-valk-2021-dev-v2": NOT_YET,
    "van-der-valk-2021-test-v2": NOT_YET,
    # M4: the same frozen prompt and test splits, scored once by Sonnet and once by Opus
    "butink-2023-test-v2-sonnet": NOT_YET,
    "filges-2018-test-v2-sonnet": NOT_YET,
    "mejean-2024-test-v2-sonnet": NOT_YET,
    "sanchez-gomez-2024-test-v2-sonnet": SECOND,
    "van-der-valk-2021-test-v2-sonnet": CAUTIOUS,
    "butink-2023-test-v2-opus": NOT_YET,
    "filges-2018-test-v2-opus": NOT_YET,
    "mejean-2024-test-v2-opus": NOT_SUITABLE,
    "sanchez-gomez-2024-test-v2-opus": NOT_YET,
    "van-der-valk-2021-test-v2-opus": NOT_YET,
}
STABILITY = EXAMPLES / "stability"  # stability reruns: two per model per review


@functools.cache
def built(name):
    """A committed run's report data, built once: the tests only read it."""
    return report.build(EXAMPLES / name)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_published_verdicts(name):
    assert built(name).verdict.mode == EXPECTED[name]


def test_published_kappa_intervals():
    """The bootstrap behind each report's kappa interval gives the same digits as when it was published."""
    dev, test = built("filges-2018-dev-v1"), built("butink-2023-test-v2")
    assert dev.routed.kappa_ci == (0.4567659119272599, 0.8495791474341571)
    assert dev.alone.kappa_ci == (0.399620698997561, 0.8304773561811507)
    assert test.routed.kappa_ci == (0.23149340996927953, 0.39010038206527264)
    assert test.alone.kappa_ci == (0.2515066291683398, 0.46960863541907133)


def test_every_example_is_listed():
    assert {p.name for p in EXAMPLES.iterdir() if p.is_dir()} == set(EXPECTED) | {"stability"}
    assert len([p for p in STABILITY.iterdir() if p.is_dir()]) == 2 * 3 * 5


def test_published_comparison_rebuilds(tmp_path, monkeypatch):
    """docs/compare.html's numbers come from the committed runs and failure codes."""
    from fieldcheck import comparison

    # the same data report.build gives, without building every run a second time
    monkeypatch.setattr(comparison, "build", lambda folder, redact=None: built(folder.name))
    folders = [EXAMPLES / n for n in EXPECTED if "-test-" in n] + sorted(STABILITY.iterdir())
    codes = EXAMPLES.parent / "cases" / "systematic-review" / "failure_codes.csv"
    second = codes.with_name("failure_codes_second_pass.csv")
    _, c = comparison.write_comparison(
        folders, tmp_path / "compare.html", codes_path=codes, second_pass_path=second
    )
    assert c.redacted and c.coverage.complete
    assert (c.second_pass.records, c.second_pass.failure, c.second_pass.both) == (15, 11, 10)
    kept = {t.model: (t.recall.successes, t.recall.total) for t in c.totals}
    assert kept == {
        "claude-haiku-5-5": (329, 372),
        "claude-sonnet-5-5": (335, 372),
        "claude-opus-5-5": (317, 372),
    }
    assert set(c.stability) == set(kept)
    # a way of working that only one of the three models reached is provisional on the page
    lone = {r for r in c.reviews if c.lone_pass(r)}
    assert lone == {"Sanchez-Gomez_2024", "van_der_Valk_2021"}
    assert c.best("van_der_Valk_2021") == (CAUTIOUS, ["claude-sonnet-5-5"])
    page = (tmp_path / "compare.html").read_text(encoding="utf-8")
    assert "provisional: only one model reached it" in page
    # every figure in the committed page's tables, and every dot on its chart
    figures = re.compile(r'<td class="num">.*?</td>|<g class="mark">.*?</g>', re.DOTALL)
    published = figures.findall((EXAMPLES.parent / "docs" / "compare.html").read_text(encoding="utf-8"))
    assert len(published) > 200 and figures.findall(page) == published
    # the cautious filter's rule: Sonnet kept 9 includes Haiku's confident excludes dropped, 1 the other way
    cautious = {(r.model_a, r.model_b): (r.only_a, r.only_b) for r in c.cautious_pairs}
    assert cautious[("claude-haiku-5-5", "claude-sonnet-5-5")] == (1, 9)
    # confidence changes move the cautious filter even where decisions held
    flips = {m: (s.cautious.successes, s.cautious.total) for m, (s, _) in c.stability.items()}
    assert flips == {
        "claude-haiku-5-5": (46, 367),
        "claude-sonnet-5-5": (28, 367),
        "claude-opus-5-5": (21, 367),
    }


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
    rows = report.markdown_table([report.table_row(built(n)) for n in sorted(EXPECTED)])
    for line in rows.splitlines()[2:]:
        assert line in published, line
