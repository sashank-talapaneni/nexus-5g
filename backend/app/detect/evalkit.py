"""Evaluation kit shared by scripts/eval_detection.py and scripts/eval_localisation.py (T43).

Scenarios are generated from a seed so held-out runs are reproducible. Development seeds (1-8)
are for tuning; held-out seeds (9001+) are only used by the default run of the eval scripts.
"""

import random
from dataclasses import dataclass, field

import numpy as np

from ..config_loader import ScoringConfig, SlaConfig, Topology
from ..schemas.enums import FaultType
from ..schemas.simulation import GroundTruth
from ..schemas.telemetry import TelemetryFrame
from ..sim.engine import Simulator
from ..sim.faults import RAMP_DOWN_TICKS
from ..sim.hard import HardProfile, HardSimulator
from ..topology.graph import DependencyGraph
from .engine import DetectionEngine
from .localise import highest_risk_baseline
from .scoring import ThresholdScorer

DEV_SEEDS = list(range(1, 9))
HELD_OUT_SEEDS = list(range(9001, 9004))
INTERVAL_S = 5.0
LOCALISE_AFTER_TICKS = 4  # localisation is read this many ticks after the incident opens
TAIL_TICKS = RAMP_DOWN_TICKS + 4  # ticks after a fault ends that belong to neither class
GAINS = (1.0, 1.0, 1.0, 1.5, 2.0, 2.6)

# Hard family (Stage 8). Seeds are its own: never part of an easy split or of another hard split.
HARD_DEV_SEEDS = [21001]
HARD_HELD_OUT_SEEDS = [29001, 29002, 29003]
HARD_GAINS = (1.0, 1.0, 1.5, 2.0, 2.6, 3.0)


@dataclass
class EvalScenario:
    name: str
    seed: int
    ticks: int
    fault: dict | None  # fault_type, node_id, severity, start_tick, duration_ticks, downstream_gain
    extra: tuple[dict, ...] = ()  # further faults running at the same time (hard family)
    hard: HardProfile | None = None  # measurement degradation; None is the easy simulator

    @property
    def faults(self) -> list[dict]:
        return [] if self.fault is None else [self.fault, *self.extra]


def make_scenarios(
    seeds: list[int], topology: Topology, *, healthy_per_seed: int = 1
) -> list[EvalScenario]:
    """Every (fault kind, node) pair once per seed with seed-derived severity, timing and gain."""
    out: list[EvalScenario] = []
    for seed in seeds:
        for ki, kind in enumerate(FaultType):
            for ni, node in enumerate(topology.nodes):
                rng = random.Random(f"{seed}|{kind.value}|{node.id}")
                start = rng.randint(30, 38)
                duration = rng.randint(40, 70)
                fault = {
                    "fault_type": kind.value,
                    "node_id": node.id,
                    "severity": round(rng.uniform(0.45, 1.0), 3),
                    "start_tick": start,
                    "duration_ticks": duration,
                    "downstream_gain": rng.choice(GAINS),
                }
                out.append(
                    EvalScenario(
                        f"{kind.value}@{node.id}",
                        seed * 100 + ki * 12 + ni,
                        start + duration + 25,
                        fault,
                    )
                )
        for h in range(healthy_per_seed):
            out.append(EvalScenario(f"healthy#{h}", seed * 100 + 99 - h, 120, None))
    return out


def make_hard_scenarios(
    seeds: list[int], topology: Topology, *, healthy_per_seed: int = 1
) -> list[EvalScenario]:
    """Every (fault kind, node) pair once per seed, measured badly (Stage 8).

    About half have a slow onset (ramp of 8 to 30 ticks), about half a second fault on a node of
    another slice that overlaps the first, and most make a downstream node look worse.
    """
    out: list[EvalScenario] = []
    kinds = list(FaultType)
    for seed in seeds:
        for ki, kind in enumerate(kinds):
            for ni, node in enumerate(topology.nodes):
                rng = random.Random(f"hard|{seed}|{kind.value}|{node.id}")
                profile = HardProfile(
                    noise=rng.choice((2.0, 3.0)),
                    drift=round(rng.uniform(0.05, 0.20), 3),
                    burst_rate=round(rng.uniform(0.01, 0.04), 3),
                )
                first = _hard_fault(rng, kind, node.id, rng.randint(30, 38))
                extra: tuple[dict, ...] = ()
                if rng.random() < 0.5:
                    other = rng.choice([n for n in topology.nodes if n.slice_id != node.slice_id])
                    start = first["start_tick"] + rng.randint(5, first["duration_ticks"] // 2)
                    extra = (_hard_fault(rng, rng.choice(kinds), other.id, start),)
                end = max(f["start_tick"] + f["duration_ticks"] for f in (first, *extra))
                out.append(
                    EvalScenario(
                        f"hard-{kind.value}@{node.id}",
                        seed * 100 + ki * 12 + ni,
                        end + 25,
                        first,
                        extra,
                        profile,
                    )
                )
        for h in range(healthy_per_seed):
            rng = random.Random(f"hard|{seed}|healthy|{h}")
            profile = HardProfile(noise=rng.choice((2.0, 3.0)))
            out.append(
                EvalScenario(f"hard-healthy#{h}", seed * 100 + 99 - h, 120, None, (), profile)
            )
    return out


def _hard_fault(rng: random.Random, kind: FaultType, node_id: str, start: int) -> dict:
    return {
        "fault_type": kind.value,
        "node_id": node_id,
        "severity": round(rng.uniform(0.45, 1.0), 3),
        "start_tick": start,
        "duration_ticks": rng.randint(40, 70),
        "downstream_gain": rng.choice(HARD_GAINS),
        "ramp_up_ticks": rng.randint(8, 30) if rng.random() < 0.5 else None,
    }


def build_simulator(
    sc: EvalScenario, topology: Topology, scenario_id: str
) -> tuple[Simulator, list[GroundTruth]]:
    """The simulator for a scenario with every fault injected. One place, so labels match frames."""
    common = {"seed": sc.seed, "interval_s": INTERVAL_S, "scenario_id": scenario_id}
    sim = (
        Simulator(topology, **common)
        if sc.hard is None
        else HardSimulator(topology, profile=sc.hard, **common)
    )
    truths = [
        sim.inject(
            FaultType(f["fault_type"]),
            f["node_id"],
            f["severity"],
            f["duration_ticks"] * INTERVAL_S,
            start_tick=f["start_tick"],
            downstream_gain=f["downstream_gain"],
            scenario_id=scenario_id,
            ramp_up_ticks=f.get("ramp_up_ticks"),
        )
        for f in sc.faults
    ]
    return sim, truths


@dataclass
class FaultLocalisation:
    """Hard family: ranking read when one particular fault is noticed (several may be running)."""

    node_id: str
    top1: bool = False
    top3: bool = False
    baseline_top1: bool = False
    baseline_top3: bool = False
    alerted_tick: int | None = None


@dataclass
class TickRecord:
    tick: int
    positive: bool  # a fault is active
    ignore: bool  # inside the tail after a fault; excluded from detection scoring
    max_score: float
    alert_active: bool
    threshold_breach: bool
    node_scores: dict[str, float] = field(default_factory=dict)
    node_alert: dict[str, bool] = field(default_factory=dict)
    node_breach: dict[str, bool] = field(default_factory=dict)


@dataclass
class RunResult:
    scenario: EvalScenario
    ground_truth: GroundTruth | None
    records: list[TickRecord]
    first_alert_tick: int | None
    incident_open_tick: int | None
    ranked: list[str] | None  # localisation read at open + LOCALISE_AFTER_TICKS
    baseline_ranked: list[str] | None
    ranked_scores: dict[str, float] | None = None
    per_fault: list[FaultLocalisation] = field(default_factory=list)


def _read_localisation(engine: DetectionEngine, item: FaultLocalisation) -> None:
    """Correct if the fault's node leads (top-1) or is near the top (top-3) of any live incident.

    One merged incident can only put one of two faults first, so merging still costs a miss.
    """
    incidents = engine.incidents.live() or list(engine.incidents.incidents.values())
    for inc in incidents:
        if not inc.localisation:
            continue
        ranked = [c.node_id for c in inc.localisation.ranked]
        base = highest_risk_baseline(
            {n: engine.episodes[n] for n in inc.localisation.anomalous_nodes}
        )
        item.top1 |= ranked[:1] == [item.node_id]
        item.top3 |= item.node_id in ranked[:3]
        item.baseline_top1 |= base[:1] == [item.node_id]
        item.baseline_top3 |= item.node_id in base[:3]


def run_scenario(
    sc: EvalScenario,
    topology: Topology,
    cfg: ScoringConfig,
    sla: SlaConfig,
    graph: DependencyGraph,
    *,
    with_threshold: bool = True,
    scorer=None,
) -> RunResult:
    sim, truths = build_simulator(sc, topology, f"SCN-eval-{sc.seed}")
    gt = truths[0] if truths else None
    engine = DetectionEngine(graph, cfg, interval_s=INTERVAL_S, scorer=scorer)
    thr_engine = (
        DetectionEngine(graph, cfg, interval_s=INTERVAL_S, scorer=ThresholdScorer(cfg, sla))
        if with_threshold
        else None
    )
    records: list[TickRecord] = []
    first_alert = None
    open_tick = None
    ranked = base = ranked_scores = None
    start = sc.fault["start_tick"] if sc.fault else None
    windows = [(f["start_tick"], f["start_tick"] + f["duration_ticks"]) for f in sc.faults]
    per_fault = [FaultLocalisation(f["node_id"]) for f in sc.faults] if sc.hard else []
    affected = [{a.node_id for a in t.affected_nodes} for t in truths]
    for t in range(sc.ticks):
        frames: list[TelemetryFrame] = sim.step()
        res = engine.process_tick(frames)
        thr = thr_engine.process_tick(frames) if thr_engine else None
        positive = any(a <= t < b for a, b in windows)
        tail = not positive and any(b <= t < b + TAIL_TICKS for _, b in windows)
        raised = {e.alert.node_id for e in res.alert_events if e.kind == "raised"}
        for i, item in enumerate(per_fault):
            if item.alerted_tick is None and t >= windows[i][0] and raised & affected[i]:
                item.alerted_tick = t
            if item.alerted_tick is not None and t == item.alerted_tick + LOCALISE_AFTER_TICKS:
                _read_localisation(engine, item)
        scored = res.predictions
        active = {a.node_id for a in engine.alerts.active_alerts()}
        if active and first_alert is None and (start is None or t >= start):
            first_alert = t
        if open_tick is None and any(e.kind == "opened" for e in res.incident_events):
            open_tick = t
        if open_tick is not None and t == open_tick + LOCALISE_AFTER_TICKS:
            inc = engine.incidents.live() or list(engine.incidents.incidents.values())
            if inc and inc[0].localisation:
                ranked = [c.node_id for c in inc[0].localisation.ranked]
                ranked_scores = {c.node_id: c.score for c in inc[0].localisation.ranked}
                base = highest_risk_baseline(
                    {n: engine.episodes[n] for n in inc[0].localisation.anomalous_nodes}
                )
        node_breach = {n: p.score >= 1.0 for n, p in (thr.predictions if thr else {}).items()}
        records.append(
            TickRecord(
                tick=t,
                positive=positive,
                ignore=tail,
                max_score=max((p.score for p in scored.values()), default=0.0),
                alert_active=bool(active),
                threshold_breach=any(node_breach.values()),
                node_scores={n: p.score for n, p in scored.items()},
                node_alert={n: n in active for n in scored},
                node_breach=node_breach,
            )
        )
    return RunResult(
        sc, gt, records, first_alert, open_tick, ranked, base, ranked_scores, per_fault
    )


# ---- metrics -------------------------------------------------------------------------------
def auc(scores: list[float], labels: list[bool]) -> float:
    """ROC-AUC by the rank-sum statistic; ties get average ranks."""
    s = np.asarray(scores, dtype=float)
    y = np.asarray(labels, dtype=bool)
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    if n_pos == 0 or n_neg == 0:
        return float("nan")
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    sorted_s = s[order]
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and sorted_s[j + 1] == sorted_s[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y].sum() - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg))


def prf(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f1
