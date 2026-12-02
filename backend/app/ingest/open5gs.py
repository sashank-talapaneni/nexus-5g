"""Open5GS / UERANSIM pathway: Prometheus mapping, live adapter, recorded replay, capture (T20).

Every canonical metric is mapped from a named PromQL query with a per-metric quality (T6):
`measured` (read directly), `derived` (computed from counters, for example ogstun bytes to Mbps),
`substituted` (a host-wide value standing in for a per-function one) or `unavailable` (null).
Nothing is invented: a missing or out-of-range answer becomes null with quality `unavailable`.

The lab covers two of the twelve topology nodes (`gnb_1` and `upf_1`); the others have no data
source in a single-host lab and are simply not emitted. UERANSIM simulates the radio, so gNB metrics
are never physical radio measurements (see docs/OPEN5GS_METRICS.md).

The live adapter and the recorded replay share `map_responses`, so a replayed session goes through
exactly the code that live Prometheus answers go through.
"""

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

FORMAT_VERSION = 1
DEFAULT_INTERVAL_S = 5.0
RATE = "[30s]"


def _tun(device: str, kind: str) -> str:
    return f'sum(rate(node_network_{kind}_total{{device="{device}"}}{RATE}))'


def _mbps(device: str) -> str:
    return f"({_tun(device, 'receive_bytes')} + {_tun(device, 'transmit_bytes')}) * 8 / 1e6"


def _loss(device: str) -> str:
    drops = f"({_tun(device, 'receive_drop')} + {_tun(device, 'transmit_drop')})"
    pkts = f"({_tun(device, 'receive_packets')} + {_tun(device, 'transmit_packets')})"
    return f"{drops} / clamp_min({pkts}, 1)"


# query id -> PromQL. The ids are what a recorded session stores next to each response.
QUERIES: dict[str, str] = {
    "host_cpu": f'1 - avg(rate(node_cpu_seconds_total{{mode="idle"}}{RATE}))',
    "host_mem": "1 - (node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes)",
    "ogstun_mbps": _mbps("ogstun"),
    "ogstun_loss": _loss("ogstun"),
    "uesimtun_mbps": _mbps("uesimtun0"),
    "uesimtun_loss": _loss("uesimtun0"),
    "probe_latency_ms": 'probe_duration_seconds{job="nexus-probe"} * 1000',
    # context only (not canonical metrics): proves registration and PDU session in the status card
    "amf_registered_ues": "fivegs_amffunction_rm_registeredsubnbr",
    "smf_pdu_sessions": "fivegs_smffunction_sm_sessionnbr",
    "upf_sessions": "fivegs_upffunction_upf_sessionnbr",
}
CONTEXT_QUERIES = ("amf_registered_ues", "smf_pdu_sessions", "upf_sessions")


@dataclass(frozen=True)
class Source:
    query_id: str
    quality: MetricQuality
    note: str


def _s(query_id: str, quality: MetricQuality, note: str) -> Source:
    return Source(query_id, quality, note)


M, D, S = MetricQuality.MEASURED, MetricQuality.DERIVED, MetricQuality.SUBSTITUTED
_HOST = "Host-wide value (node_exporter) standing in for a per-function value"

# node -> canonical metric -> source. A metric not listed is unavailable for that node.
METRIC_MAP: dict[str, dict[str, Source]] = {
    "upf_1": {
        "cpu": _s("host_cpu", S, _HOST),
        "memory": _s("host_mem", S, _HOST),
        "packet_loss": _s("ogstun_loss", D, "ogstun drops over packets, from interface counters"),
        "latency_ms": _s("probe_latency_ms", M, "blackbox ICMP probe sent through the tunnel"),
        "throughput_mbps": _s("ogstun_mbps", D, "ogstun rx+tx bytes per second, in Mbps"),
    },
    "gnb_1": {
        "cpu": _s("host_cpu", S, _HOST),
        "memory": _s("host_mem", S, _HOST),
        "packet_loss": _s("uesimtun_loss", D, "UE tunnel drops over packets (simulated radio)"),
        "throughput_mbps": _s("uesimtun_mbps", D, "uesimtun0 rx+tx bytes per second, in Mbps"),
    },
}
NODE_SLICE = {"upf_1": "eMBB", "gnb_1": "eMBB"}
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
                metrics[name] = _metric(name, scalar(responses.get(src.query_id)), src.quality)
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
        lines = [ln for ln in path.read_text(encoding="utf-8-sig").splitlines() if ln.strip()]
        header = json.loads(lines[0])
        if header.get("type") != "header" or header.get("format") != FORMAT_VERSION:
            raise ValueError("first line is not a version 1 header")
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


def vector(value: float | None, ts: float) -> dict[str, Any]:
    """A Prometheus instant-query response holding one value (empty result when None)."""
    result = [] if value is None else [{"metric": {}, "value": [ts, repr(float(value))]}]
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
                "responses": client.collect(),
            }
            fh.write(json.dumps(row) + "\n")
            fh.flush()
            written += 1
            if i < n - 1:
                sleep(interval_s)
    return written


PLACEHOLDER_NOTE = (
    "PLACEHOLDER: generated by scripts/make_placeholder_session.py in the real file format. "
    "Not captured from Open5GS. Replace it with scripts/capture_open5gs.py output."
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
            vals: dict[str, float | None] = {
                "host_cpu": 0.22 + 0.06 * wave + 0.45 * stress,
                "host_mem": 0.41 + 0.02 * wave + 0.10 * stress,
                "ogstun_mbps": 18 + 6 * wave + 30 * stress,
                "ogstun_loss": 0.002 + 0.001 * wave + 0.06 * stress,
                "uesimtun_mbps": 17 + 6 * wave + 28 * stress,
                "uesimtun_loss": 0.002 + 0.001 * wave + 0.05 * stress,
                "probe_latency_ms": 11 + 2 * wave + 40 * stress,
                "amf_registered_ues": 1,
                "smf_pdu_sessions": 1,
                "upf_sessions": 1,
            }
            ts = t0 + i * DEFAULT_INTERVAL_S
            row = {
                "type": "sample",
                "t": datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z"),
                "responses": {q: vector(v, ts) for q, v in vals.items()},
            }
            fh.write(json.dumps(row) + "\n")
    return samples
