"""Evaluate on the held-out lab test split (Stage 9).

Run after train_lab.py:  cd backend; uv run python ../scripts/eval_lab.py
Detection (threshold, heuristic, simulation GRU, lab GRU), localisation against the highest-risk
baseline, conformal coverage and offline diagnosis on the incidents. Writes results/lab_eval.json
and appends a section to docs/EVALUATION_LOG.md. Nothing here changes a model.
"""

import argparse
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import (  # noqa: E402
    load_effects,
    load_safety,
    load_scoring,
    load_sla,
    load_topology,
)
from app.detect import evalkit as ek  # noqa: E402
from app.detect.engine import DetectionEngine  # noqa: E402
from app.diagnosis.actions import ActionCatalogue  # noqa: E402
from app.diagnosis.kb import KnowledgeBase  # noqa: E402
from app.diagnosis.orchestrator import IncidentOrchestrator  # noqa: E402
from app.diagnosis.providers import OfflineProvider  # noqa: E402
from app.diagnosis.safety import SafetyGate  # noqa: E402
from app.lab.dataset import (  # noqa: E402
    INTERVAL_S,
    WARM_TICKS,
    load_split,
    run_session,
    window_arrays,
)
from app.ml.artifacts import DEFAULT_MODEL_DIR  # noqa: E402
from app.ml.calibration import empirical_coverage  # noqa: E402
from app.ml.features import build_batch  # noqa: E402
from app.ml.scorer import GruScorer, load_model_status, predict_proba  # noqa: E402
from app.schemas.enums import DataSource  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

DATA = ROOT / "data" / "lab"
LAB_MODEL = ROOT / "backend" / "models" / "gru_lab"


def tick_summary(runs, key: str, score_of) -> dict:
    tp = fp = fn = tn = 0
    scores, labels = [], []
    for run in runs:
        for rec in run.records:
            if rec.tick < WARM_TICKS or rec.ignore:
                continue
            pred = getattr(rec, key)
            tp += rec.positive and pred
            fn += rec.positive and not pred
            fp += (not rec.positive) and pred
            tn += (not rec.positive) and not pred
            scores.append(score_of(rec))
            labels.append(rec.positive)
    p, r, f1 = ek.prf(tp, fp, fn)
    lat, missed = [], 0
    for run in runs:
        start = run.session.start
        if start is None:
            continue
        first = next((x.tick for x in run.records if x.tick >= start and getattr(x, key)), None)
        if first is None:
            missed += 1
        else:
            lat.append((first - start) * INTERVAL_S)
    return {
        "precision": p,
        "recall": r,
        "f1": f1,
        "fpr": fp / (fp + tn) if fp + tn else None,
        "roc_auc": ek.auc(scores, labels),
        "tp": int(tp),
        "fp": int(fp),
        "fn": int(fn),
        "tn": int(tn),
        "scenarios_missed": missed,
        "fault_to_alert_median_s": statistics.median(lat) if lat else None,
    }


def localisation(runs) -> dict:
    faults = [r for r in runs if r.session.truth]
    n = len(faults)

    def share(attr: str, k: int) -> float:
        hits = sum(r.session.truth.node_id in (getattr(r, attr) or [])[:k] for r in faults)
        return hits / n if n else 0.0

    return {
        "scenarios": n,
        "no_incident": sum(r.ranked is None for r in faults),
        "method_top1": share("ranked", 1),
        "method_top3": share("ranked", 3),
        "highest_risk_top1": share("baseline_ranked", 1),
    }


def window_level(status, arrays) -> dict:
    x = build_batch(arrays.x, arrays.base_mean, arrays.base_std, status.loaded.scaler)
    p = predict_proba(status.loaded, x)
    y = arrays.y
    pred = p >= 0.5
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    pr, rc, f1 = ek.prf(tp, fp, fn)
    out = {
        "windows": int(len(y)),
        "positive": int((y == 1).sum()),
        "precision": pr,
        "recall": rc,
        "f1": f1,
        "fpr": fp / max(1, int((y == 0).sum())),
        "roc_auc": ek.auc(list(p), list(y == 1)),
        "coverage": None,
    }
    cal = status.loaded.calibration
    if cal:
        cov = empirical_coverage(p, y, cal)
        out["coverage"] = {**cov, "target": cal.target, "calibration_windows": cal.n, "q": cal.q}
    return out


def diagnose(sessions, scorer, topo, cfg, graph) -> dict:
    """The offline diagnosis of the first incident that is due, per lab fault session."""
    catalogue = ActionCatalogue(load_effects(), graph)
    offline = OfflineProvider(catalogue)
    kb = KnowledgeBase()
    rows = []
    for s in sessions:
        if s.truth is None:
            continue
        engine = DetectionEngine(
            graph, cfg, interval_s=INTERVAL_S, source=DataSource.OPEN5GS_RECORDED, scorer=scorer
        )
        orch = IncidentOrchestrator(
            engine=engine,
            kb=kb,
            provider=offline,
            offline=offline,
            catalogue=catalogue,
            gate=SafetyGate(load_safety(), catalogue),
            diagnose_after_s=15.0,
            provisional_after_s=0.0,
        )
        row = {
            "session": s.id,
            "fault": s.truth.fault_type.value,
            "node": s.truth.node_id,
            "diagnosed": False,
        }
        for t, frames in enumerate(s.frames):
            engine.process_tick(frames)
            if t < s.start:
                continue
            for inc in engine.incidents.live():
                if "provisional" not in row and orch.provisional_due(inc, frames[0].timestamp):
                    early = orch.run_provisional(inc)
                    if early is not None:
                        e = early.diagnosis
                        row["provisional"] = {
                            "correct": getattr(e.fault_type, "value", None) == row["fault"]
                            and e.affected_node == row["node"],
                            "after_s": (t - s.start) * INTERVAL_S,
                        }
            due = [i for i in engine.incidents.live() if orch.due(i, frames[0].timestamp)]
            if not due:
                continue
            outcome = orch.run(due[0])
            d = outcome.diagnosis
            row.update(
                diagnosed=True,
                diagnosed_fault=d.fault_type.value if d.fault_type else None,
                diagnosed_node=d.affected_node,
                action=d.recommended_action.value,
                schema_valid=d.validation_passed,
                action_valid=bool(
                    catalogue.valid_for(d.recommended_action, s.truth.fault_type)
                    and d.validation_passed
                ),
                decision=outcome.safety.decision.value,
                injection_to_audit_s=(t - s.start) * INTERVAL_S,
            )
            break
        row["cause_correct"] = (
            row.get("diagnosed_fault") == row["fault"] and row.get("diagnosed_node") == row["node"]
        )
        rows.append(row)
    n = len(rows)
    times = sorted(r["injection_to_audit_s"] for r in rows if r["diagnosed"])
    first = sorted(
        r.get("provisional", {}).get("after_s", r.get("injection_to_audit_s"))
        for r in rows
        if r["diagnosed"]
    )
    early = [r["provisional"] for r in rows if "provisional" in r]
    return {
        "n": n,
        "diagnosed": sum(r["diagnosed"] for r in rows),
        "cause_correct": sum(r["cause_correct"] for r in rows),
        "fault_type_correct": sum(r.get("diagnosed_fault") == r["fault"] for r in rows),
        "node_correct": sum(r.get("diagnosed_node") == r["node"] for r in rows),
        "action_valid": sum(r.get("action_valid", False) for r in rows),
        "schema_valid": sum(r.get("schema_valid", False) for r in rows),
        "injection_to_audit_p95_s": times[min(len(times) - 1, int(0.95 * len(times)))]
        if times
        else None,
        "injection_to_first_record_p95_s": first[min(len(first) - 1, int(0.95 * len(first)))]
        if first
        else None,
        "provisional": {"n": len(early), "correct": sum(e["correct"] for e in early)},
        "cases": rows,
    }


def num(v, digits: int = 3) -> str:
    return "n/a" if v is None or v != v else f"{v:.{digits}f}"


def markdown(res: dict) -> str:
    m = res["methods"]
    names = {
        "threshold": "Threshold",
        "heuristic": "Heuristic",
        "sim_gru": "GRU (simulation-trained)",
        "lab_gru": "GRU (lab fine-tuned)",
    }
    cols = [k for k in names if k in m]

    def row(label, fn):
        return f"| {label} | " + " | ".join(fn(m[k]) for k in cols) + " |"

    lines = [
        f"### Lab evaluation (Stages 9 and 8), {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        "",
        f"Held-out lab test split: {res['test_sessions']} real sessions ({res['test_faults']} "
        f"faults, {res['test_sessions'] - res['test_faults']} healthy). Tick level through the "
        "real engine. A small sample: one session moves a rate by about 0.1.",
        "",
        "| Metric | " + " | ".join(names[k] for k in cols) + " |",
        "|---|" + "---|" * len(cols),
        row("F1 (tick)", lambda v: num(v["tick"]["f1"])),
        row(
            "Precision / recall",
            lambda v: f"{num(v['tick']['precision'])} / {num(v['tick']['recall'])}",
        ),
        row("False-positive rate", lambda v: num(v["tick"]["fpr"])),
        row("ROC-AUC", lambda v: num(v["tick"]["roc_auc"])),
        row("Sessions missed", lambda v: str(v["tick"]["scenarios_missed"])),
        row("Fault-to-alert median (s)", lambda v: num(v["tick"]["fault_to_alert_median_s"], 1)),
        row("Localisation Top-1", lambda v: num(v["localisation"]["method_top1"], 2)),
        row("Localisation Top-3", lambda v: num(v["localisation"]["method_top3"], 2)),
        row(
            "Highest-risk baseline Top-1", lambda v: num(v["localisation"]["highest_risk_top1"], 2)
        ),
        row("Window F1", lambda v: num(v.get("window", {}).get("f1"))),
        row(
            "Conformal coverage (90% target)",
            lambda v: num((v.get("window", {}).get("coverage") or {}).get("coverage")),
        ),
        row(
            "Mean interval width",
            lambda v: num((v.get("window", {}).get("coverage") or {}).get("mean_width")),
        ),
        row(
            "Diagnosis correct cause and node",
            lambda v: f"{v['diagnosis']['cause_correct']}/{v['diagnosis']['n']}",
        ),
        row(
            "Diagnosis fault type / node",
            lambda v: f"{v['diagnosis']['fault_type_correct']} / {v['diagnosis']['node_correct']}",
        ),
        row(
            "First (provisional) record p95 (s)",
            lambda v: num(v["diagnosis"]["injection_to_first_record_p95_s"], 0),
        ),
        row(
            "Provisional diagnoses correct",
            lambda v: f"{v['diagnosis']['provisional']['correct']}/{v['diagnosis']['provisional']['n']}",
        ),
        row(
            "Confirmed decision p95 (s)",
            lambda v: num(v["diagnosis"]["injection_to_audit_p95_s"], 0),
        ),
        "",
        f"Model used by the app for lab sources: {res['live_model']} (chosen on the val split).",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-log", action="store_true")
    args = ap.parse_args()
    topo, cfg, sla = load_topology(), load_scoring(), load_sla()
    graph = DependencyGraph(topo)
    sessions = load_split(DATA, "test", topo)
    if not sessions:
        raise SystemExit(f"no recorded test sessions in {DATA}")
    arrays = window_arrays(sessions, topo, cfg, graph).usable()

    statuses = {
        "sim_gru": load_model_status(DEFAULT_MODEL_DIR),
        "lab_gru": load_model_status(LAB_MODEL),
    }
    scorers = {"heuristic": None}
    for name, status in statuses.items():
        if status.loaded:
            scorers[name] = GruScorer(status.loaded, status.calibration, cfg)

    methods = {}
    base_runs = [run_session(s, cfg, graph, sla=sla) for s in sessions]
    for name, scorer in scorers.items():
        runs = (
            base_runs
            if scorer is None
            else [run_session(s, cfg, graph, scorer=scorer) for s in sessions]
        )
        methods[name] = {
            "tick": tick_summary(runs, "alert_active", lambda r: r.max_score),
            "localisation": localisation(runs),
            "diagnosis": diagnose(sessions, scorer, topo, cfg, graph),
        }
        if name in statuses:
            methods[name]["window"] = window_level(statuses[name], arrays)
            methods[name]["model_id"] = statuses[name].loaded.model_id
    methods["threshold"] = {
        **methods["heuristic"],
        "tick": tick_summary(base_runs, "threshold_breach", lambda r: float(r.threshold_breach)),
    }

    lab = statuses["lab_gru"].loaded
    use_lab = bool(lab and lab.metadata.get("use_live"))
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    splits = {}
    for s in manifest["sessions"]:
        if (DATA / s["file"]).is_file():
            splits[s["split"]] = splits.get(s["split"], 0) + 1
    res = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "sessions_recorded": sum(splits.values()),
        "splits": splits,
        "test_sessions": len(sessions),
        "test_faults": sum(bool(s.truth) for s in sessions),
        "test_windows": int(len(arrays.y)),
        "live_model": "lab fine-tuned GRU" if use_lab else "simulation-trained GRU",
        "live_method": "lab_gru" if use_lab else "sim_gru",
        "training": lab.metadata.get("training") if lab else None,
        "methods": methods,
    }
    for v in res["methods"].values():  # NaN is not valid JSON
        for block in ("tick", "window"):
            for k, val in list(v.get(block, {}).items()):
                if isinstance(val, float) and np.isnan(val):
                    v[block][k] = None
    (ROOT / "results" / "lab_eval.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    text = markdown(res)
    print(text)
    if not args.no_log:
        log = ROOT / "docs" / "EVALUATION_LOG.md"
        log.write_text(
            log.read_text(encoding="utf-8").rstrip() + "\n\n" + text + "\n", encoding="utf-8"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
