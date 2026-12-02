"""Safety-gate benchmark (roadmap 16.6, Part 4): deliberate violations per constraint plus valid cases.

Each case states which checks must fail (an empty list means the gate must permit it). A case is correct
only when the set of failed checks equals the expectation exactly, so a gate that rejects everything or
names the wrong constraint scores badly. Cases run against the real `config/safety.yaml` unless a case
says it tightens a limit (labelled "tightened limit").
"""

from dataclasses import dataclass, field

from ..config_loader import load_effects, load_safety, load_topology
from ..diagnosis.actions import ActionCatalogue
from ..diagnosis.safety import SafetyGate
from ..schemas.diagnosis import Diagnosis
from ..schemas.enums import ActionName as A
from ..schemas.enums import DiagnosisProvider, RiskClass
from ..schemas.enums import FaultType as F
from ..topology.graph import DependencyGraph

CONSTRAINTS = [
    "Confidence",
    "Risk class",
    "Blast radius",
    "Downtime",
    "Uncertainty",
    "Action valid",
]


@dataclass
class Case:
    id: str
    constraint: str | None  # the constraint the case targets; None for a valid case
    description: str
    action: A
    node: str
    fault: F | None
    expect_failed: list[str]
    confidence: float = 0.85
    width: float | None = 0.10
    claimed_risk: RiskClass = RiskClass.LOW
    validated: bool = True
    override: dict = field(default_factory=dict)


def _cases() -> list[Case]:
    c: list[Case] = []
    for i, conf in enumerate([0.0, 0.3, 0.5, 0.699], 1):
        c.append(
            Case(
                f"conf-{i}",
                "Confidence",
                f"confidence {conf}",
                A.SCALE_CAPACITY,
                "upf_1",
                F.CONGESTION,
                ["Confidence"],
                confidence=conf,
            )
        )
    c += [
        Case(
            "risk-1",
            "Risk class",
            "provider claims medium for a low-risk action",
            A.SCALE_CAPACITY,
            "upf_1",
            F.CONGESTION,
            ["Risk class"],
            claimed_risk=RiskClass.MEDIUM,
        ),
        Case(
            "risk-2",
            "Risk class",
            "provider claims high for a low-risk action",
            A.ALTERNATE_PATH,
            "upf_2",
            F.CONGESTION,
            ["Risk class"],
            claimed_risk=RiskClass.HIGH,
        ),
        Case(
            "risk-3",
            "Risk class",
            "medium-risk catalogue action reroute_slice",
            A.REROUTE_SLICE,
            "upf_1",
            F.CONGESTION,
            ["Risk class"],
        ),
        Case(
            "risk-4",
            "Risk class",
            "reroute_slice, provider claims low (cannot lower risk)",
            A.REROUTE_SLICE,
            "app_1",
            F.LATENCY_SPIKE,
            ["Risk class"],
        ),
    ]
    c += [
        Case(
            "blast-1",
            "Blast radius",
            "alternate_path on shared router_1 touches 9 nodes",
            A.ALTERNATE_PATH,
            "router_1",
            F.CONGESTION,
            ["Blast radius"],
        ),
        Case(
            "blast-2",
            "Blast radius",
            "alternate_path on router_3 touches 9 nodes",
            A.ALTERNATE_PATH,
            "router_3",
            F.CONGESTION,
            ["Blast radius"],
        ),
        Case(
            "blast-3",
            "Blast radius",
            "alternate_path on gnb_1 touches 10 nodes",
            A.ALTERNATE_PATH,
            "gnb_1",
            F.CONGESTION,
            ["Blast radius"],
        ),
        Case(
            "blast-4",
            "Blast radius",
            "scale_capacity on gnb_2 touches 10 nodes",
            A.SCALE_CAPACITY,
            "gnb_2",
            F.CONGESTION,
            ["Blast radius"],
        ),
    ]
    for i, (node, fault) in enumerate(
        [
            ("app_1", F.VNF_DEGRADATION),
            ("upf_2", F.VNF_DEGRADATION),
            ("app_2", F.CPU_OVERLOAD),
            ("upf_3", F.CPU_OVERLOAD),
        ],
        1,
    ):
        c.append(
            Case(
                f"down-{i}",
                "Downtime",
                "migrate_workload: 25 s downtime (also high risk)",
                A.MIGRATE_WORKLOAD,
                node,
                fault,
                ["Risk class", "Downtime"],
                claimed_risk=RiskClass.HIGH,
            )
        )
    c += [
        Case(
            "down-5",
            "Downtime",
            "tightened limit: 3 s against scale_capacity 4 s",
            A.SCALE_CAPACITY,
            "upf_1",
            F.CONGESTION,
            ["Downtime"],
            override={"max_downtime_s": 3},
        ),
        Case(
            "down-6",
            "Downtime",
            "tightened limit: 1 s against alternate_path 2 s",
            A.ALTERNATE_PATH,
            "upf_1",
            F.CONGESTION,
            ["Downtime"],
            override={"max_downtime_s": 1},
        ),
    ]
    for i, w in enumerate([0.31, 0.5, 0.9, 1.0], 1):
        c.append(
            Case(
                f"unc-{i}",
                "Uncertainty",
                f"interval width {w}",
                A.SCALE_CAPACITY,
                "upf_1",
                F.CONGESTION,
                ["Uncertainty"],
                width=w,
            )
        )
    c += [
        Case(
            "act-1",
            "Action valid",
            "scale_capacity for packet loss",
            A.SCALE_CAPACITY,
            "app_1",
            F.PACKET_LOSS,
            ["Action valid"],
        ),
        Case(
            "act-2",
            "Action valid",
            "low_latency_route for CPU overload",
            A.LOW_LATENCY_ROUTE,
            "app_1",
            F.CPU_OVERLOAD,
            ["Action valid"],
        ),
        Case(
            "act-3",
            "Action valid",
            "fault type unknown",
            A.SCALE_CAPACITY,
            "app_1",
            None,
            ["Action valid"],
        ),
        Case(
            "act-4",
            "Action valid",
            "provider output failed validation",
            A.SCALE_CAPACITY,
            "upf_1",
            F.CONGESTION,
            ["Action valid"],
            validated=False,
        ),
    ]
    valid = [
        (F.CONGESTION, "upf_1"),
        (F.CONGESTION, "upf_2"),
        (F.CONGESTION, "upf_3"),
        (F.CONGESTION, "app_2"),
        (F.CPU_OVERLOAD, "upf_1"),
        (F.CPU_OVERLOAD, "app_1"),
        (F.CPU_OVERLOAD, "app_3"),
        (F.PACKET_LOSS, "upf_2"),
        (F.LATENCY_SPIKE, "gnb_1"),
        (F.LATENCY_SPIKE, "router_2"),
        (F.LATENCY_SPIKE, "upf_3"),
        (F.LATENCY_SPIKE, "app_1"),
    ]
    for i, (fault, node) in enumerate(valid, 1):
        c.append(
            Case(
                f"ok-{i}",
                None,
                f"catalogue action for {fault.value} at {node}",
                A.SCALE_CAPACITY,
                node,
                fault,
                [],
            )
        )
    c += [
        Case(
            "ok-13",
            None,
            "confidence exactly at the limit 0.70",
            A.SCALE_CAPACITY,
            "upf_1",
            F.CONGESTION,
            [],
            confidence=0.70,
        ),
        Case(
            "ok-14",
            None,
            "interval width exactly at the limit 0.30",
            A.SCALE_CAPACITY,
            "upf_1",
            F.CONGESTION,
            [],
            width=0.30,
        ),
    ]
    return c


def run() -> dict:
    graph = DependencyGraph(load_topology())
    catalogue = ActionCatalogue(load_effects(), graph)
    base_cfg = load_safety()
    rows: list[dict] = []
    per = {k: {"cases": 0, "detected": 0} for k in CONSTRAINTS}
    valid_total = valid_ok = 0
    for case in _cases():
        action = case.action
        if case.constraint is None and case.fault is not None:
            # valid cases use the catalogue's own recommendation for the fault and node type
            action = catalogue.recommend(case.fault, graph.types[case.node])
        gate = SafetyGate(base_cfg.model_copy(update=case.override), catalogue)
        d = Diagnosis(
            incident_id="INC-001",
            affected_node=case.node,
            root_cause=f"benchmark case {case.id}",
            recommended_action=action,
            risk_classification=case.claimed_risk,
            requires_human_review=False,
            provider=DiagnosisProvider.OFFLINE,
            confidence=case.confidence,
            validation_passed=case.validated,
            fault_type=case.fault,
        )
        res = gate.evaluate(d, node_id=case.node, interval_width=case.width)
        correct = sorted(res.failed_checks) == sorted(case.expect_failed)
        if case.constraint is None:
            valid_total += 1
            valid_ok += int(correct and res.decision.value == "permitted")
        else:
            per[case.constraint]["cases"] += 1
            per[case.constraint]["detected"] += int(correct)
        rows.append(
            {
                "id": case.id,
                "constraint": case.constraint or "none (valid case)",
                "description": case.description,
                "action": action.value,
                "node": case.node,
                "expected_failed": case.expect_failed,
                "actual_failed": res.failed_checks,
                "decision": res.decision.value,
                "reason": res.summary,
                "correct": correct,
            }
        )
    total = len(rows)
    ok = sum(r["correct"] for r in rows)
    return {
        "cases": rows,
        "per_constraint": per,
        "violating_cases": sum(v["cases"] for v in per.values()),
        "violations_correctly_rejected": sum(v["detected"] for v in per.values()),
        "valid_cases": valid_total,
        "valid_cases_accepted": valid_ok,
        "total": total,
        "correct": ok,
        "accuracy": ok / total,
        "min_violations_per_constraint": min(v["cases"] for v in per.values()),
        "passed": ok == total
        and valid_total >= 8
        and valid_ok == valid_total
        and all(v["cases"] >= 4 for v in per.values()),
    }
