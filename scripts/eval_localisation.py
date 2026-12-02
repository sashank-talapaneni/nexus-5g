"""Localisation evaluation: ranked-source method versus the highest-risk-node baseline (T42, T43).

Run:   cd backend; uv run python ../scripts/eval_localisation.py
Default seeds are the HELD-OUT seeds. `--dev` uses development seeds 1-8 (tuning only).
The ranking is read 4 ticks after the incident opens. A scenario with no incident counts as a miss.
"""

import argparse
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_sla, load_topology  # noqa: E402
from app.detect import evalkit as ek  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

_CTX: dict = {}


def _init() -> None:
    topo = load_topology()
    _CTX.update(topo=topo, cfg=load_scoring(), sla=load_sla(), graph=DependencyGraph(topo))


def _run(sc: ek.EvalScenario) -> ek.RunResult:
    if not _CTX:
        _init()
    return ek.run_scenario(
        sc, _CTX["topo"], _CTX["cfg"], _CTX["sla"], _CTX["graph"], with_threshold=False
    )


def topk(ranked: list[str] | None, truth: str, k: int) -> bool:
    return bool(ranked) and truth in ranked[:k]


def summarise(rows: list[ek.RunResult]) -> dict:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    out = {"n": n}
    for label, attr in (("method", "ranked"), ("baseline", "baseline_ranked")):
        out[f"{label}_top1"] = (
            sum(topk(getattr(r, attr), r.ground_truth.node_id, 1) for r in rows) / n
        )
        out[f"{label}_top3"] = (
            sum(topk(getattr(r, attr), r.ground_truth.node_id, 3) for r in rows) / n
        )
    out["no_incident"] = sum(1 for r in rows if r.ranked is None)
    return out


def report(results: list[ek.RunResult], seeds: list[int], dev: bool) -> tuple[str, dict]:
    faults = [r for r in results if r.ground_truth is not None]
    all_ = summarise(faults)
    masked = summarise([r for r in faults if r.scenario.fault["downstream_gain"] >= 1.5])
    plain = summarise([r for r in faults if r.scenario.fault["downstream_gain"] < 1.5])

    def row(label: str, s: dict) -> str:
        if not s["n"]:
            return f"| {label} | 0 | | | | |"
        return (
            f"| {label} | {s['n']} | {s['method_top1']:.3f} | {s['method_top3']:.3f} | "
            f"{s['baseline_top1']:.3f} | {s['baseline_top3']:.3f} |"
        )

    lines = [
        f"### Localisation, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC ({'DEV seeds, not held-out' if dev else 'held-out seeds'} {seeds[0]}..{seeds[-1]}, {len(faults)} fault scenarios)",
        "",
        "| Subset | Scenarios | Method top-1 | Method top-3 | Highest-risk top-1 | Highest-risk top-3 |",
        "|---|---|---|---|---|---|",
        row("All (includes masked downstream)", all_),
        row("Downstream looks worse (gain >= 1.5)", masked),
        row("No masking (gain 1.0)", plain),
    ]
    by_type: dict[str, list] = {}
    by_kind: dict[str, list] = {}
    for r in faults:
        by_type.setdefault(r.ground_truth.node_id.split("_")[0], []).append(r)
        by_kind.setdefault(r.ground_truth.fault_type.value, []).append(r)
    lines += [
        "",
        "Top-1 by source node type (method / baseline): "
        + ", ".join(
            f"{k} {summarise(v)['method_top1']:.2f}/{summarise(v)['baseline_top1']:.2f} (n={len(v)})"
            for k, v in sorted(by_type.items())
        ),
    ]
    lines += [
        "",
        "Top-1 by fault type (method / baseline): "
        + ", ".join(
            f"{k} {summarise(v)['method_top1']:.2f}/{summarise(v)['baseline_top1']:.2f}"
            for k, v in sorted(by_kind.items())
        ),
    ]
    lines += [
        "",
        f"Scenarios with no incident opened: {all_['no_incident']}. "
        "Targets (DECISIONS.md Part 4): top-1 >= 0.80, top-3 >= 0.95, must beat the highest-risk baseline.",
        f"Result: top-1 {'PASS' if all_['method_top1'] >= 0.80 else 'FAIL'}, "
        f"top-3 {'PASS' if all_['method_top3'] >= 0.95 else 'FAIL'}, "
        f"beats baseline {'PASS' if all_['method_top1'] > all_['baseline_top1'] else 'FAIL'}.",
        "",
    ]
    return "\n".join(lines), all_


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", action="store_true")
    ap.add_argument("--seeds", type=int, nargs="*")
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--misses", action="store_true", help="list scenarios the method got wrong")
    args = ap.parse_args()
    seeds = args.seeds or (ek.DEV_SEEDS if args.dev else ek.HELD_OUT_SEEDS)
    _init()
    scenarios = [s for s in ek.make_scenarios(seeds, _CTX["topo"], healthy_per_seed=0)]
    with ProcessPoolExecutor(max_workers=args.workers, initializer=_init) as ex:
        results = list(ex.map(_run, scenarios, chunksize=4))
    text, _ = report(results, seeds, dev=args.dev or bool(args.seeds))
    print(text)
    if args.misses:
        for r in results:
            if not topk(r.ranked, r.ground_truth.node_id, 1):
                f = r.scenario.fault
                print(
                    f"MISS {r.scenario.name} sev={f['severity']} gain={f['downstream_gain']} "
                    f"truth={r.ground_truth.node_id} ranked={(r.ranked or [])[:3]} "
                    f"scores={ {k: round(v, 2) for k, v in list((r.ranked_scores or {}).items())[:3]} }"
                )
    if args.log or not (args.dev or args.seeds):
        log = ROOT / "docs" / "EVALUATION_LOG.md"
        header = "# Evaluation log\n\nNumbers come from `scripts/eval_*.py`. Held-out seeds only (T43).\n\n"
        prev = log.read_text(encoding="utf-8") if log.exists() else header
        log.write_text(prev.rstrip() + "\n\n" + text + "\n", encoding="utf-8")
        print(f"appended to {log}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
