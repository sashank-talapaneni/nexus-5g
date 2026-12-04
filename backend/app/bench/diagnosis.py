"""Diagnosis benchmark (roadmap 16.5): 30 held-out incidents scored with a written rubric.

Held out means: the cases come from seeded simulator runs (seeds 9101+, never used for tuning, T43/T45)
and the knowledge base is authored text that contains none of these runs. The offline provider is
benchmarked here; a hosted LLM is benchmarked separately only when a key exists (T19).

Rubric, scored per incident (each point is yes or no):
  1. cause    diagnosed fault type equals the injected fault AND the diagnosed node equals the injected node
  2. evidence supporting evidence cites a measurement of the metric that defines the injected fault
              (congestion: PRB utilization, CPU overload: CPU, VNF degradation: Memory,
              packet loss: Packet loss, latency spike: Latency) with a Telemetry source tag
  3. action   the action is in the approved catalogue, is valid for the injected fault, and the
              provider output passed schema validation
An incident passes the rubric only with all three points. Confidence is never part of the score.
"""

import random
from dataclasses import dataclass

from ..config_loader import (
    load_effects,
    load_safety,
    load_scoring,
    load_topology,
)
from ..detect.engine import DetectionEngine
from ..diagnosis.actions import ActionCatalogue
from ..diagnosis.kb import KnowledgeBase
from ..diagnosis.orchestrator import IncidentOrchestrator
from ..diagnosis.providers import METRIC_LABEL, OfflineProvider
from ..diagnosis.safety import SafetyGate
from ..schemas.enums import ActionName, FaultType
from ..sim.engine import Simulator
from ..sim.hard import HardProfile, HardSimulator
from ..topology.graph import DependencyGraph

INTERVAL_S = 5.0
WARM_TICKS = 40
SEED_BASE = 9101
PER_FAULT = 6
GAINS = (1.0, 1.0, 1.0, 1.5, 2.0, 2.6)
DEFINING_METRIC = {
    FaultType.CONGESTION: "prb_utilization",
    FaultType.CPU_OVERLOAD: "cpu",
    FaultType.VNF_DEGRADATION: "memory",
    FaultType.PACKET_LOSS: "packet_loss",
    FaultType.LATENCY_SPIKE: "latency_ms",
}


@dataclass
class BenchCase:
    id: str
    seed: int
    fault: FaultType
    node: str
    severity: float
    gain: float


def make_cases(node_ids: list[str]) -> list[BenchCase]:
    """6 incidents per fault type on distinct nodes; severity and gain come from a seeded RNG."""
    cases: list[BenchCase] = []
    n = 0
    for kind in FaultType:
        rng = random.Random(f"diag-bench|{kind.value}")
        for node in rng.sample(node_ids, PER_FAULT):
            cases.append(
                BenchCase(
                    id=f"DB-{n + 1:02d}",
                    seed=SEED_BASE + n,
                    fault=kind,
                    node=node,
                    severity=round(rng.uniform(0.45, 1.0), 3),
                    gain=rng.choice(GAINS),
                )
            )
            n += 1
    return cases


def hard_profile(seed: int) -> HardProfile:
    """The measurement degradation of the hard variant of an incident (Stage 8), from its seed."""
    rng = random.Random(f"hard-diag|{seed}")
    return HardProfile(
        noise=rng.choice((2.0, 3.0)),
        drift=round(rng.uniform(0.05, 0.20), 3),
        burst_rate=round(rng.uniform(0.01, 0.04), 3),
    )


def _build(topology, scoring):
    graph = DependencyGraph(topology)
    catalogue = ActionCatalogue(load_effects(), graph)
    offline = OfflineProvider(catalogue)
    return graph, catalogue, offline


def run_case(
    case: BenchCase,
    topology,
    scoring,
    kb: KnowledgeBase,
    *,
    provider=None,
    diagnose_after_s: float = 15.0,
    provisional_after_s: float | None = 0.0,
    hard: HardProfile | None = None,
) -> dict:
    graph, catalogue, offline = _build(topology, scoring)
    sim = (
        Simulator(topology, seed=case.seed, interval_s=INTERVAL_S)
        if hard is None
        else HardSimulator(topology, profile=hard, seed=case.seed, interval_s=INTERVAL_S)
    )
    engine = DetectionEngine(graph, scoring, interval_s=INTERVAL_S)
    orch = IncidentOrchestrator(
        engine=engine,
        kb=kb,
        provider=provider or offline,
        offline=offline,
        catalogue=catalogue,
        gate=SafetyGate(load_safety(), catalogue),
        diagnose_after_s=diagnose_after_s,
        provisional_after_s=provisional_after_s,
    )
    for _ in range(WARM_TICKS):
        engine.process_tick(sim.step())
    injected_at = sim.clock.now()
    sim.inject(
        case.fault,
        case.node,
        case.severity,
        300.0,
        downstream_gain=case.gain,
        scenario_id=f"SCN-diagbench-{case.seed}",
    )
    outcome = early = None
    early_at = None
    for _ in range(60):
        engine.process_tick(sim.step())
        now = sim.clock.now()
        for inc in engine.incidents.live():
            if early is None and orch.provisional_due(inc, now):
                early = orch.run_provisional(inc)
                early_at = now if early else None
            if orch.due(inc, now):
                outcome = orch.run(inc)
                decided_at = now
                break
        if outcome:
            break
    if outcome is None:
        return {
            **_base(case),
            "diagnosed": False,
            "cause": False,
            "evidence": False,
            "action": False,
            "schema_valid": False,
            "passed": False,
        }
    d = outcome.diagnosis
    cause = d.fault_type == case.fault and d.affected_node == case.node
    label = METRIC_LABEL[DEFINING_METRIC[case.fault]]
    evidence = any(
        e.startswith(f"{label} ") and e.endswith("|Telemetry") for e in d.supporting_evidence
    )
    try:
        in_catalogue = ActionName(d.recommended_action.value) is not None
    except ValueError:
        in_catalogue = False
    action = (
        in_catalogue
        and catalogue.valid_for(d.recommended_action, case.fault)
        and d.validation_passed
    )
    return {
        **_base(case),
        "diagnosed": True,
        "diagnosed_fault": d.fault_type.value if d.fault_type else None,
        "diagnosed_node": d.affected_node,
        "action_taken": d.recommended_action.value,
        "confidence": d.confidence,
        "decision": outcome.safety.decision.value,
        "failed_checks": list(outcome.safety.failed_checks),
        "schema_valid": d.validation_passed,
        "provider_label": d.provider_label,
        "injection_to_audit_s": (decided_at - injected_at).total_seconds(),
        # the first record of any kind: the provisional one when there is one, else the decision
        "injection_to_first_record_s": ((early_at or decided_at) - injected_at).total_seconds(),
        "provisional": None
        if early is None
        else {
            "fault": early.diagnosis.fault_type.value if early.diagnosis.fault_type else None,
            "node": early.diagnosis.affected_node,
            "correct": early.diagnosis.fault_type == case.fault
            and early.diagnosis.affected_node == case.node,
            "amended": early.diagnosis.fault_type != d.fault_type
            or early.diagnosis.affected_node != d.affected_node,
        },
        "cause": cause,
        "evidence": evidence,
        "action": action,
        "passed": cause and evidence and action,
    }


def _base(case: BenchCase) -> dict:
    return {
        "id": case.id,
        "seed": case.seed,
        "fault": case.fault.value,
        "node": case.node,
        "severity": case.severity,
        "downstream_gain": case.gain,
    }


def summarise(rows: list[dict]) -> dict:
    n = len(rows)
    by_fault: dict[str, dict] = {}
    for r in rows:
        b = by_fault.setdefault(r["fault"], {"n": 0, "cause": 0, "passed": 0})
        b["n"] += 1
        b["cause"] += int(r["cause"])
        b["passed"] += int(r["passed"])
    times = sorted(r["injection_to_audit_s"] for r in rows if r.get("diagnosed"))
    first = sorted(r["injection_to_first_record_s"] for r in rows if r.get("diagnosed"))

    def p95_of(values: list[float]) -> float | None:
        return values[min(len(values) - 1, int(0.95 * len(values)))] if values else None

    p95 = p95_of(times)
    early = [r for r in rows if r.get("provisional")]
    congestion = [r for r in early if r["fault"] == FaultType.CONGESTION.value]
    return {
        "n": n,
        "diagnosed": sum(int(r["diagnosed"]) for r in rows),
        "cause_accuracy": sum(int(r["cause"]) for r in rows) / n,
        "evidence_rate": sum(int(r["evidence"]) for r in rows) / n,
        "action_allowed_rate": sum(int(r["action"]) for r in rows) / n,
        "rubric_pass_rate": sum(int(r["passed"]) for r in rows) / n,
        "by_fault": by_fault,
        "injection_to_audit_median_s": times[len(times) // 2] if times else None,
        "injection_to_audit_p95_s": p95,
        "injection_to_first_record_median_s": first[len(first) // 2] if first else None,
        "injection_to_first_record_p95_s": p95_of(first),
        "provisional": {
            "n": len(early),
            "correct": sum(int(r["provisional"]["correct"]) for r in early),
            "amended": sum(int(r["provisional"]["amended"]) for r in early),
            "congestion_n": len(congestion),
            "congestion_correct": sum(int(r["provisional"]["correct"]) for r in congestion),
        },
    }


def run(
    *,
    provider=None,
    kb: KnowledgeBase | None = None,
    cases: list[BenchCase] | None = None,
    diagnose_after_s: float = 15.0,
    provisional_after_s: float | None = 0.0,
    hard: bool = False,
) -> dict:
    topology = load_topology()
    scoring = load_scoring()
    kb = kb or KnowledgeBase()
    cases = cases or make_cases([n.id for n in topology.nodes])
    rows = [
        run_case(
            c,
            topology,
            scoring,
            kb,
            provider=provider,
            diagnose_after_s=diagnose_after_s,
            provisional_after_s=provisional_after_s,
            hard=hard_profile(c.seed) if hard else None,
        )
        for c in cases
    ]
    out = summarise(rows)
    out["cases"] = rows
    out["provider"] = "Offline rules"
    out["kb_incidents"] = len(kb.incidents)
    return out
