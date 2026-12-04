"""Held-out evaluation of the GRU against the threshold baseline and the heuristic (Stages 4, 8).

Run (after train_model.py):  cd backend; uv run python ../scripts/eval_model.py
Uses test splits only: the easy set (seeds 9001-9003, the same scenarios as the Stage 2 evaluation)
and the hard set (seeds 29001-29003). The previous checkpoint (gru_v1) is run on both too. Every
method runs through the real DetectionEngine (hysteresis alerts included) on identical frames.
Tick level: positive = a fault is active, ticks in the ramp-down tail are ignored, prediction = an
alert is active. Writes results/model_eval.json and appends a section to docs/EVALUATION_LOG.md.
"""

import argparse
import json
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_sla, load_topology  # noqa: E402
from app.detect import evalkit as ek  # noqa: E402
from app.detect.engine import DetectionEngine  # noqa: E402
from app.detect.scoring import HeuristicScorer, ThresholdScorer  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR  # noqa: E402
from app.ml.calibration import empirical_coverage  # noqa: E402
from app.ml.dataset import HARD_SPLIT_SEEDS, SPLIT_SEEDS, Arrays  # noqa: E402
from app.ml.features import build_batch  # noqa: E402
from app.ml.scorer import GruScorer, load_model_status, predict_proba  # noqa: E402
from app.sim.engine import Simulator  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

WARM_TICKS = 30
PREVIOUS_MODEL = DEFAULT_MODEL_DIR.parent / "gru_v1"
_CTX: dict = {}


def _init() -> None:
    torch.set_num_threads(1)  # one process per core; threads inside each only fight each other
    topo = load_topology()
    cfg = load_scoring()
    status = load_model_status()
    if status.loaded is None:
        raise SystemExit(f"model unavailable: {status.reason}")
    previous = load_model_status(PREVIOUS_MODEL)
    _CTX.update(
        old=GruScorer(previous.loaded, previous.calibration, cfg),
        old_status=previous,
        topo=topo,
        cfg=cfg,
        sla=load_sla(),
        graph=DependencyGraph(topo),
        gru=GruScorer(status.loaded, status.calibration, cfg),
        status=status,
    )


def _run(sc: ek.EvalScenario):
    if not _CTX:
        _init()
    base = ek.run_scenario(sc, _CTX["topo"], _CTX["cfg"], _CTX["sla"], _CTX["graph"])
    gru = ek.run_scenario(
        sc,
        _CTX["topo"],
        _CTX["cfg"],
        _CTX["sla"],
        _CTX["graph"],
        with_threshold=False,
        scorer=_CTX["gru"],
    )
    old = ek.run_scenario(
        sc,
        _CTX["topo"],
        _CTX["cfg"],
        _CTX["sla"],
        _CTX["graph"],
        with_threshold=False,
        scorer=_CTX["old"],
    )
    return base, gru, old


def counts(results, key: str):
    tp = fp = fn = tn = 0
    for r in results:
        for rec in r.records:
            if rec.tick < WARM_TICKS or rec.ignore:
                continue
            pred = getattr(rec, key)
            if rec.positive and pred:
                tp += 1
            elif rec.positive:
                fn += 1
            elif pred:
                fp += 1
            else:
                tn += 1
    return tp, fp, fn, tn


def summarise(results, key: str, score_of) -> dict:
    tp, fp, fn, tn = counts(results, key)
    p, r, f1 = ek.prf(tp, fp, fn)
    scores, labels = [], []
    for res in results:
        for rec in res.records:
            if rec.tick >= WARM_TICKS and not rec.ignore:
                scores.append(score_of(rec))
                labels.append(rec.positive)
    lat, missed = [], 0
    for res in results:
        if res.scenario.fault:
            start = res.scenario.fault["start_tick"]
            first = next((x.tick for x in res.records if x.tick >= start and getattr(x, key)), None)
            if first is None:
                missed += 1
            else:
                lat.append((first - start) * ek.INTERVAL_S)
    return {
        "precision": p,
        "recall": r,
        "f1": f1,
        "fpr": fp / (fp + tn) if fp + tn else float("nan"),
        "roc_auc": ek.auc(scores, labels),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "tn": tn,
        "scenarios_missed": missed,
        "fault_to_alert_median_s": statistics.median(lat) if lat else float("nan"),
        "fault_to_alert_p95_s": sorted(lat)[int(0.95 * (len(lat) - 1))] if lat else float("nan"),
    }


def topk(ranked, truth, k):
    return bool(ranked) and truth in ranked[:k]


def localisation(results) -> dict:
    faults = [r for r in results if r.ground_truth is not None]
    n = len(faults)
    return {
        "scenarios": n,
        "method_top1": sum(topk(r.ranked, r.ground_truth.node_id, 1) for r in faults) / n,
        "method_top3": sum(topk(r.ranked, r.ground_truth.node_id, 3) for r in faults) / n,
        "highest_risk_top1": sum(topk(r.baseline_ranked, r.ground_truth.node_id, 1) for r in faults)
        / n,
    }


def localisation_per_fault(results) -> dict:
    """Hard set: every injected fault counts, also the second one of an overlapping pair."""
    items = [i for r in results for i in r.per_fault]
    n = len(items)
    return {
        "scenarios": sum(bool(r.per_fault) for r in results),
        "faults": n,
        "method_top1": sum(i.top1 for i in items) / n,
        "method_top3": sum(i.top3 for i in items) / n,
        "highest_risk_top1": sum(i.baseline_top1 for i in items) / n,
        "highest_risk_top3": sum(i.baseline_top3 for i in items) / n,
        "never_alerted": sum(i.alerted_tick is None for i in items),
    }


def latency_microbench(topo, cfg, sla, graph, gru, n: int = 600) -> dict:
    """Time each scorer on identical (window, baseline) pairs, single window per call, CPU."""
    pairs = []

    def hook(node_id, window, baseline):
        pairs.append((window, baseline))

    sim = Simulator(topo, seed=777, interval_s=ek.INTERVAL_S)
    eng = DetectionEngine(graph, cfg, interval_s=ek.INTERVAL_S, window_hook=hook)
    for _ in range(80):
        eng.process_tick(sim.step())
    pairs = pairs[-n:]
    heur, thr = HeuristicScorer(cfg), ThresholdScorer(cfg, sla)
    out = {}
    for name, fn in (
        ("threshold", lambda w, b: thr.score(w, b)),
        ("heuristic", lambda w, b: heur.score(w, b)),
        ("temporal_gru", lambda w, b: gru.score(w, b)),
    ):
        for w, b in pairs[:20]:
            fn(w, b)  # warm-up
        t = []
        for w, b in pairs:
            t0 = time.perf_counter()
            fn(w, b)
            t.append((time.perf_counter() - t0) * 1000.0)
        out[name] = {
            "median_ms": float(np.median(t)),
            "p95_ms": float(np.percentile(t, 95)),
            "windows": len(t),
        }
    return out


def window_level(loaded, split: str = "test") -> dict:
    """Plain per-window metrics of the GRU on the test split (no alert hysteresis)."""
    test = Arrays.load(ROOT / "results" / "dataset" / f"{split}.npz").usable()
    x = build_batch(test.x, test.base_mean, test.base_std, loaded.scaler)
    p = np.concatenate([predict_proba(loaded, x[i : i + 4096]) for i in range(0, len(x), 4096)])
    y = test.y
    pred = p >= 0.5
    tp, fp = int((pred & (y == 1)).sum()), int((pred & (y == 0)).sum())
    fn, tn = int((~pred & (y == 1)).sum()), int((~pred & (y == 0)).sum())
    pr, rc, f1 = ek.prf(tp, fp, fn)
    out = {
        "windows": int(len(y)),
        "precision": pr,
        "recall": rc,
        "f1": f1,
        "fpr": fp / (fp + tn),
        "roc_auc": ek.auc(list(p), list(y == 1)),
        "by_fault_type": {},
    }
    if loaded.calibration:
        out["coverage"] = empirical_coverage(p, y, loaded.calibration)
    from app.ml.dataset import FAULT_KINDS  # noqa: PLC0415

    for k, name in enumerate(FAULT_KINDS):
        m = test.kind == k
        yk, pk = y[m], pred[m]
        tpk, fpk, fnk = (
            int((pk & (yk == 1)).sum()),
            int((pk & (yk == 0)).sum()),
            int((~pk & (yk == 1)).sum()),
        )
        a, b, c = ek.prf(tpk, fpk, fnk)
        out["by_fault_type"][name] = {"precision": a, "recall": b, "f1": c, "windows": int(m.sum())}
    return out


def per_fault_type(base, gru) -> dict:
    out = {}
    kinds = sorted({r.scenario.fault["fault_type"] for r in base if r.scenario.fault})
    for kind in kinds:
        sel = [
            i
            for i, r in enumerate(base)
            if r.scenario.fault and r.scenario.fault["fault_type"] == kind
        ]
        b = [base[i] for i in sel]
        g = [gru[i] for i in sel]
        out[kind] = {
            "threshold": summarise(b, "threshold_breach", lambda rec: float(rec.threshold_breach)),
            "heuristic": summarise(b, "alert_active", lambda rec: rec.max_score),
            "temporal_gru": summarise(g, "alert_active", lambda rec: rec.max_score),
            "scenarios": len(sel),
        }
    return out


def f(v) -> str:
    return "n/a" if v != v else f"{v:.3f}"


def markdown(res: dict) -> str:
    t, h, g = res["threshold"], res["heuristic"], res["temporal_gru"]
    lat = res["latency_ms"]
    cal = res["calibration"]
    best_f1 = max(t["f1"], h["f1"])
    gain = g["f1"] - best_f1
    verdict = f"GRU F1 minus the best baseline's F1: {gain:+.3f}, " + (
        "PASS (>= 0.03)."
        if gain >= 0.03
        else "FAIL (below the 0.03 the target requires). The heuristic is already near the ceiling on this easy set."
    )
    loc = res["localisation"]
    lines = [
        f"### Model evaluation (easy set), {datetime.now(UTC):%Y-%m-%d %H:%M} UTC (held-out test split, seeds {SPLIT_SEEDS['test'][0]}..{SPLIT_SEEDS['test'][-1]}, {res['scenarios']} scenarios, model `{res['model_id']}`)",
        "",
        "Tick-level detection through the real engine (hysteresis alerts). Simulator data only; not evidence for real networks.",
        "",
        "| Metric | Threshold baseline | Heuristic (`heuristic_fallback`) | GRU (`temporal_gru`) | Target |",
        "|---|---|---|---|---|",
        f"| F1 | {f(t['f1'])} | {f(h['f1'])} | {f(g['f1'])} | >= 0.85 |",
        f"| Precision / recall | {f(t['precision'])} / {f(t['recall'])} | {f(h['precision'])} / {f(h['recall'])} | {f(g['precision'])} / {f(g['recall'])} | |",
        f"| False-positive rate | {f(t['fpr'])} | {f(h['fpr'])} | {f(g['fpr'])} | <= 0.05 |",
        f"| ROC-AUC (max node score) | {f(t['roc_auc'])} (binary) | {f(h['roc_auc'])} | {f(g['roc_auc'])} | >= 0.95 |",
        f"| Fault-to-alert median / p95 (s, sim time) | {f(t['fault_to_alert_median_s'])} / {f(t['fault_to_alert_p95_s'])} | {f(h['fault_to_alert_median_s'])} / {f(h['fault_to_alert_p95_s'])} | {f(g['fault_to_alert_median_s'])} / {f(g['fault_to_alert_p95_s'])} | <= 5 |",
        f"| Scenarios missed | {t['scenarios_missed']} | {h['scenarios_missed']} | {g['scenarios_missed']} | |",
        f"| Inference latency per window, median / p95 (ms, CPU) | {lat['threshold']['median_ms']:.3f} / {lat['threshold']['p95_ms']:.3f} | {lat['heuristic']['median_ms']:.3f} / {lat['heuristic']['p95_ms']:.3f} | {lat['temporal_gru']['median_ms']:.3f} / {lat['temporal_gru']['p95_ms']:.3f} | reported |",
        "",
        verdict,
        "",
        "Per fault type (tick-level F1 / recall / FPR within that fault type's scenarios):",
        "",
        "| Fault type | Threshold | Heuristic | GRU |",
        "|---|---|---|---|",
    ]
    for kind, v in res["by_fault_type"].items():
        cells = [
            f"{f(v[m]['f1'])} / {f(v[m]['recall'])} / {f(v[m]['fpr'])}"
            for m in ("threshold", "heuristic", "temporal_gru")
        ]
        lines.append(f"| {kind} ({v['scenarios']} scenarios) | " + " | ".join(cells) + " |")
    w = res["window_level"]
    lines += [
        "",
        f"Window level (GRU, no hysteresis, {w['windows']} labelled test windows): precision {f(w['precision'])}, recall {f(w['recall'])}, F1 {f(w['f1'])}, FPR {f(w['fpr'])}, ROC-AUC {f(w['roc_auc'])}. "
        + "By fault type F1: "
        + ", ".join(f"{k} {f(v['f1'])}" for k, v in w["by_fault_type"].items())
        + ".",
        "",
        f"Localisation with the GRU scorer (top-1 / top-3 / highest-risk baseline top-1): {f(loc['gru']['method_top1'])} / {f(loc['gru']['method_top3'])} / {f(loc['gru']['highest_risk_top1'])}; with the heuristic: {f(loc['heuristic']['method_top1'])} / {f(loc['heuristic']['method_top3'])} / {f(loc['heuristic']['highest_risk_top1'])}. Targets: top-1 >= 0.80, top-3 >= 0.95, beat the baseline.",
        "",
        f"Conformal calibration: {cal['n']} calibration windows (target >= 1,000), 90% target, q = {cal['q']:.5f}, measured coverage on {cal['test_windows']} held-out test windows = {cal['measured_coverage']*100:.1f}% (target 87 to 93%: {'PASS' if 0.87 <= cal['measured_coverage'] <= 0.93 else 'FAIL'}); by class: "
        + ", ".join(f"{k} {v*100:.1f}%" for k, v in cal["coverage_by_class"].items())
        + f"; mean interval width {cal['mean_width']:.5f}. The interval covers the 0/1 window label.",
        "",
    ]
    return "\n".join(lines)


def run_all(scenarios, workers: int):
    with ProcessPoolExecutor(max_workers=workers, initializer=_init) as ex:
        runs = list(ex.map(_run, scenarios, chunksize=2))
    return [r[0] for r in runs], [r[1] for r in runs], [r[2] for r in runs]


def gru_summary(runs) -> dict:
    return summarise(runs, "alert_active", lambda rec: rec.max_score)


def hard_markdown(res: dict) -> str:
    hard, old = res["hard"], res["previous_model"]
    easy_loc, hard_loc = res["localisation"], hard["localisation"]

    def cells(block, loc):
        t, h, g = block["threshold"], block["heuristic"], block["temporal_gru"]
        return t, h, g, loc

    lines = [
        f"### Stage 8: easy and hard held-out sets, new `{res['model_id']}` against old "
        f"`{old['model_id']}`, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC",
        "",
        f"Easy: seeds 9001-9003, {res['scenarios']} scenarios. Hard: seeds 29001-29003, "
        f"{hard['scenarios']} scenarios (noise 2x/3x, missing bursts, drift, slow onsets, "
        "overlapping faults). Tick level through the real engine.",
        "",
        "| Metric | Easy: threshold | Easy: heuristic | Easy: old GRU | Easy: new GRU "
        "| Hard: threshold | Hard: heuristic | Hard: old GRU | Hard: new GRU |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, key in (
        ("F1", "f1"),
        ("Precision", "precision"),
        ("Recall", "recall"),
        ("False-positive rate", "fpr"),
        ("ROC-AUC", "roc_auc"),
        ("Fault-to-alert median (s)", "fault_to_alert_median_s"),
        ("Fault-to-alert p95 (s)", "fault_to_alert_p95_s"),
        ("Scenarios missed", "scenarios_missed"),
    ):
        row = []
        for block, prev in ((res, old["easy"]), (hard, old["hard"])):
            for v in (block["threshold"], block["heuristic"], prev, block["temporal_gru"]):
                row.append(str(v[key]) if key == "scenarios_missed" else f(v[key]))
        lines.append(f"| {label} | " + " | ".join(row) + " |")
    margins = {
        name: block["temporal_gru"]["f1"] - max(block["heuristic"]["f1"], block["threshold"]["f1"])
        for name, block in (("easy", res), ("hard", hard))
    }
    lines += [
        "",
        f"New GRU margin over the best baseline: easy {margins['easy']:+.3f}, hard "
        f"{margins['hard']:+.3f} (target >= +0.03). Old GRU: easy "
        f"{old['easy']['f1'] - max(res['heuristic']['f1'], res['threshold']['f1']):+.3f}, hard "
        f"{old['hard']['f1'] - max(hard['heuristic']['f1'], hard['threshold']['f1']):+.3f}.",
        "",
        "Localisation (top-1 / top-3 / highest-risk baseline top-1). Easy, new GRU engine: "
        + " / ".join(
            f(easy_loc["gru"][k]) for k in ("method_top1", "method_top3", "highest_risk_top1")
        )
        + "; heuristic engine: "
        + " / ".join(
            f(easy_loc["heuristic"][k]) for k in ("method_top1", "method_top3", "highest_risk_top1")
        )
        + f". Hard ({hard_loc['gru']['faults']} faults), new GRU engine: "
        + " / ".join(
            f(hard_loc["gru"][k]) for k in ("method_top1", "method_top3", "highest_risk_top1")
        )
        + "; heuristic engine: "
        + " / ".join(
            f(hard_loc["heuristic"][k]) for k in ("method_top1", "method_top3", "highest_risk_top1")
        )
        + "; old GRU engine: "
        + " / ".join(
            f(old["localisation_hard"][k])
            for k in ("method_top1", "method_top3", "highest_risk_top1")
        )
        + ".",
        "",
    ]
    for name, cov in (
        ("easy", res["window_level"]["coverage"]),
        ("hard", hard["window_level"]["coverage"]),
    ):
        lines.append(
            f"Conformal coverage, {name}: {cov['coverage'] * 100:.1f}% of {cov['windows']} windows "
            f"(fault {cov['by_class']['fault'] * 100:.1f}%, clean {cov['by_class']['clean'] * 100:.1f}%), "
            f"mean width {cov['mean_width']:.4f}. Target 87 to 93%: "
            f"{'PASS' if 0.87 <= cov['coverage'] <= 0.93 else 'FAIL'}."
        )
    lines += [
        f"Window F1 (no hysteresis): easy {f(res['window_level']['f1'])}, hard "
        f"{f(hard['window_level']['f1'])}.",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--no-log", action="store_true")
    args = ap.parse_args()
    _init()
    scenarios = ek.make_scenarios(SPLIT_SEEDS["test"], _CTX["topo"], healthy_per_seed=1)
    base, gru, old = run_all(scenarios, args.workers)
    hard_scenarios = ek.make_hard_scenarios(
        HARD_SPLIT_SEEDS["test"], _CTX["topo"], healthy_per_seed=1
    )
    hard_base, hard_gru, hard_old = run_all(hard_scenarios, args.workers)
    loaded = _CTX["status"].loaded
    cal = loaded.calibration.to_dict()
    faults_base = [r for r in base if r.ground_truth]
    faults_gru = [r for r in gru if r.ground_truth]
    res = {
        "model_id": loaded.model_id,
        "checkpoint_sha256": loaded.sha256,
        "seeds": SPLIT_SEEDS["test"],
        "scenarios": len(scenarios),
        "threshold": summarise(base, "threshold_breach", lambda rec: float(rec.threshold_breach)),
        "heuristic": summarise(base, "alert_active", lambda rec: rec.max_score),
        "temporal_gru": summarise(gru, "alert_active", lambda rec: rec.max_score),
        "by_fault_type": per_fault_type(base, gru),
        "window_level": window_level(loaded),
        "latency_ms": latency_microbench(
            _CTX["topo"], _CTX["cfg"], _CTX["sla"], _CTX["graph"], _CTX["gru"]
        ),
        "localisation": {"gru": localisation(faults_gru), "heuristic": localisation(faults_base)},
        "calibration": cal,
        "targets": {
            "f1": 0.85,
            "roc_auc": 0.95,
            "fpr": 0.05,
            "beat_best_baseline_f1": 0.03,
            "coverage": [0.87, 0.93],
            "calibration_windows": 1000,
        },
    }
    res["hard"] = {
        "seeds": HARD_SPLIT_SEEDS["test"],
        "scenarios": len(hard_scenarios),
        "threshold": summarise(
            hard_base, "threshold_breach", lambda rec: float(rec.threshold_breach)
        ),
        "heuristic": gru_summary(hard_base),
        "temporal_gru": gru_summary(hard_gru),
        "localisation": {
            "gru": localisation_per_fault(hard_gru),
            "heuristic": localisation_per_fault(hard_base),
        },
        "window_level": window_level(loaded, "hard_test"),
    }
    res["previous_model"] = {
        "model_id": _CTX["old_status"].loaded.model_id,
        "easy": gru_summary(old),
        "hard": gru_summary(hard_old),
        "localisation_easy": localisation([r for r in old if r.ground_truth]),
        "localisation_hard": localisation_per_fault(hard_old),
    }
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "model_eval.json").write_text(json.dumps(res, indent=2))
    text = markdown(res) + "\n" + hard_markdown(res)
    print(text)
    if not args.no_log:
        log = ROOT / "docs" / "EVALUATION_LOG.md"
        log.write_text(
            log.read_text(encoding="utf-8").rstrip() + "\n\n" + text + "\n", encoding="utf-8"
        )
        print(f"appended to {log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
