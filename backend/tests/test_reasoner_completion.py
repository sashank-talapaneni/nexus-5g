import json
from pathlib import Path

from app.bench.reasoner import completion

REPORT = {"model": "ollama/m", "variants": [{"all": {"n": 2}}, {"all": {"n": 2}}]}


def setup(tmp_path: Path, rows: list[str]) -> tuple[Path, Path]:
    path = tmp_path / "rows.jsonl"
    path.write_text("\n".join(rows), encoding="utf-8")
    (tmp_path / "metadata.json").write_text('{"model_id": "lab-new"}', encoding="utf-8")
    return path, tmp_path


def row(case: str, variant: str, model: str = "m") -> str:
    return json.dumps({"case": case, "variant": variant, "model": model})


def test_unfinished_run_with_an_old_lab_model_is_partial_and_out_of_date(tmp_path: Path):
    rows = [row("a", "x"), row("a", "x"), row("a", "y"), row("b", "x", "other"), '{"case": "b']
    got = completion(REPORT, *setup(tmp_path, rows))
    assert got == {"rows_done": 2, "rows_total": 4, "partial": True, "lab_out_of_date": True}


def test_finished_run_with_the_current_lab_model_carries_no_mark(tmp_path: Path):
    rows = [row(c, v) for c in "ab" for v in "xy"]
    got = completion({**REPORT, "lab_model_id": "lab-new"}, *setup(tmp_path, rows))
    assert not got["partial"] and not got["lab_out_of_date"]
