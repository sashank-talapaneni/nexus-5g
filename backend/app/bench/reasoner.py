"""How current the stored reasoner benchmark is (T97).

results/diagnosis_llm.json is written only when a run finishes. An unfinished re-run leaves
its rows in diagnosis_llm_rows.jsonl, and a re-trained lab model makes the lab incidents of
an older report out of date. Both are worked out from the files, so the marks clear
themselves once the missing rows are run.
"""

import json
from pathlib import Path


def _lab_model_id(lab_model_dir: Path) -> str | None:
    try:
        meta = json.loads((lab_model_dir / "metadata.json").read_text(encoding="utf-8"))
        return meta.get("model_id")
    except (OSError, ValueError):
        return None


def completion(report: dict, rows_path: Path, lab_model_dir: Path) -> dict:
    """Rows stored for the report's model against the rows a full run needs."""
    total = sum(v["all"]["n"] for v in report.get("variants", []))
    model = str(report.get("model", "")).removeprefix("ollama/")
    done = None
    if rows_path.is_file():
        keys = set()
        for line in rows_path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if row["model"] == model:
                    keys.add((row["case"], row["variant"]))
            except (ValueError, KeyError, TypeError):
                continue  # a line cut short by a crash is a row still to run
        done = len(keys)
    return {
        "rows_done": done,
        "rows_total": total,
        "partial": done is not None and done < total,
        "lab_out_of_date": report.get("lab_model_id") != _lab_model_id(lab_model_dir),
    }
