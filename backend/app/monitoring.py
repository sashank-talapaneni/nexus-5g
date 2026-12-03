"""Live monitoring of the running app and the metric availability table (Data sources, Validation).

Everything here is measured on this process only; it is never mixed with offline benchmarks.
"""

import statistics
import time
from typing import TYPE_CHECKING

import psutil

from . import storage
from .ingest.open5gs import METRIC_MAP
from .schemas.common import utcnow
from .schemas.enums import DataSource, MetricQuality
from .schemas.stage5 import (
    LiveMonitoring,
    MetricAvailability,
    MetricAvailabilityRow,
    NodeMetricQuality,
)
from .sim.baseline import METRIC_NAMES

if TYPE_CHECKING:
    from .runtime import Runtime

LABEL = {
    "cpu": "CPU",
    "memory": "Memory",
    "latency_ms": "Latency",
    "packet_loss": "Packet loss",
    "throughput_mbps": "Throughput",
    "prb_utilization": "PRB utilization",
}
UNIT = {
    "cpu": "fraction",
    "memory": "fraction",
    "latency_ms": "ms",
    "packet_loss": "fraction",
    "throughput_mbps": "Mbps",
    "prb_utilization": "fraction",
}
LAB_DERIVATION = {
    "cpu": "cgroup CPU time over the node's quota (routers: substituted)",
    "memory": "cgroup memory over the node's limit (routers: substituted)",
    "latency_ms": "UDP echo round trip over the node's data links",
    "packet_loss": "dropped over offered packets at the node's egress queues",
    "throughput_mbps": "interface byte counters of the node",
    "prb_utilization": "link utilisation (gNB: simulated radio; other nodes: substituted)",
}
DERIVATION = {
    DataSource.SIMULATION: {
        "cpu": "Simulated resource model",
        "memory": "Simulated resource model",
        "latency_ms": "Simulated path delay",
        "packet_loss": "Simulated link model",
        "throughput_mbps": "Simulated traffic model",
        "prb_utilization": "Simulated radio model (gNB only)",
    },
    DataSource.OPEN5GS_LIVE: LAB_DERIVATION,
    DataSource.UPLOAD: dict.fromkeys(METRIC_NAMES, "Column in the uploaded file"),
}
DERIVATION[DataSource.OPEN5GS_RECORDED] = DERIVATION[DataSource.OPEN5GS_LIVE]
DEFAULT_DERIVATION = "Reported by the active source"
FAULT_SAMPLES = 20
_PROC = psutil.Process()
_PROC.cpu_percent(None)  # prime the counter so the first reading is meaningful
_STARTED = time.monotonic()


def fault_to_alert_latency(rt: "Runtime") -> tuple[float | None, int]:
    """Median seconds (simulation time) from injection to the first alert on the injected node."""
    if rt.simulator is None:
        return None, 0
    with rt.session_factory() as s:
        truths = storage.list_ground_truth(s)[-FAULT_SAMPLES:]
        alerts = storage.list_alerts(s, limit=500)
    lat: list[float] = []
    for gt in truths:
        hits = [
            a.timestamp
            for a in alerts
            if a.node_id == gt.node_id and gt.injected_at <= a.timestamp <= gt.ends_at
        ]
        if hits:
            lat.append((min(hits) - gt.injected_at).total_seconds())
    return (round(statistics.median(lat), 1) if lat else None), len(lat)


def live_monitoring(rt: "Runtime", source_label: str) -> LiveMonitoring:
    uptime = max(time.monotonic() - _STARTED, 1e-6)
    acc, rej = rt.ingestion.accepted_total, rt.ingestion.rejected_total
    n_nodes = max(len(rt.topology.nodes), 1)
    lat, n = fault_to_alert_latency(rt)
    mem = _PROC.memory_info().rss / (1024 * 1024)
    return LiveMonitoring(
        generated_at=utcnow(),
        source_label=source_label,
        uptime_s=round(uptime, 1),
        frames_accepted=acc,
        frames_rejected=rej,
        ingestion_rate_fps=round(acc / uptime, 2) if acc else None,
        ingestion_rate_ticks_per_min=round(acc / n_nodes / uptime * 60, 2) if acc else None,
        fault_to_alert_latency_s=lat,
        fault_to_alert_samples=n,
        websocket_clients=len(rt.hub.clients),
        process_cpu_percent=round(_PROC.cpu_percent(None), 1),
        process_memory_mb=round(mem, 1),
        last_frame_at=rt.latest_timestamp,
    )


def metric_availability(rt: "Runtime", source_label: str) -> MetricAvailability:
    with rt.session_factory() as s:
        ticks = storage.recent_ticks(s, rt.source.value, 1)
    rows: list[MetricAvailabilityRow] = []
    table = DERIVATION.get(rt.source, {})
    for m in METRIC_NAMES:
        counts = {q.value: 0 for q in MetricQuality}
        for fr in ticks:
            counts[getattr(fr.metrics, m).quality.value] += 1
        if sum(counts.values()) == 0:
            quality = MetricQuality.UNAVAILABLE
        else:
            quality = MetricQuality(max(counts, key=lambda k: counts[k]))
        # a metric that is measured on some nodes only (PRB on gNBs) is shown by its dominant
        # quality, with the counts beside it
        rows.append(
            MetricAvailabilityRow(
                metric=m,
                label=LABEL[m],
                unit=UNIT[m],
                source_or_derivation=table.get(m, DEFAULT_DERIVATION),
                quality=quality,
                counts={k: v for k, v in counts.items() if v},
            )
        )
    nodes = []
    lab = rt.source in (DataSource.OPEN5GS_LIVE, DataSource.OPEN5GS_RECORDED)
    order = [n.id for n in rt.topology.nodes]
    for fr in sorted(ticks, key=lambda f: order.index(f.node_id) if f.node_id in order else 99):
        for m in METRIC_NAMES:
            src = METRIC_MAP.get(fr.node_id, {}).get(m) if lab else None
            quality = getattr(fr.metrics, m).quality
            if src is not None:
                method = src.note if quality != MetricQuality.UNAVAILABLE else "No value this tick"
            else:
                method = table.get(m, DEFAULT_DERIVATION)
            nodes.append(
                NodeMetricQuality(node_id=fr.node_id, metric=m, quality=quality, method=method)
            )
    return MetricAvailability(
        nodes=nodes,
        source_label=source_label,
        timestamp=ticks[0].timestamp if ticks else None,
        rows=rows,
        ingestion_accepted=rt.ingestion.accepted_total,
        ingestion_rejected=rt.ingestion.rejected_total,
        reject_reasons=dict(rt.ingestion.reject_reasons.most_common(5)),
    )
