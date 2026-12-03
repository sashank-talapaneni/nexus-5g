"""Open5GS / UERANSIM pathway: Prometheus mapping, live adapter, recorded replay, capture (T20).

Every canonical metric is mapped from a named PromQL query with a per-metric quality (T6):
`measured` (read directly), `derived` (computed from counters, for example ogstun bytes to Mbps),
`substituted` (a host-wide value standing in for a per-function one) or `unavailable` (null).
Nothing is invented: a missing or out-of-range answer becomes null with quality `unavailable`.

The lab (scripts/lab) gives every one of the twelve topology nodes a real counterpart: a network
namespace with its own links and cgroup. UERANSIM simulates the radio, so gNB values are never
physical radio measurements (see docs/OPEN5GS_METRICS.md).

The live adapter and the recorded replay share `map_responses`, so a replayed session goes through
exactly the code that live Prometheus answers go through.
"""

import gzip
import json
import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from ..schemas.common import utcnow
from ..schemas.enums import DataSource, MetricQuality
from ..sim.baseline import METRIC_NAMES

log = logging.getLogger("nexus.open5gs")

FORMAT_VERSION = 2
DEFAULT_INTERVAL_S = 5.0
RATE = "[10s]"
NODES = tuple(f"{kind}_{n}" for n in (1, 2, 3) for kind in ("gnb", "router", "upf", "app"))
SLICE_OF = {"1": "eMBB", "2": "URLLC", "3": "mMTC"}

_DROPS = f"rate(nexus_node_egress_drops_total{RATE})"
_PACKETS = f"rate(nexus_node_egress_packets_total{RATE})"

# query id -> PromQL. The ids are what a recorded session stores next to each response. Every KPI
# query returns one series per node (label `node`); the lab agent (scripts/lab/agent.py) exports
# the raw counters and gauges they are computed from.
QUERIES: dict[str, str] = {
    "cpu": f"clamp_max(rate(nexus_node_cpu_seconds_total{RATE}) / nexus_node_cpu_quota_cores, 1)",
    "memory": "nexus_node_memory_bytes / nexus_node_memory_limit_bytes",
    "latency_ms": "nexus_node_probe_rtt_ms",
    "packet_loss": f"{_DROPS} / clamp_min({_PACKETS} + {_DROPS}, 1)",
    "throughput_mbps": f"rate(nexus_node_data_bytes_total{RATE}) * 8 / 1e6",
    "prb_utilization": (
        f"clamp_max(max by (node) (rate(nexus_link_tx_bytes_total{RATE}) * 8 "
        "/ nexus_link_rate_bits), 1)"
    ),
    # context only (not canonical metrics): proves registration and PDU sessions in the status card
    "amf_registered_ues": "sum(fivegs_amffunction_rm_registeredsubnbr)",
    "smf_pdu_sessions": "sum(fivegs_smffunction_sm_sessionnbr)",
    "upf_sessions": "sum(fivegs_upffunction_upf_sessionnbr)",
    "targets_up": "count(up == 1)",
}
CONTEXT_QUERIES = ("amf_registered_ues", "smf_pdu_sessions", "upf_sessions", "targets_up")


@dataclass(frozen=True)
class Source:
    query_id: str
    quality: MetricQuality
    note: str


M, D, S = MetricQuality.MEASURED, MetricQuality.DERIVED, MetricQuality.SUBSTITUTED
_LATENCY = Source("latency_ms", M, "UDP echo round trip over the node's data links")
_LOSS = Source("packet_loss", D, "dropped over offered packets, node's egress queue counters")
_MEMORY = Source("memory", D, "cgroup memory in use over the node's memory limit")
_CPU = Source("cpu", D, "cgroup CPU time rate over the node's CPU quota")
_THROUGHPUT = {
    "gnb": "N3 interface (acc0) rx+tx bytes per second",
    "router": "core-side interface (core0) rx+tx bytes per second",
    "upf": "ogstun tunnel interface rx+tx bytes per second",
    "app": "service interface (svc0) rx+tx bytes per second",
}
_UTILISATION = "busiest egress link: bytes per second over the link's current rate"


def _node_map(kind: str) -> dict[str, Source]:
    """canonical metric -> source for one node type. Nothing here is labelled better than it is."""
    cpu, memory = _CPU, _MEMORY
    if kind == "router":
        cpu = Source("cpu", S, "CPU of the router node's processes; kernel forwarding not counted")
        memory = Source("memory", S, "memory of the router node's processes, not of forwarding")
    if kind == "gnb":
        prb = Source("prb_utilization", D, f"simulated radio, not real PRBs: {_UTILISATION}")
    else:
        prb = Source("prb_utilization", S, f"no radio on this node; stands in: {_UTILISATION}")
    return {
        "cpu": cpu,
        "memory": memory,
        "latency_ms": _LATENCY,
        "packet_loss": _LOSS,
        "throughput_mbps": Source("throughput_mbps", D, _THROUGHPUT[kind]),
        "prb_utilization": prb,
    }


# node -> canonical metric -> source, for every node of config/topology.json
METRIC_MAP: dict[str, dict[str, Source]] = {n: _node_map(n.split("_")[0]) for n in NODES}
NODE_SLICE = {n: SLICE_OF[n.split("_")[1]] for n in NODES}
FRACTION = {"cpu", "memory", "packet_loss", "prb_utilization"}


class SourceUnavailable(Exception):
    """The source cannot be reached. The caller must not replace it with synthetic data."""


def scalar(response: Any) -> float | None:
    """First numeric value of a Prometheus instant-query response, or None."""
    if not isinstance(response, dict) or response.get("status") != "success":
        return None
    data = response.get("data")
    result = data.get("result") if isinstance(data, dict) else None
    if not isinstance(result, list) or not result:
        return None
    try:
        raw = result[0]["value"][1]
        value = float(raw)
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def node_value(response: Any, node_id: str) -> float | None:
    """The value of the series labelled `node="<node_id>"` in a vector response, or None."""
    if not isinstance(response, dict) or response.get("status") != "success":
        return None
    data = response.get("data")
    result = data.get("result") if isinstance(data, dict) else None
    for series in result if isinstance(result, list) else []:
        if isinstance(series, dict) and series.get("metric", {}).get("node") == node_id:
            return scalar({"status": "success", "data": {"result": [series]}})
    return None


def _metric(name: str, value: float | None, quality: MetricQuality) -> dict[str, Any]:
    if value is None:
        return {"value": None, "quality": MetricQuality.UNAVAILABLE.value}
    if value < 0 or (name in FRACTION and value > 1):
        return {
            "value": None,
            "quality": MetricQuality.UNAVAILABLE.value,
        }  # out of range: no fix-up
    return {"value": round(value, 6), "quality": quality.value}


def map_responses(
    timestamp: datetime, responses: dict[str, Any], source: DataSource
) -> list[dict[str, Any]]:
    """Canonical raw frames (validator input) from one sample of query responses."""
    frames = []
    for node_id, mapping in METRIC_MAP.items():
        metrics = {}
        for name in METRIC_NAMES:
            src = mapping.get(name)
            if src is None:
                metrics[name] = _metric(name, None, MetricQuality.UNAVAILABLE)
            else:
                value = node_value(responses.get(src.query_id), node_id)
                metrics[name] = _metric(name, value, src.quality)
        if all(m["value"] is None for m in metrics.values()):
            continue  # nothing real for this node in this sample: emit no frame
        frames.append(
            {
                "timestamp": timestamp.astimezone(UTC).isoformat().replace("+00:00", "Z"),
                "slice_id": NODE_SLICE[node_id],
                "node_id": node_id,
                "node_type": node_id.split("_")[0],
                "source": source.value,
                "metrics": metrics,
            }
        )
    return frames


def compact(responses: dict[str, Any]) -> dict[str, Any]:
    """Responses with only the `node` label kept, so recorded sessions stay small."""
    out = {}
    for query_id, response in responses.items():
        try:
            result = [
                {
                    "metric": {k: v for k, v in r["metric"].items() if k == "node"},
                    "value": r["value"],
                }
                for r in response["data"]["result"]
            ]
        except (KeyError, TypeError):
            out[query_id] = response  # keep errors exactly as they were answered
            continue
        out[query_id] = {
            "status": response.get("status"),
            "data": {"resultType": "vector", "result": result},
        }
    return out


def context_from(responses: dict[str, Any]) -> dict[str, float | None]:
    return {q: scalar(responses.get(q)) for q in CONTEXT_QUERIES}


def _floor(ts: datetime, interval_s: float) -> datetime:
    epoch = ts.timestamp()
    return datetime.fromtimestamp(epoch - epoch % interval_s, UTC)


class PrometheusClient:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 3.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def query(self, promql: str) -> dict[str, Any]:
        """One instant query. Connection problems raise SourceUnavailable; bad answers do not."""
        try:
            r = self._client.get(f"{self.base_url}/api/v1/query", params={"query": promql})
        except httpx.HTTPError as e:
            raise SourceUnavailable(f"{type(e).__name__}: {e}") from e
        if r.status_code >= 500:
            raise SourceUnavailable(f"Prometheus returned HTTP {r.status_code}")
        try:
            body = r.json()
        except ValueError:
            return {"status": "error", "error": "response was not JSON"}
        return body if isinstance(body, dict) else {"status": "error"}

    def collect(self) -> dict[str, Any]:
        return {qid: self.query(q) for qid, q in QUERIES.items()}


@dataclass
class AdapterHealth:
    consecutive_failures: int = 0
    last_error: str | None = None
    last_success_at: datetime | None = None
    context: dict[str, float | None] = field(default_factory=dict)
    metrics_available: int = 0  # canonical values that were not null in the last sample


class PrometheusAdapter:
    """Live Open5GS: poll Prometheus each tick. Never fabricates frames when it cannot reach it."""

    data_source = DataSource.OPEN5GS_LIVE
    label = "Open5GS live"

    def __init__(
        self,
        client: PrometheusClient,
        *,
        interval_s: float = DEFAULT_INTERVAL_S,
        now: Callable[[], datetime] = utcnow,
    ) -> None:
        self.client = client
        self.interval_s = interval_s
        self._now = now
        self.health = AdapterHealth()

    def poll(self) -> list[dict[str, Any]]:
        try:
            responses = self.client.collect()
        except SourceUnavailable as e:
            self.health.consecutive_failures += 1
            self.health.last_error = str(e)
            raise
        now = self._now()
        frames = map_responses(_floor(now, self.interval_s), responses, self.data_source)
        self.health.consecutive_failures = 0
        self.health.last_error = None
        self.health.last_success_at = now
        self.health.context = context_from(responses)
        self.health.metrics_available = sum(
            m["value"] is not None for f in frames for m in f["metrics"].values()
        )
        return frames


@dataclass
class SessionInfo:
    path: Path
    exists: bool
    placeholder: bool = False
    samples: int = 0
    interval_s: float = DEFAULT_INTERVAL_S
    note: str = ""
    captured_at: str | None = None
    error: str | None = None


def read_session(path: Path) -> tuple[SessionInfo, list[dict[str, Any]]]:
    """Parse a session file: line 1 is the header, every other line is one sample."""
    info = SessionInfo(path=path, exists=path.is_file())
    if not info.exists:
        info.error = f"{path.name} not found"
        return info, []
    samples: list[dict[str, Any]] = []
    try:
        raw = path.read_bytes()
        text = (gzip.decompress(raw) if path.suffix == ".gz" else raw).decode("utf-8-sig")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        header = json.loads(lines[0])
        if header.get("type") != "header" or header.get("format") != FORMAT_VERSION:
            raise ValueError(f"first line is not a version {FORMAT_VERSION} header")
        for ln in lines[1:]:
            row = json.loads(ln)
            if row.get("type") == "sample" and isinstance(row.get("responses"), dict):
                samples.append(row)
    except (ValueError, IndexError, OSError) as e:
        info.error = f"session file is not valid: {e}"
        return info, []
    info.placeholder = bool(header.get("placeholder", False))
    info.interval_s = float(header.get("interval_s", DEFAULT_INTERVAL_S))
    info.note = str(header.get("note", ""))
    info.captured_at = header.get("captured_at")
    info.samples = len(samples)
    if not samples:
        info.error = "session file has no samples"
    return info, samples


class RecordedSessionAdapter:
    """Replays a stored session through `map_responses`, labelled recorded, never live.

    Timestamps are re-based to start at `start` and keep advancing (loops continue the clock), so
    replayed frames never collide with earlier ones in storage.
    """

    data_source = DataSource.OPEN5GS_RECORDED

    def __init__(self, path: Path, *, start: datetime, interval_s: float | None = None) -> None:
        self.info, self._samples = read_session(path)
        self.interval_s = interval_s or self.info.interval_s
        self._start = start
        self._i = 0
        self.health = AdapterHealth()

    @property
    def label(self) -> str:
        suffix = " (placeholder)" if self.info.placeholder else ""
        return f"Open5GS recorded session{suffix}"

    @property
    def available(self) -> bool:
        return bool(self._samples)

    def poll(self) -> list[dict[str, Any]]:
        if not self._samples:
            raise SourceUnavailable(self.info.error or "no recorded session")
        sample = self._samples[self._i % len(self._samples)]
        ts = self._start + timedelta(seconds=self._i * self.interval_s)
        self._i += 1
        frames = map_responses(ts, sample["responses"], self.data_source)
        self.health.last_success_at = utcnow()
        self.health.context = context_from(sample["responses"])
        self.health.metrics_available = sum(
            m["value"] is not None for f in frames for m in f["metrics"].values()
        )
        return frames


def _header(*, placeholder: bool, interval_s: float, note: str, url: str | None) -> dict[str, Any]:
    return {
        "type": "header",
        "format": FORMAT_VERSION,
        "placeholder": placeholder,
        "interval_s": interval_s,
        "note": note,
        "captured_at": utcnow().isoformat().replace("+00:00", "Z"),
        "prometheus_url": url,
        "queries": QUERIES,
    }


def vector(value: float | dict[str, float] | None, ts: float) -> dict[str, Any]:
    """A Prometheus instant-query response: one unlabelled value, or one series per node."""
    if value is None:
        items: list[tuple[dict[str, str], float]] = []
    elif isinstance(value, dict):
        items = [({"node": node}, v) for node, v in value.items()]
    else:
        items = [({}, value)]
    result = [{"metric": m, "value": [ts, repr(float(v))]} for m, v in items]
    return {"status": "success", "data": {"resultType": "vector", "result": result}}


def capture_session(
    client: PrometheusClient,
    out: Path,
    *,
    duration_s: float,
    interval_s: float = DEFAULT_INTERVAL_S,
    sleep: Callable[[float], None] | None = None,
    note: str = "Captured from a live Prometheus",
) -> int:
    """Record raw query responses with timestamps. Returns the number of samples written."""
    import time  # noqa: PLC0415

    sleep = sleep or time.sleep
    out.parent.mkdir(parents=True, exist_ok=True)
    n = max(1, int(duration_s // interval_s))
    written = 0
    with out.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            json.dumps(
                _header(placeholder=False, interval_s=interval_s, note=note, url=client.base_url)
            )
            + "\n"
        )
        for i in range(n):
            t = utcnow()
            row = {
                "type": "sample",
                "t": t.isoformat().replace("+00:00", "Z"),
                "responses": compact(client.collect()),
            }
            fh.write(json.dumps(row) + "\n")
            fh.flush()
            written += 1
            if i < n - 1:
                sleep(interval_s)
    return written


PLACEHOLDER_NOTE = (
    "PLACEHOLDER: generated for tests in the real file format. "
    "Not captured from Open5GS. Replace it with scripts/lab/capture.ps1 -Fixture output."
)


def write_placeholder_session(path: Path, *, samples: int = 120) -> int:
    """Deterministic synthetic session in the real format, marked as a placeholder everywhere."""
    path.parent.mkdir(parents=True, exist_ok=True)
    t0 = datetime(2026, 1, 1, tzinfo=UTC).timestamp()
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        header = _header(
            placeholder=True, interval_s=DEFAULT_INTERVAL_S, note=PLACEHOLDER_NOTE, url=None
        )
        header["captured_at"] = "2026-01-01T00:00:00Z"  # fixed so the fixture is reproducible
        fh.write(json.dumps(header) + "\n")
        for i in range(samples):
            wave = 0.5 + 0.5 * math.sin(i / 9.0)
            stress = max(0.0, (i - samples * 0.65) / (samples * 0.2))  # a rise near the end
            stress = min(stress, 1.0)

            def per_node(base: float, rise: float) -> dict[str, float]:
                return {n: base + (rise if n == "upf_1" else 0.0) for n in NODES}  # noqa: B023

            vals: dict[str, float | dict[str, float]] = {
                "cpu": per_node(0.22 + 0.06 * wave, 0.45 * stress),
                "memory": per_node(0.06, 0.05 * stress),
                "latency_ms": per_node(4 + wave, 40 * stress),
                "packet_loss": per_node(0.001, 0.06 * stress),
                "throughput_mbps": per_node(38 + 4 * wave, -12 * stress),
                "prb_utilization": per_node(0.30 + 0.03 * wave, 0.6 * stress),
                "amf_registered_ues": 3,
                "smf_pdu_sessions": 3,
                "upf_sessions": 3,
                "targets_up": 8,
            }
            ts = t0 + i * DEFAULT_INTERVAL_S
            row = {
                "type": "sample",
                "t": datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z"),
                "responses": {q: vector(v, ts) for q, v in vals.items()},
            }
            fh.write(json.dumps(row) + "\n")
    return samples
