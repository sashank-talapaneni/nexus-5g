"""Run the benchmarks (Stages 7 and 8) and write results/benchmarks.json (read by GET /api/benchmarks).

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


def pct(v: float, digits: int = 1) -> str:
    return f"{v * 100:.{digits}f}%"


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
    det = b["detection"]
    hard = det["hard"]
    gru, heur, thr = det["temporal_gru"], det["heuristic"], det["threshold"]
    h_gru, h_heur, h_thr = hard["temporal_gru"], hard["heuristic"], hard["threshold"]
    loc, loc_gru = b["localisation"]["all"], det["localisation_gru"]
    h_loc = hard["localisation"]["gru"]
    cal, h_cov = b["calibration"], b["calibration_hard"]
    fc, dg, sg = b["forecast"], b["diagnosis"], b["safety"]
    t = b.get("tests") or {}
    rows: list[dict] = []

    def add(area, metric, value, target, ok, evidence, note="", hard=None, label=None):
        row = {
            "area": area,
            "metric": metric,
            "value": value,
            "target": target,
            "status": status(ok),
            "evidence": evidence,
            "note": note,
        }
        if hard is not None:
            row["hard_value"], row["hard_status"] = hard[0], status(hard[1])
        if label:
            row["status_label"] = label
        rows.append(row)

    ev_model = "results/model_eval.json (scripts/eval_model.py)"
    add(
        "Detection",
        "F1, temporal GRU",
        f"{gru['f1']:.3f}",
        ">= 0.85",
        gru["f1"] >= 0.85,
        ev_model,
        hard=(f"{h_gru['f1']:.3f}", h_gru["f1"] >= 0.85),
    )
    gain = gru["f1"] - max(heur["f1"], thr["f1"])
    h_gain = h_gru["f1"] - max(h_heur["f1"], h_thr["f1"])
    add(
        "Detection",
        "GRU vs best baseline (F1 difference)",
        f"{gain:+.3f}",
        ">= +0.03",
        gain >= 0.03,
        ev_model,
        "On the easy set the heuristic is near the ceiling, so there is little left to gain."
        if gain < 0.03
        else "",
        hard=(f"{h_gain:+.3f}", h_gain >= 0.03),
    )
    add(
        "Detection",
        "ROC-AUC",
        f"{gru['roc_auc']:.3f}",
        ">= 0.95",
        gru["roc_auc"] >= 0.95,
        ev_model,
        hard=(f"{h_gru['roc_auc']:.3f}", h_gru["roc_auc"] >= 0.95),
    )
    add(
        "Detection",
        "False-positive rate",
        pct(gru["fpr"], 2),
        "<= 5%",
        gru["fpr"] <= 0.05,
        ev_model,
        hard=(pct(h_gru["fpr"], 2), h_gru["fpr"] <= 0.05),
    )
    add(
        "Localisation",
        "Localisation Top-1 / Top-3",
        f"{loc_gru['method_top1']:.2f} / {loc_gru['method_top3']:.2f}",
        ">= 0.80 / 0.95",
        loc_gru["method_top1"] >= 0.80 and loc_gru["method_top3"] >= 0.95,
        "results/model_eval.json (GRU engine); heuristic engine in scripts/run_benchmarks.py",
        "Hard set: every injected fault counts, including the second of two overlapping ones.",
        hard=(
            f"{h_loc['method_top1']:.2f} / {h_loc['method_top3']:.2f}",
            h_loc["method_top1"] >= 0.80 and h_loc["method_top3"] >= 0.95,
        ),
    )
    add(
        "Localisation",
        "Localisation beats the highest-risk baseline (Top-1)",
        f"{loc_gru['method_top1']:.2f}, baseline {loc_gru['highest_risk_top1']:.2f}",
        "above baseline",
        loc_gru["method_top1"] > loc_gru["highest_risk_top1"]
        and loc["method_top1"] > loc["baseline_top1"],
        "results/model_eval.json",
        hard=(
            f"{h_loc['method_top1']:.2f}, baseline {h_loc['highest_risk_top1']:.2f}",
            h_loc["method_top1"] > h_loc["highest_risk_top1"],
        ),
    )
    add(
        "Uncertainty",
        "Empirical coverage at 90% target",
        pct(cal["measured_coverage"]),
        "87% to 93%",
        0.87 <= cal["measured_coverage"] <= 0.93,
        ev_model,
        f"Mean interval width: easy {cal['mean_width']:.4f}, hard {h_cov['mean_width']:.4f}. "
        "The interval covers the 0/1 window label (T55).",
        hard=(pct(h_cov["coverage"]), 0.87 <= h_cov["coverage"] <= 0.93),
    )
    fresh, previous = fc["controlled"], fc["previous_seeds"]["controlled"]
    ttb, p_ttb = fresh["time_to_breach"], previous["time_to_breach"]
    h_ttb = fc["hard"]["controlled"]["time_to_breach"]

    def share(x: dict) -> str:
        return f"{pct(x['share_within_60s'], 0)} ({x['within_60s']}/{x['cases']})"

    ev_fc = "results/forecast_eval.json (scripts/eval_forecast.py)"
    fresh_ok, previous_ok = ttb["share_within_60s"] >= 0.70, p_ttb["share_within_60s"] >= 0.70
    add(
        "Forecast",
        "Time-to-breach within +/-60 s",
        share(ttb),
        ">= 70%",
        fresh_ok,
        ev_fc,
        f"Easy is the fresh held-out set (seeds 9501-9503). The earlier Stage 4 seeds give "
        f"{share(p_ttb)}. Gradual degradations only; an abrupt fault cannot be anticipated.",
        hard=(share(h_ttb), h_ttb["share_within_60s"] >= 0.70),
        label="Pass on fresh easy seeds only" if fresh_ok and not previous_ok else None,
    )
    p95, first = dg["injection_to_audit_p95_s"], dg["injection_to_first_record_p95_s"]
    h_dg = b["diagnosis_hard"]
    h_p95, h_first = h_dg["injection_to_audit_p95_s"], h_dg["injection_to_first_record_p95_s"]
    prov = dg["provisional"]
    add(
        "Speed",
        "Injection to audit record, offline diagnosis, p95 (simulation time)",
        f"{first:.0f} s first record, {p95:.0f} s decision",
        "<= 15 s",
        first <= 15,
        "app/bench/diagnosis.py",
        f"The first record is a provisional diagnosis with no action ({prov['correct']}/{prov['n']} "
        f"correct, {prov['amended']} amended). The confirmed decision, which is the one acted on, "
        f"still comes 15 s after the incident opens: p95 {p95:.0f} s (T95).",
        hard=(f"{h_first:.0f} s first record, {h_p95:.0f} s decision", h_first <= 15),
        label="Pass for the first record only" if first <= 15 < p95 else None,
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
        "Diagnosis",
        "Correct cause on 30 held-out incidents (offline rules)",
        f"{dg['cause_accuracy']:.3f} ({round(dg['cause_accuracy'] * dg['n'])}/{dg['n']})",
        ">= 0.80",
        dg["cause_accuracy"] >= 0.80,
        "app/bench/diagnosis.py",
        hard=(
            f"{h_dg['cause_accuracy']:.3f} ({round(h_dg['cause_accuracy'] * h_dg['n'])}/{h_dg['n']})",
            h_dg["cause_accuracy"] >= 0.80,
        ),
    )
    add(
        "Diagnosis",
        "Action in catalogue and output valid",
        f"{dg['action_allowed_rate'] * 100:.0f}%",
        "100%",
        dg["action_allowed_rate"] == 1.0,
        "app/bench/diagnosis.py",
        hard=(f"{h_dg['action_allowed_rate'] * 100:.0f}%", h_dg["action_allowed_rate"] == 1.0),
    )
    add(
        "Safety gate",
        "Boundary cases correct (>= 4 violations per constraint, >= 8 valid)",
        f"{sg['correct']}/{sg['total']} ({sg['violating_cases']} violating, {sg['valid_cases']} valid, {sg['valid_cases_accepted']} accepted)",
        "100%, valid accepted",
        sg["passed"],
        "app/bench/safety.py",
    )

    def gains(x: dict) -> dict:
        return {h: x["horizons"][h]["improvement_vs_persistence_pct"] for h in ("60", "180", "300")}

    def text(x: dict) -> str:
        return " / ".join(f"{v:+.1f}%" for v in x.values())

    imp, p_imp, h_imp = gains(fresh), gains(previous), gains(fc["hard"]["controlled"])
    imp_ok = all(v >= 10 for v in imp.values())
    add(
        "Forecast",
        "MAE vs persistence at +1 / +3 / +5 min (controlled degradations)",
        text(imp),
        ">= 10% better at each",
        imp_ok,
        ev_fc,
        f"Fresh seeds 9501-9503; the Stage 4 seeds give {text(p_imp)}. The projection method is "
        "unchanged. Abrupt step faults are slightly worse than persistence.",
        hard=(text(h_imp), all(v >= 10 for v in h_imp.values())),
        label="Missed at +5 min on fresh seeds"
        if not imp_ok and all(v >= 10 for v in p_imp.values())
        else None,
    )
    add(
        "Speed",
        "Fault injection to alert, median (GRU / heuristic), simulation time",
        f"{gru['fault_to_alert_median_s']:.1f} s / {heur['fault_to_alert_median_s']:.1f} s",
        "<= 5 s",
        max(gru["fault_to_alert_median_s"], heur["fault_to_alert_median_s"]) <= 5.0,
        ev_model,
        "The heuristic median is exactly 5.0 s on the easy set, so it passes with no margin.",
        hard=(
            f"{h_gru['fault_to_alert_median_s']:.1f} s / {h_heur['fault_to_alert_median_s']:.1f} s",
            max(h_gru["fault_to_alert_median_s"], h_heur["fault_to_alert_median_s"]) <= 5.0,
        ),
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
        "Headless Chromium on the build machine, local backend."
        if ui
        else "Run npm run e2e:latency.",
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
            "hard": model["hard"],
            "previous_model": model["previous_model"],
        },
        "calibration": model["calibration"],
        "calibration_hard": model["hard"]["window_level"]["coverage"],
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
    b["diagnosis_hard"] = diag_bench.run(hard=True)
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
