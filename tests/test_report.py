"""End-to-end: QC run and PDF report on the real test line (skipped if not downloaded)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from mbes_qc.qc import run_qc, write_json
from mbes_qc.report import build_report, load_cruise_metadata

DATA = Path(__file__).resolve().parents[1] / "data" / "FBR20240522"
LINE = DATA / "multibeam" / "level_00" / "FBR20240522_RAW_EM302" / "0333_20240523_220801_FugroBrasilis.all"


@pytest.mark.skipif(not LINE.exists(), reason="run scripts/download_data.py --lines 0333 --products raw meta")
def test_run_and_report(tmp_path: Path):
    run = run_qc([LINE], order="2", cell=50.0, log=lambda *_: None)
    ids = [r.id for r in run.results]
    assert ids == ["A1", "A2", "A3", "A4", "A5", "C1", "C2", "C3", "D2", "D4", "D5", "E2", "E3", "E5"]
    status = {r.id: r.status for r in run.results}
    assert status["A1"] == "PASS"
    assert status["C1"] == "FAIL"  # the 2020 profile

    write_json(run, tmp_path / "qc.json")
    js = json.loads((tmp_path / "qc.json").read_text(encoding="utf-8"))
    assert js["s44_order"] == "Order 2" and len(js["results"]) == 14

    meta = load_cruise_metadata(LINE.parent)
    pdf = build_report(run, tmp_path / "report.pdf", meta=meta, notes=["test remark"])
    head = pdf.read_bytes()[:5]
    assert head == b"%PDF-"
    assert pdf.stat().st_size > 50_000
