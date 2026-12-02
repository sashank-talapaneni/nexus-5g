"""Localisation: rank candidate source nodes (T42).

Signals, each in 0..1 (weights in config/scoring.yaml):
- onset: earlier threshold crossing wins. The crossing time is interpolated between ticks, so two
  nodes that cross within the same tick are still ordered.
- magnitude: peak risk of the node during its anomalous episode.
- position: share of the other anomalous nodes that sit downstream of the candidate minus the
  share that sit upstream (0.5 is neutral).
- local_resource: cpu, memory or prb deviation. Traffic carries latency, loss and throughput
  symptoms to neighbours, but not another node's resource saturation.
The detected node (where the first alert fired) is kept apart from the ranked source.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ..config_loader import LocalisationConfig
from ..schemas.detect import Localisation, RankedCandidate
from ..topology.graph import DependencyGraph


@dataclass(frozen=True)
class Obs:
    """One tick of one node, as kept by the engine."""

    ts: datetime
    score: float  # 0 when the node could not be scored
    resource: float  # 0..1 deviation of cpu/memory/prb from the quiet baseline
    resource_metric: str | None = None


END_TICKS = 3  # ticks below the onset score that end an episode


@dataclass
class Episode:
    """One anomalous run of a node: from the interpolated onset until the node settles."""

    onset: datetime | None
    peak: float
    resource: float
    resource_metric: str | None
    last_above: datetime
    below_ticks: int = 0

    @property
    def open(self) -> bool:
        return self.below_ticks < END_TICKS


def update_episode(
    current: Episode | None, prev: Obs | None, obs: Obs, onset_score: float
) -> Episode | None:
    """Advance a node's episode with this tick's observation."""
    above = obs.score >= onset_score
    if current is None or (not current.open and above):
        if not above:
            return current
        onset = obs.ts
        if prev is not None and prev.score < onset_score and obs.score > prev.score:
            frac = (onset_score - prev.score) / (obs.score - prev.score)
            onset = prev.ts + timedelta(seconds=(obs.ts - prev.ts).total_seconds() * frac)
        return Episode(onset, obs.score, obs.resource, obs.resource_metric, obs.ts)
    if above:
        current.below_ticks = 0
        current.last_above = obs.ts
        current.peak = max(current.peak, obs.score)
        if obs.resource > current.resource:
            current.resource, current.resource_metric = obs.resource, obs.resource_metric
    else:
        current.below_ticks += 1
    return current


def localise(
    detected_node: str,
    episodes_in: dict[str, Episode],
    graph: DependencyGraph,
    cfg: LocalisationConfig,
    now: datetime,
    interval_s: float,
    since: datetime | None = None,
) -> Localisation:
    thr = cfg.anomalous_score
    cutoff = now - timedelta(seconds=cfg.lookback_ticks * interval_s)
    episodes: dict[str, Episode] = {}
    for node, ep in episodes_in.items():
        hops = graph.hops(detected_node, node)
        if hops is None or hops > cfg.max_hops:
            continue
        # An episode that ended before this incident opened belongs to an earlier incident (found
        # in Stage 3: a second fault soon after the first was blamed on the first fault's nodes).
        if since is not None and ep.last_above < since - timedelta(seconds=interval_s):
            continue
        if ep.peak >= thr and ep.last_above >= cutoff:
            episodes[node] = ep
    anomalous = sorted(episodes)
    if not anomalous:
        return Localisation(detected_node=detected_node, computed_at=now, anomalous_nodes=[])

    onsets = {n: e.onset for n, e in episodes.items() if e.onset is not None}
    earliest = min(onsets.values()) if onsets else None
    w = cfg.weights
    tau_s = cfg.onset_tau_ticks * interval_s
    candidates: list[RankedCandidate] = []
    for node in anomalous:
        ep = episodes[node]
        others = [n for n in anomalous if n != node]
        lag = (ep.onset - earliest).total_seconds() if ep.onset and earliest else None
        onset_c = math.exp(-lag / tau_s) if lag is not None else 0.0
        magnitude_c = ep.peak
        if others:
            down = len(set(others) & graph.downstream(node)) / len(others)
            up = len(set(others) & graph.upstream(node)) / len(others)
            position_c = 0.5 + 0.5 * (down - up)
        else:
            down = up = 0.0
            position_c = 0.5
        resource_c = ep.resource
        score = (
            w["onset"] * onset_c
            + w["magnitude"] * magnitude_c
            + w["position"] * position_c
            + w["local_resource"] * resource_c
        )
        evidence = []
        if lag is not None:
            if lag < 1e-6:
                evidence.append("Earliest onset among the anomalous nodes")
            else:
                evidence.append(f"Onset {lag:.0f} s after the earliest anomalous node")
        evidence.append(f"Peak risk {ep.peak:.2f}")
        if others:
            dn = sorted(set(others) & graph.downstream(node))
            upn = sorted(set(others) & graph.upstream(node))
            if dn:
                evidence.append(f"Upstream of {len(dn)} other anomalous node(s): {', '.join(dn)}")
            if upn:
                evidence.append(
                    f"Downstream of {len(upn)} other anomalous node(s): {', '.join(upn)}"
                )
        if resource_c > 0.2:
            evidence.append(
                f"Resource metric deviates on this node ({ep.resource_metric or 'cpu/memory/prb'})"
                " which neighbours cannot receive through traffic"
            )
        candidates.append(
            RankedCandidate(
                rank=1,
                node_id=node,
                score=round(min(1.0, max(0.0, score)), 4),
                onset=ep.onset.astimezone(UTC) if ep.onset else None,
                onset_lag_s=round(lag, 2) if lag is not None else None,
                peak_risk=round(ep.peak, 4),
                components={
                    "onset": round(onset_c, 4),
                    "magnitude": round(magnitude_c, 4),
                    "position": round(position_c, 4),
                    "local_resource": round(resource_c, 4),
                },
                evidence=evidence,
            )
        )
    candidates.sort(
        key=lambda c: (-c.score, c.onset_lag_s if c.onset_lag_s is not None else 1e9, c.node_id)
    )
    ranked = [c.model_copy(update={"rank": i + 1}) for i, c in enumerate(candidates)]
    return Localisation(
        detected_node=detected_node, computed_at=now, anomalous_nodes=anomalous, ranked=ranked
    )


def highest_risk_baseline(episodes: dict[str, Episode]) -> list[str]:
    """The comparison method: nodes ordered by peak risk, nothing else."""
    return [n for n, _ in sorted(episodes.items(), key=lambda kv: (-kv[1].peak, kv[0]))]
