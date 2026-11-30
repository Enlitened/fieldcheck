"""The committed example run rebuilds offline, with or without the downloaded records."""

import json
import shutil
from pathlib import Path

from fieldcheck import report
from fieldcheck.verdict import CAUTIOUS, NOT_YET

EXAMPLE = Path(__file__).parent.parent / "examples" / "filges-2018-haiku-dev"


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
