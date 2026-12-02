"""Detection evaluation: threshold baseline versus the heuristic scorer (Stage 2, T43).

Run from the repo root:   cd backend; uv run python ../scripts/eval_detection.py
Default seeds are the HELD-OUT seeds. `--dev` uses development seeds 1-8 (for tuning only and
never written to the log unless `--log` is given).
"""

import argparse
import statistics
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_sla, load_topology  # noqa: E402
from app.detect import evalkit as ek  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

WARM_TICKS = 30
_CTX: dict = {}


def _init() -> None:
    topo = load_topology()
    _CTX.update(topo=topo, cfg=load_scoring(), sla=load_sla(), graph=DependencyGraph(topo))


def _run(sc: ek.EvalScenario) -> ek.RunResult:
    if not _CTX:
        _init()
    return ek.run_scenario(sc, _CTX["topo"], _CTX["cfg"], _CTX["sla"], _CTX["graph"])


def evaluate(results: list[ek.RunResult]) -> dict:
    out: dict = {}
    for name, key in (("heuristic", "alert_active"), ("threshold", "threshold_breach")):
        tp = fp = fn = tn = 0
        ntp = nfp = nfn = 0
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
                # strict per-node scoring (T37): only the initiating node is positive
                gt_node = r.ground_truth.node_id if r.ground_truth else None
                flags = rec.node_alert if name == "heuristic" else rec.node_breach
                for n, flagged in flags.items():
                    truth = rec.positive and n == gt_node
                    if truth and flagged:
                        ntp += 1
                    elif truth:
                        ntp_miss = 1
                        nfn += ntp_miss
                    elif flagged:
                        nfp += 1
        p, rc, f1 = ek.prf(tp, fp, fn)
        npr, nrc, nf1 = ek.prf(ntp, nfp, nfn)
        out[name] = {
            "tick_precision": p,
            "tick_recall": rc,
            "tick_f1": f1,
            "fpr": fp / (fp + tn) if fp + tn else float("nan"),
            "node_precision": npr,
            "node_recall": nrc,
            "node_f1": nf1,
            "ticks_scored": tp + fp + fn + tn,
        }
        lat = []
        missed = 0
        for r in results:
            if not r.scenario.fault:
                continue
            start = r.scenario.fault["start_tick"]
            first = next(
                (rec.tick for rec in r.records if rec.tick >= start and getattr(rec, key)), None
            )
            if first is None:
                missed += 1
            else:
                lat.append((first - start) * ek.INTERVAL_S)
        out[name]["scenarios_detected"] = len(lat)
        out[name]["scenarios_missed"] = missed
        out[name]["latency_median_s"] = statistics.median(lat) if lat else float("nan")
        out[name]["latency_p95_s"] = (
            sorted(lat)[int(0.95 * (len(lat) - 1))] if lat else float("nan")
        )
        out[name]["latency_le_5s"] = sum(1 for x in lat if x <= 5.0) / max(len(lat) + missed, 1)
    scores, labels = [], []
    for r in results:
        for rec in r.records:
            if rec.tick >= WARM_TICKS and not rec.ignore:
                scores.append(rec.max_score)
                labels.append(rec.positive)
    out["heuristic"]["roc_auc"] = ek.auc(scores, labels)
    by_kind: dict[str, list[bool]] = {}
    for r in results:
        if r.scenario.fault:
            by_kind.setdefault(r.scenario.fault["fault_type"], []).append(
                r.first_alert_tick is not None
            )
    out["recall_by_fault_type"] = {k: sum(v) / len(v) for k, v in sorted(by_kind.items())}
    return out


def fmt(v: float) -> str:
    return "n/a" if v != v else f"{v:.3f}"


def report(res: dict, seeds: list[int], n_scn: int, dev: bool) -> str:
    h, t = res["heuristic"], res["threshold"]
    lines = [
        f"### Detection, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC ({'DEV seeds, not held-out' if dev else 'held-out seeds'} {seeds[0]}..{seeds[-1]}, {n_scn} scenarios)",
        "",
        "| Metric (tick level unless noted) | Threshold baseline | Heuristic (`heuristic_fallback`) | Target |",
        "|---|---|---|---|",
        f"| F1 | {fmt(t['tick_f1'])} | {fmt(h['tick_f1'])} | >= 0.85 |",
        f"| Precision / recall | {fmt(t['tick_precision'])} / {fmt(t['tick_recall'])} | {fmt(h['tick_precision'])} / {fmt(h['tick_recall'])} | |",
        f"| False-positive rate | {fmt(t['fpr'])} | {fmt(h['fpr'])} | <= 0.05 |",
        f"| ROC-AUC (max node score) | n/a (binary) | {fmt(h['roc_auc'])} | >= 0.95 |",
        f"| Scenarios detected / missed | {t['scenarios_detected']} / {t['scenarios_missed']} | {h['scenarios_detected']} / {h['scenarios_missed']} | |",
        f"| Fault-to-alert median / p95 (s, sim time) | {fmt(t['latency_median_s'])} / {fmt(t['latency_p95_s'])} | {fmt(h['latency_median_s'])} / {fmt(h['latency_p95_s'])} | <= 5 |",
        f"| Share of faults alerted within 5 s | {fmt(t['latency_le_5s'])} | {fmt(h['latency_le_5s'])} | |",
        f"| Strict per-node F1 (T37, neighbours count as false) | {fmt(t['node_f1'])} | {fmt(h['node_f1'])} | reported only |",
        "",
        "Recall by fault type (heuristic, scenario level): "
        + ", ".join(f"{k} {v:.2f}" for k, v in res["recall_by_fault_type"].items()),
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true", help="use development seeds 1-8 (tuning)")
    ap.add_argument("--seeds", type=int, nargs="*")
    ap.add_argument("--log", action="store_true", help="append to docs/EVALUATION_LOG.md")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    seeds = args.seeds or (ek.DEV_SEEDS if args.dev else ek.HELD_OUT_SEEDS)
    _init()
    scenarios = ek.make_scenarios(seeds, _CTX["topo"])
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init) as ex:
        results = list(ex.map(_run, scenarios, chunksize=4))
    res = evaluate(results)
    text = report(res, seeds, len(scenarios), dev=args.dev or bool(args.seeds))
    print(text)
    if args.log or not (args.dev or args.seeds):
        log = ROOT / "docs" / "EVALUATION_LOG.md"
        header = "# Evaluation log\n\nNumbers come from `scripts/eval_*.py`. Held-out seeds only (T43).\n\n"
        prev = log.read_text(encoding="utf-8") if log.exists() else header
        log.write_text(prev.rstrip() + "\n\n" + text + "\n", encoding="utf-8")
        print(f"appended to {log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
