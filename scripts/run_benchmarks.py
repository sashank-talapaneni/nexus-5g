"""Run the Stage 7 benchmarks and write results/benchmarks.json (read by GET /api/benchmarks).

Run:   cd backend; uv run python ../scripts/run_benchmarks.py [--with-tests] [--with-detection]

What this runs fresh every time (about a minute): localisation on held-out seeds 9001-9003, the
safety-gate case table, and the 30-incident diagnosis benchmark (seeds 9101+).
What it reads: detection, calibration and forecast results written by eval_model.py and
eval_forecast.py (slow GRU runs). `--with-detection` re-runs eval_model.py first.
`--with-tests` runs the failure-scenario and golden-path tests and records the counts.
Every row of `targets` is one Part 4 pass mark: value, target, pass / fail / not_measured, evidence.
Nothing here is tuned on the held-out seeds (T43).
"""

import argparse
import json
import os
import platform
import re
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

import eval_localisation as el  # noqa: E402

from app.bench import diagnosis as diag_bench  # noqa: E402
from app.bench import safety as safety_bench  # noqa: E402
from app.detect import evalkit as ek  # noqa: E402

RESULTS = ROOT / "results"
OUT = RESULTS / "benchmarks.json"


def localisation() -> dict:
    seeds = ek.HELD_OUT_SEEDS
    el._init()
    scenarios = ek.make_scenarios(seeds, el._CTX["topo"], healthy_per_seed=0)
    with ProcessPoolExecutor(max_workers=4, initializer=el._init) as ex:
        results = list(ex.map(el._run, scenarios, chunksize=4))
    faults = [r for r in results if r.ground_truth is not None]
    masked = [r for r in faults if r.scenario.fault["downstream_gain"] >= 1.5]
    by_type: dict[str, list] = {}
    for r in faults:
        by_type.setdefault(r.ground_truth.node_id.split("_")[0], []).append(r)
    return {
        "scorer": "heuristic engine (the GRU run is in detection.localisation_gru)",
        "seeds": seeds,
        "all": el.summarise(faults),
        "downstream_looks_worse": el.summarise(masked),
        "by_source_node_type": {k: el.summarise(v) for k, v in sorted(by_type.items())},
    }


def pytest_run(args: list[str]) -> dict:
    proc = subprocess.run(
        ["uv", "run", "pytest", "-q", "-p", "no:cacheprovider", *args],
        cwd=ROOT / "backend",
        capture_output=True,
        text=True,
    )
    tail = proc.stdout.strip().splitlines()[-1] if proc.stdout.strip() else ""
    passed = int((re.search(r"(\d+) passed", tail) or [0, 0])[1])
    failed = int((re.search(r"(\d+) failed", tail) or [0, 0])[1])
    return {"passed": passed, "failed": failed, "ok": proc.returncode == 0, "summary": tail}


def status(ok: bool | None) -> str:
    return "not_measured" if ok is None else ("pass" if ok else "fail")


def build_targets(b: dict) -> list[dict]:
    det, model = b["detection"], b["detection"]
    gru, heur, thr = det["temporal_gru"], det["heuristic"], det["threshold"]
    best_base = max(heur["f1"], thr["f1"])
    loc, loc_gru = b["localisation"]["all"], b["detection"]["localisation_gru"]
    cal, fc = b["calibration"], b["forecast"]
    dg, sg = b["diagnosis"], b["safety"]
    t = b.get("tests") or {}
    ctrl = fc["controlled"]["horizons"]
    ttb = fc["controlled"]["time_to_breach"]
    rows: list[dict] = []

    def add(area, metric, value, target, ok, evidence, note=""):
        rows.append(
            {
                "area": area,
                "metric": metric,
                "value": value,
                "target": target,
                "status": status(ok),
                "evidence": evidence,
                "note": note,
            }
        )

    ev_model = "results/model_eval.json (scripts/eval_model.py)"
    add("Detection", "F1, temporal GRU", f"{gru['f1']:.3f}", ">= 0.85", gru["f1"] >= 0.85, ev_model)
    add(
        "Detection",
        "ROC-AUC / false-positive rate",
        f"{gru['roc_auc']:.3f} / {gru['fpr'] * 100:.2f}%",
        ">= 0.95 / <= 5%",
        gru["roc_auc"] >= 0.95 and gru["fpr"] <= 0.05,
        ev_model,
    )
    gain = gru["f1"] - best_base
    add(
        "Detection",
        "GRU vs best baseline (F1 difference)",
        f"{gain:+.3f}",
        ">= +0.03",
        gain >= 0.03,
        ev_model,
        "The heuristic baseline is near the ceiling on this easy simulator, so the GRU did not clearly help detection."
        if gain < 0.03
        else "",
    )
    add(
        "Localisation",
        "Top-1 source node (GRU engine / heuristic engine)",
        f"{loc_gru['method_top1']:.3f} / {loc['method_top1']:.3f}",
        ">= 0.80",
        min(loc_gru["method_top1"], loc["method_top1"]) >= 0.80,
        "scripts/run_benchmarks.py, results/model_eval.json",
    )
    add(
        "Localisation",
        "Top-3 and beats highest-risk baseline (top-1 baseline)",
        f"{loc['method_top3']:.3f}, baseline {loc['baseline_top1']:.3f}",
        ">= 0.95 and above baseline",
        loc["method_top3"] >= 0.95
        and loc["method_top1"] > loc["baseline_top1"]
        and loc_gru["method_top1"] > loc_gru["highest_risk_top1"],
        "scripts/run_benchmarks.py",
    )
    add(
        "Uncertainty",
        "Calibration windows",
        f"{cal['n']:,}",
        ">= 1,000",
        cal["n"] >= 1000,
        ev_model,
    )
    add(
        "Uncertainty",
        "Empirical coverage at 90% target",
        f"{cal['measured_coverage'] * 100:.1f}%",
        "87% to 93%",
        0.87 <= cal["measured_coverage"] <= 0.93,
        ev_model,
        "Interval covers the 0/1 window label; it is almost a point because the model is very sharp (T55).",
    )
    add(
        "Diagnosis",
        "Correct cause on 30 held-out incidents (offline rules)",
        f"{dg['cause_accuracy']:.3f} ({round(dg['cause_accuracy'] * dg['n'])}/{dg['n']})",
        ">= 0.80",
        dg["cause_accuracy"] >= 0.80,
        "app/bench/diagnosis.py",
    )
    add(
        "Diagnosis",
        "Action in catalogue and output valid",
        f"{dg['action_allowed_rate'] * 100:.0f}%",
        "100%",
        dg["action_allowed_rate"] == 1.0,
        "app/bench/diagnosis.py",
    )
    add(
        "Safety gate",
        "Boundary cases correct (>= 4 violations per constraint, >= 8 valid)",
        f"{sg['correct']}/{sg['total']} ({sg['violating_cases']} violating, {sg['valid_cases']} valid, {sg['valid_cases_accepted']} accepted)",
        "100%, valid accepted",
        sg["passed"],
        "app/bench/safety.py",
    )
    imp = {h: ctrl[h]["improvement_vs_persistence_pct"] for h in ("60", "180", "300")}
    add(
        "Forecast",
        "MAE vs persistence at +1 / +3 / +5 min (controlled degradations)",
        " / ".join(f"{imp[h]:+.1f}%" for h in ("60", "180", "300")),
        ">= 10% better at each",
        all(v >= 10 for v in imp.values()),
        "results/forecast_eval.json (scripts/eval_forecast.py)",
        "Abrupt step faults are reported separately and are slightly worse than persistence.",
    )
    add(
        "Forecast",
        "Time-to-breach within +/-60 s",
        f"{ttb['share_within_60s'] * 100:.0f}% ({ttb['within_60s']}/{ttb['cases']})",
        ">= 70%",
        ttb["share_within_60s"] >= 0.70,
        "results/forecast_eval.json",
        "Estimate runs late when a ramp curves or flattens near the limit. Not tuned on held-out data.",
    )
    add(
        "Speed",
        "Fault injection to alert, median (GRU / heuristic), simulation time",
        f"{gru['fault_to_alert_median_s']:.1f} s / {heur['fault_to_alert_median_s']:.1f} s",
        "<= 5 s",
        max(gru["fault_to_alert_median_s"], heur["fault_to_alert_median_s"]) <= 5.0,
        ev_model,
        "The heuristic median is exactly 5.0 s, so it passes with no margin (two ticks of hysteresis).",
    )
    p95 = dg["injection_to_audit_p95_s"]
    add(
        "Speed",
        "Injection to audit record, offline diagnosis, p95 (simulation time)",
        f"{p95:.0f} s (median {dg['injection_to_audit_median_s']:.0f} s)",
        "<= 15 s",
        p95 <= 15,
        "app/bench/diagnosis.py",
        "The alert needs about 5 s and diagnosis waits 15 s so ramping faults settle (T45, T66). Waiting 10 s gave p95 20 s; waiting 5 s reached 15 s but mislabelled 5 of 6 congestion cases (sensitivity run, not used for tuning).",
    )
    ui = (b.get("performance") or {}).get("ui_update_latency")
    add(
        "Speed",
        "UI update after a new frame (WebSocket frame to Dashboard DOM)",
        f"median {ui['median_ms']:.0f} ms, p95 {ui['p95_ms']:.0f} ms ({ui['runs']} frames)"
        if ui
        else "not measured",
        "<= 1,000 ms",
        (ui["p95_ms"] <= 1000) if ui else None,
        "results/performance.json (frontend e2e/latency.mjs, npm run e2e:latency)",
        "Headless Chromium on the build machine, local backend." if ui else "Run npm run e2e:latency.",
    )
    add(
        "Engineering",
        "Golden path (inject UPF congestion to audit record) test",
        "ran" if t.get("golden") else "not run in this invocation",
        "passes",
        (t["golden"]["ok"] if t.get("golden") else None),
        "backend/tests/test_orchestrator.py::test_golden_path_upf_congestion_ends_in_a_stored_audit_record",
    )
    cov = b.get("coverage") or {}
    groups = cov.get("groups") or {}
    needed = ("safety", "ingestion", "scoring", "rest")
    have = all(k in groups for k in needed)
    add(
        "Engineering",
        "Backend line coverage (safety, ingestion, scoring >= 90%; rest >= 70%)",
        ", ".join(f"{k} {groups[k]['percent']:.1f}%" for k in needed) if have else "not measured",
        ">= 90% / >= 70%",
        all(groups[k]["met"] for k in needed) if have else None,
        "results/coverage.json (pytest-cov, scripts/cov_report.py)",
        f"Whole backend {cov['total']:.1f}%. Groups: safety = gate and action catalogue; ingestion = "
        "app/ingest and uploads; scoring = detect and ml; rest = everything else in app/."
        if have
        else "Run pytest with --cov and scripts/cov_report.py.",
    )
    fm = t.get("failures")
    add(
        "Reliability",
        "All failure scenarios in roadmap 16.2",
        f"{fm['passed']} passed, {fm['failed']} failed" if fm else "not run in this invocation",
        "pass",
        fm["ok"] if fm else None,
        "backend/tests/test_stage7_failures.py",
    )
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--with-tests", action="store_true")
    ap.add_argument("--with-detection", action="store_true")
    args = ap.parse_args()

    if args.with_detection:
        subprocess.run(
            ["uv", "run", "python", "../scripts/eval_model.py", "--no-log"],
            cwd=ROOT / "backend",
            check=True,
        )

    model = json.loads((RESULTS / "model_eval.json").read_text(encoding="utf-8"))
    forecast = json.loads((RESULTS / "forecast_eval.json").read_text(encoding="utf-8"))
    b: dict = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "environment": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "data": "simulator only; held-out seeds, never tuned on (T43)",
        },
        "detection": {
            "model_id": model["model_id"],
            "seeds": model["seeds"],
            "scenarios": model["scenarios"],
            "threshold": model["threshold"],
            "heuristic": model["heuristic"],
            "temporal_gru": model["temporal_gru"],
            "by_fault_type": model["by_fault_type"],
            "window_level": model["window_level"],
            "latency_ms": model["latency_ms"],
            "localisation_gru": model["localisation"]["gru"],
            "localisation_heuristic": model["localisation"]["heuristic"],
        },
        "calibration": model["calibration"],
        "forecast": forecast,
    }
    for name, key in (("performance", "performance"), ("coverage", "coverage")):
        f = RESULTS / f"{name}.json"
        if f.exists():
            b[key] = json.loads(f.read_text(encoding="utf-8"))
    print("localisation ...", flush=True)
    b["localisation"] = localisation()
    print("safety gate ...", flush=True)
    b["safety"] = safety_bench.run()
    print("diagnosis ...", flush=True)
    b["diagnosis"] = diag_bench.run()
    if args.with_tests:
        print("tests ...", flush=True)
        b["tests"] = {
            "failures": pytest_run(["tests/test_stage7_failures.py"]),
            "golden": pytest_run(
                [
                    "tests/test_orchestrator.py::test_golden_path_upf_congestion_ends_in_a_stored_audit_record"
                ]
            ),
        }
    elif OUT.exists():
        b["tests"] = json.loads(OUT.read_text(encoding="utf-8")).get("tests")
    b["targets"] = build_targets(b)
    OUT.write_text(json.dumps(b, indent=2), encoding="utf-8")
    for r in b["targets"]:
        print(
            f"{r['status'].upper():13} {r['area']:13} {r['metric']}: {r['value']} (target {r['target']})"
        )
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
