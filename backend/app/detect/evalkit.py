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


@dataclass
class EvalScenario:
    name: str
    seed: int
    ticks: int
    fault: dict | None  # fault_type, node_id, severity, start_tick, duration_ticks, downstream_gain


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
    sim = Simulator(
        topology, seed=sc.seed, interval_s=INTERVAL_S, scenario_id=f"SCN-eval-{sc.seed}"
    )
    gt = None
    if sc.fault:
        f = sc.fault
        gt = sim.inject(
            FaultType(f["fault_type"]),
            f["node_id"],
            f["severity"],
            f["duration_ticks"] * INTERVAL_S,
            start_tick=f["start_tick"],
            downstream_gain=f["downstream_gain"],
            scenario_id=f"SCN-eval-{sc.seed}",
        )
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
    end = start + sc.fault["duration_ticks"] if sc.fault and start is not None else None
    for t in range(sc.ticks):
        frames: list[TelemetryFrame] = sim.step()
        res = engine.process_tick(frames)
        thr = thr_engine.process_tick(frames) if thr_engine else None
        positive = start is not None and end is not None and start <= t < end
        tail = start is not None and end is not None and end <= t < end + TAIL_TICKS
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
    return RunResult(sc, gt, records, first_alert, open_tick, ranked, base, ranked_scores)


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
