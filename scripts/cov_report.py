"""Summarise a coverage JSON file by module group (safety, ingestion, scoring, rest).

Run: cd backend; uv run pytest -q --cov=app --cov-report=json:../results/coverage_raw.json; python ../scripts/cov_report.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "results" / "coverage_raw.json"
OUT = ROOT / "results" / "coverage.json"

GROUPS = {
    "safety": ("app/diagnosis/safety.py", "app/diagnosis/actions.py"),
    "ingestion": ("app/ingest/", "app/uploads.py"),
    "scoring": ("app/detect/", "app/ml/"),
}
TARGET = {"safety": 90, "ingestion": 90, "scoring": 90, "rest": 70}


def group_of(path: str) -> str:
    for name, prefixes in GROUPS.items():
        if any(path.startswith(p) for p in prefixes):
            return name
    return "rest"


def main() -> int:
    raw = Path(sys.argv[1]) if len(sys.argv) > 1 else RAW
    data = json.loads(raw.read_text(encoding="utf-8"))
    acc: dict[str, list[int]] = {}
    files = []
    for name, v in data["files"].items():
        path = name.replace("\\", "/")
        s = v["summary"]
        g = group_of(path)
        a = acc.setdefault(g, [0, 0])
        a[0] += s["covered_lines"]
        a[1] += s["num_statements"]
        files.append((g, path, s["percent_covered"], s["num_statements"], s["missing_lines"]))
    out = {"total": round(data["totals"]["percent_covered"], 1), "groups": {}, "files": []}
    for g, (cov, n) in sorted(acc.items()):
        pct = 100 * cov / n
        out["groups"][g] = {
            "percent": round(pct, 1),
            "statements": n,
            "target": TARGET[g],
            "met": pct >= TARGET[g],
        }
    for g, path, pct, n, miss in sorted(files, key=lambda f: (f[0], f[2])):
        out["files"].append(
            {"group": g, "file": path, "percent": round(pct, 1), "statements": n, "missing": miss}
        )
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    for g, v in out["groups"].items():
        print(
            f"{g:10} {v['percent']:5.1f}%  target {v['target']}%  {'ok' if v['met'] else 'BELOW'}"
        )
    print(f"total {out['total']}%")
    for f in out["files"]:
        if f["percent"] < TARGET[f["group"]]:
            print(f"  {f['percent']:5.1f}% {f['statements']:4d} stmts  {f['group']:9} {f['file']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
