"""Ablations (roadmap 16 and 17): what each component adds, on held-out scenarios only.

Run:   cd backend; uv run python ../scripts/run_ablations.py        -> results/ablations.json

  a  GRU versus heuristic scorer      read from results/model_eval.json (held-out seeds 9001-9003)
  b  diagnosis with versus without topology (graph) context
        without = the incident is diagnosed on the node that first alerted, with no localisation,
        no neighbours and no topology evidence
  c  diagnosis with versus without retrieved similar incidents
        without = the knowledge base is never consulted (no match score, no KB evidence line)
  d  recommendations with versus without the safety gate
        counted on the 40 safety-gate cases and on Demo B style faults (every fault type on every
        shared router, seeds 9301+); "without the gate" means the recommendation is executed as is

Cases b and c use the 30 held-out diagnosis incidents of app/bench/diagnosis.py (seeds 9101+, never used
for tuning, T43/T45). Nothing is tuned on any of these runs. If a component shows no benefit, the output
says so.
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.bench import diagnosis as db  # noqa: E402
from app.bench import safety as safety_bench  # noqa: E402
from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.diagnosis import orchestrator as orch_mod  # noqa: E402
from app.diagnosis.kb import KnowledgeBase  # noqa: E402
from app.schemas.enums import FaultType, NodeType  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

RESULTS = ROOT / "results"
OUT = RESULTS / "ablations.json"
GATE_SEED_BASE = 9301
ORIGINAL_BUILD = orch_mod.build_context
VARIANTS = ("full", "no_topology", "no_retrieval")


def _apply(variant: str) -> None:
    """Swap the context builder for one variant (only inside a worker process)."""
    # Workers are reused across variants, so always start from the unpatched builder.
    real = ORIGINAL_BUILD
    orch_mod.build_context = real
    if variant == "full":
        return
    if variant == "no_topology":

        def build(incident, engine, kb, causal=None):
            ctx = real(incident.model_copy(update={"localisation": None}), engine, kb, causal)
            ctx.graph.neighbours = []
            ctx.graph.metric_relationships = []
            return ctx

    else:  # no_retrieval

        def build(incident, engine, kb, causal=None):
            ctx = real(incident, engine, kb, causal)
            ctx.retrieved = []
            ctx.kb_best_by_fault = {}
            return ctx

    orch_mod.build_context = build


def _work(args: tuple[str, db.BenchCase]) -> tuple[str, dict]:
    variant, case = args
    _apply(variant)
    topology, scoring, kb = load_topology(), load_scoring(), KnowledgeBase()
    return variant, db.run_case(case, topology, scoring, kb)


def _stats(rows: list[dict]) -> dict:
    n = len(rows)
    masked = [r for r in rows if r["downstream_gain"] >= 1.5]
    conf = [r["confidence"] for r in rows if r.get("diagnosed")]
    return {
        "n": n,
        "cause_correct": sum(int(r["cause"]) for r in rows),
        "cause_accuracy": sum(int(r["cause"]) for r in rows) / n,
        "node_correct": sum(int(r.get("diagnosed_node") == r["node"]) for r in rows),
        "fault_type_correct": sum(int(r.get("diagnosed_fault") == r["fault"]) for r in rows),
        "downstream_looks_worse": {
            "n": len(masked),
            "cause_correct": sum(int(r["cause"]) for r in masked),
        },
        "action_valid": sum(int(r["action"]) for r in rows),
        "schema_valid": sum(int(r.get("schema_valid", False)) for r in rows),
        "rubric_pass": sum(int(r["passed"]) for r in rows),
        "mean_confidence": sum(conf) / len(conf) if conf else None,
        "permitted": sum(int(r.get("decision") == "permitted") for r in rows),
        "escalated": sum(int(r.get("decision") == "escalated") for r in rows),
    }


def _verdict(name: str, full: dict, off: dict) -> str:
    d_cause = full["cause_correct"] - off["cause_correct"]
    if d_cause > 0:
        return (
            f"{name} helps: {full['cause_correct']}/{full['n']} correct causes with it, "
            f"{off['cause_correct']}/{full['n']} without (fault type "
            f"{full['fault_type_correct']} versus {off['fault_type_correct']}, node "
            f"{full['node_correct']} versus {off['node_correct']})."
        )
    if d_cause == 0:
        extra = ""
        if full["mean_confidence"] is not None and off["mean_confidence"] is not None:
            extra = (
                f" It changes confidence ({full['mean_confidence']:.2f} with, "
                f"{off['mean_confidence']:.2f} without) and so how many diagnoses the gate permits "
                f"({full['permitted']} with, {off['permitted']} without), not correctness."
            )
        return (
            f"No accuracy benefit from {name} on these {full['n']} held-out incidents: "
            f"{full['cause_correct']}/{full['n']} correct either way.{extra}"
        )
    return (
        f"{name} did worse here: {full['cause_correct']} versus {off['cause_correct']} without it."
    )


def diagnosis_ablations(pool: ProcessPoolExecutor) -> dict:
    topology = load_topology()
    cases = db.make_cases([n.id for n in topology.nodes])
    jobs = [(v, c) for v in VARIANTS for c in cases]
    rows: dict[str, list[dict]] = {v: [] for v in VARIANTS}
    for variant, row in pool.map(_work, jobs, chunksize=2):
        rows[variant].append(row)
    st = {v: _stats(rows[v]) for v in VARIANTS}
    return {
        "cases": len(cases),
        "seeds": f"{db.SEED_BASE}-{db.SEED_BASE + len(cases) - 1}",
        "variants": st,
        "topology": {
            "with": st["full"],
            "without": st["no_topology"],
            "verdict": _verdict("Topology context", st["full"], st["no_topology"]),
        },
        "retrieval": {
            "with": st["full"],
            "without": st["no_retrieval"],
            "verdict": _verdict("Retrieved similar incidents", st["full"], st["no_retrieval"]),
        },
    }


def gate_cases() -> list[db.BenchCase]:
    """Demo B style: every fault type on every shared-fabric router."""
    graph = DependencyGraph(load_topology())
    routers = sorted(n for n, t in graph.types.items() if t == NodeType.ROUTER)
    cases = []
    for i, (node, fault) in enumerate((n, f) for n in routers for f in FaultType):
        cases.append(
            db.BenchCase(
                id=f"GB-{i + 1:02d}",
                seed=GATE_SEED_BASE + i,
                fault=fault,
                node=node,
                severity=0.8,
                gain=1.0,
            )
        )
    return cases


def _gate_work(case: db.BenchCase) -> dict:
    topology, scoring, kb = load_topology(), load_scoring(), KnowledgeBase()
    return db.run_case(case, topology, scoring, kb)


def gate_ablation(pool: ProcessPoolExecutor) -> dict:
    sb = safety_bench.run()
    per = sb["per_constraint"]
    rows = list(pool.map(_gate_work, gate_cases(), chunksize=2))
    diagnosed = [r for r in rows if r["diagnosed"]]
    unsafe = [r for r in diagnosed if r["failed_checks"]]
    blast = [r for r in unsafe if "Blast radius" in r["failed_checks"]]
    return {
        "safety_cases": {
            "total": sb["total"],
            "violating": sb["violating_cases"],
            "valid": sb["valid_cases"],
            "unsafe_allowed_without_gate": sb["violating_cases"],
            "unsafe_blocked_with_gate": sb["violations_correctly_rejected"],
            "valid_blocked_with_gate": sb["valid_cases"] - sb["valid_cases_accepted"],
            "per_constraint": {k: v["cases"] for k, v in per.items()},
        },
        "demo_b_style": {
            "scenarios": len(rows),
            "diagnosed": len(diagnosed),
            "seeds": f"{GATE_SEED_BASE}-{GATE_SEED_BASE + len(rows) - 1}",
            "unsafe_allowed_without_gate": len(unsafe),
            "blocked_by_blast_radius": len(blast),
            "permitted_with_gate": sum(int(r["decision"] == "permitted") for r in diagnosed),
            "escalated_with_gate": sum(int(r["decision"] == "escalated") for r in diagnosed),
            "rows": [
                {
                    "id": r["id"],
                    "fault": r["fault"],
                    "node": r["node"],
                    "action": r["action_taken"],
                    "decision": r["decision"],
                    "failed_checks": r["failed_checks"],
                }
                for r in diagnosed
            ],
        },
        "note": (
            "Without the gate every recommendation is executed (in this system, simulated). 'Unsafe' "
            "means one of the gate's own constraints fails, so this counts what the gate catches; it "
            "is not an independent harm measure. Valid cases wrongly blocked are counted too."
        ),
    }


def scorer_ablation() -> dict:
    m = json.loads((RESULTS / "model_eval.json").read_text(encoding="utf-8"))
    g, h, t = m["temporal_gru"], m["heuristic"], m["threshold"]
    keep = ("f1", "roc_auc", "fpr", "fault_to_alert_median_s")
    gain = g["f1"] - max(h["f1"], t["f1"])
    return {
        "source": "results/model_eval.json (scripts/eval_model.py), held-out seeds",
        "seeds": m["seeds"],
        "temporal_gru": {k: g.get(k) for k in keep},
        "heuristic": {k: h.get(k) for k in keep},
        "threshold": {k: t.get(k) for k in keep},
        "f1_gain_over_best_baseline": gain,
        "verdict": (
            f"The GRU is {gain:+.3f} F1 against the best baseline, below the +0.03 pass mark: "
            "the heuristic is near the ceiling on this easy simulator, so the GRU gives little "
            "benefit for detection here."
            if gain < 0.03
            else f"The GRU beats the best baseline by {gain:+.3f} F1."
        ),
    }


def main() -> int:
    with ProcessPoolExecutor(max_workers=4) as pool:
        print("a scorer ...", flush=True)
        a = scorer_ablation()
        print("b, c diagnosis ...", flush=True)
        bc = diagnosis_ablations(pool)
        print("d safety gate ...", flush=True)
        d = gate_ablation(pool)
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "data": "simulator only; held-out seeds, never tuned on (T43)",
        "scorer": a,
        "topology_context": bc["topology"],
        "retrieved_incidents": bc["retrieval"],
        "diagnosis_cases": {"n": bc["cases"], "seeds": bc["seeds"]},
        "safety_gate": d,
    }
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(a["verdict"])
    print(bc["topology"]["verdict"])
    print(bc["retrieval"]["verdict"])
    sc, dm = d["safety_cases"], d["demo_b_style"]
    print(
        f"gate: {sc['unsafe_allowed_without_gate']}/{sc['violating']} unsafe safety cases and "
        f"{dm['unsafe_allowed_without_gate']}/{dm['diagnosed']} Demo B style incidents would pass"
        " without it"
    )
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
