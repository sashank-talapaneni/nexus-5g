"""Held-out diagnosis benchmark of the reasoners (Stage 10, T88).

Cases: the 30 held-out simulated incidents of the diagnosis benchmark (seeds 9101+) and the faulted
real lab sessions of the test split. None of them is in the knowledge graph, and no prompt or
setting was developed on them.

Each case is detected once. The same diagnosis context then goes to every variant, so the variants
differ only in what they are given:
  offline      the deterministic rules
  llm_full     the local model with all evidence
  no_graphrag  the model without retrieved incidents
  no_topology  the model without topology neighbours or localisation lines
  no_causal    the model without the learned NOTEARS edges

Scoring is the existing rubric (T67): cause = injected node and fault type; evidence = the fault's
defining metric is cited as telemetry; action = approved for the injected fault and from a validated
answer. Results are appended as they arrive, so an interrupted run resumes.

Run:  cd backend; uv run python ../scripts/run_diag_benchmark.py --model qwen2.5:3b
Writes results/diagnosis_llm.json.
"""

import argparse
import copy
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.bench import diagnosis as bench  # noqa: E402
from app.causal.graph import cached_causal_graph  # noqa: E402
from app.config_loader import (  # noqa: E402
    load_effects,
    load_safety,
    load_scoring,
    load_topology,
)
from app.detect.engine import DetectionEngine  # noqa: E402
from app.diagnosis.actions import ActionCatalogue  # noqa: E402
from app.diagnosis.kb import KnowledgeBase  # noqa: E402
from app.diagnosis.llm import OllamaProvider, build_prompt  # noqa: E402
from app.diagnosis.orchestrator import IncidentOrchestrator  # noqa: E402
from app.diagnosis.providers import OfflineProvider, resolve_diagnosis  # noqa: E402
from app.diagnosis.safety import SafetyGate  # noqa: E402
from app.lab.dataset import INTERVAL_S as LAB_INTERVAL_S  # noqa: E402
from app.lab.dataset import load_split  # noqa: E402
from app.ml.scorer import build_scorer, load_model_status  # noqa: E402
from app.schemas.enums import ActionName, DataSource, DiagnosisProvider  # noqa: E402
from app.settings import Settings  # noqa: E402
from app.sim import Simulator  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

RESULTS = ROOT / "results"
OUT = RESULTS / "diagnosis_llm.json"
ROWS = RESULTS / "diagnosis_llm_rows.jsonl"
VARIANTS = ("offline", "llm_full", "no_graphrag", "no_topology", "no_causal")
LABELS = {
    "offline": "Offline rules",
    "llm_full": "LLM, full evidence",
    "no_graphrag": "LLM without GraphRAG",
    "no_topology": "LLM without topology",
    "no_causal": "LLM without causal edges",
}


class Setup:
    def __init__(self) -> None:
        self.topology = load_topology()
        self.scoring = load_scoring()
        self.graph = DependencyGraph(self.topology)
        self.catalogue = ActionCatalogue(load_effects(), self.graph)
        self.offline = OfflineProvider(self.catalogue)
        self.gate = SafetyGate(load_safety(), self.catalogue)
        self.kb = KnowledgeBase()

    def orchestrator(self, engine, data_set: str) -> IncidentOrchestrator:
        return IncidentOrchestrator(
            engine=engine,
            kb=self.kb,
            provider=self.offline,
            offline=self.offline,
            catalogue=self.catalogue,
            gate=self.gate,
            diagnose_after_s=15.0,
            causal=cached_causal_graph(data_set),
        )


def simulated_cases(s: Setup):
    """(id, set, true fault, true node, prepared context or None)."""
    for case in bench.make_cases([n.id for n in s.topology.nodes]):
        sim = Simulator(s.topology, seed=case.seed, interval_s=bench.INTERVAL_S)
        engine = DetectionEngine(s.graph, s.scoring, interval_s=bench.INTERVAL_S)
        orch = s.orchestrator(engine, "simulation")
        for _ in range(bench.WARM_TICKS):
            engine.process_tick(sim.step())
        sim.inject(
            case.fault,
            case.node,
            case.severity,
            300.0,
            downstream_gain=case.gain,
            scenario_id=f"SCN-diagbench-{case.seed}",
        )
        prepared = None
        for _ in range(60):
            engine.process_tick(sim.step())
            now = sim.clock.now()
            due = [i for i in engine.incidents.live() if orch.due(i, now)]
            if due:
                prepared = orch.prepare(due[0])
                break
        yield case.id, "simulated", case.fault, case.node, prepared


def lab_model_id() -> str | None:
    loaded = load_model_status(Settings(_env_file=None).lab_model_dir).loaded
    return loaded.metadata["model_id"] if loaded else None


def lab_cases(s: Setup):
    settings = Settings(_env_file=None)
    status = load_model_status(settings.lab_model_dir)
    for session in load_split(ROOT / "data" / "lab", "test", s.topology):
        if session.truth is None:
            continue
        engine = DetectionEngine(
            s.graph,
            s.scoring,
            interval_s=LAB_INTERVAL_S,
            source=DataSource.OPEN5GS_RECORDED,
            scorer=build_scorer(status, s.scoring),
        )
        orch = s.orchestrator(engine, "lab")
        prepared = None
        for t, frames in enumerate(session.frames):
            engine.process_tick(frames)
            if t < session.start:
                continue
            due = [i for i in engine.incidents.live() if orch.due(i, frames[0].timestamp)]
            if due:
                prepared = orch.prepare(due[0])
                break
        yield session.id, "lab", session.truth.fault_type, session.truth.node_id, prepared


def strip(ctx, variant: str):
    ctx = copy.deepcopy(ctx)
    if variant == "no_graphrag":
        ctx.rag = None
    elif variant == "no_topology":
        ctx.graph.neighbours = []
        ctx.localisation_evidence = []
    elif variant == "no_causal":
        ctx.graph.metric_relationships = []
    return ctx


def score(s: Setup, ctx, diagnosis, prepared, fault, node) -> dict:
    d = diagnosis
    label = bench.METRIC_LABEL[bench.DEFINING_METRIC[fault]]
    safety = s.gate.evaluate(
        d, node_id=d.affected_node, interval_width=prepared.interval_widths.get(d.affected_node)
    )
    return {
        "diagnosed": True,
        "diagnosed_fault": d.fault_type.value if d.fault_type else None,
        "diagnosed_node": d.affected_node,
        "action_taken": d.recommended_action.value,
        "cause": d.fault_type == fault and d.affected_node == node,
        "fault_type_correct": d.fault_type == fault,
        "evidence": any(
            e.startswith(f"{label} ") and e.endswith("|Telemetry") for e in d.supporting_evidence
        ),
        "catalogue_action": d.recommended_action in set(ActionName),
        "action": s.catalogue.valid_for(d.recommended_action, fault) and d.validation_passed,
        "validation_passed": d.validation_passed,
        "schema_valid": d.schema_valid,
        "fallback": d.provider != DiagnosisProvider.LLM,
        "fallback_reason": d.fallback_reason,
        "latency_s": d.latency_s,
        "decision": safety.decision.value,
        "wrong_and_permitted": safety.decision.value == "permitted"
        and not (d.fault_type == fault and d.affected_node == node),
        "reasoning": d.reasoning,
    }


def summarise(rows: list[dict], llm: bool) -> dict:
    n = len(rows)
    done = [r for r in rows if r["diagnosed"]]
    lat = sorted(r["latency_s"] for r in done if r.get("latency_s") is not None)
    replies = [r for r in done if r.get("schema_valid") is not None]

    def count(key: str) -> int:
        return sum(bool(r.get(key)) for r in rows)

    return {
        "n": n,
        "diagnosed": len(done),
        "cause_correct": count("cause"),
        "fault_type_correct": count("fault_type_correct"),
        "evidence_relevant": count("evidence"),
        "action_correct": count("action"),
        "catalogue_valid_actions": count("catalogue_action"),
        "schema_valid": sum(bool(r["schema_valid"]) for r in replies) if llm else None,
        "model_replies": len(replies) if llm else None,
        "fallbacks": sum(bool(r["fallback"]) for r in done) if llm else None,
        "permitted": sum(r["decision"] == "permitted" for r in done),
        "wrong_and_permitted": count("wrong_and_permitted"),
        "latency_median_s": lat[len(lat) // 2] if lat else None,
        "latency_p95_s": lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=Settings(_env_file=None).ollama_model)
    ap.add_argument("--url", default="http://127.0.0.1:11434")
    ap.add_argument("--budget", type=float, default=Settings(_env_file=None).llm_budget_s)
    ap.add_argument("--fresh", action="store_true", help="discard rows of an earlier run")
    args = ap.parse_args()

    RESULTS.mkdir(exist_ok=True)
    if args.fresh:
        ROWS.unlink(missing_ok=True)
    s = Setup()
    provider = OllamaProvider(args.url, args.model, budget_s=args.budget)
    done: dict[tuple, dict] = {}
    if ROWS.is_file():
        for line in ROWS.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["model"] == args.model:
                done[(row["case"], row["variant"])] = row

    cases = [*simulated_cases(s), *lab_cases(s)]
    provider.warm_up()
    for case_id, case_set, fault, node, prepared in cases:
        for variant in VARIANTS:
            if (case_id, variant) in done:
                continue
            base = {
                "case": case_id,
                "set": case_set,
                "variant": variant,
                "model": args.model,
                "fault": fault.value,
                "node": node,
            }
            if prepared is None:  # no incident was raised: a miss for every reasoner
                row = {**base, "diagnosed": False, "decision": "none"}
            else:
                ctx = strip(prepared.ctx, variant)
                who = s.offline if variant == "offline" else provider
                d = resolve_diagnosis(ctx, who, s.offline)
                row = {**base, **score(s, ctx, d, prepared, fault, node)}
                if variant == "llm_full":
                    row["prompt_chars"] = sum(len(p) for p in build_prompt(ctx))
            done[(case_id, variant)] = row
            with ROWS.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
            print(
                f"{case_id[:16]:16} {variant:12} cause={row.get('cause')!s:5} "
                f"fallback={row.get('fallback')!s:5} {row.get('latency_s') or 0:5.1f}s",
                flush=True,
            )

    rows = [done[(c[0], v)] for c in cases for v in VARIANTS]
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "model": f"ollama/{args.model}",
        "budget_s": args.budget,
        "machine": f"{platform.system()} {platform.release()}, {platform.processor()}, CPU only",
        "rubric": "T67 rubric, identical for every reasoner",
        "lab_model_id": lab_model_id(),
        "variants": [
            {
                "id": v,
                "label": LABELS[v],
                **{
                    name: summarise(
                        [r for r in rows if r["variant"] == v and name in ("all", r["set"])],
                        v != "offline",
                    )
                    for name in ("all", "simulated", "lab")
                },
            }
            for v in VARIANTS
        ],
        "cases": rows,
    }
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    for v in out["variants"]:
        a = v["all"]
        print(
            f"{v['label']:26} cause {a['cause_correct']}/{a['n']}, evidence "
            f"{a['evidence_relevant']}/{a['n']}, action {a['action_correct']}/{a['n']}, "
            f"fallbacks {a['fallbacks']}, median {a['latency_median_s']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
