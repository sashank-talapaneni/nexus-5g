"""HTTP client of the lab agent, and its ground truth in the simulator's format."""

from datetime import datetime, timedelta
from typing import Any

import httpx

from ..config_loader import Topology
from ..schemas.common import utcnow
from ..schemas.enums import FaultType
from ..schemas.simulation import GroundTruth, InjectRequest
from ..sim.faults import FaultSpec, propagation


class LabUnavailable(Exception):
    """The lab agent cannot be reached."""


class LabAgent:
    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 20.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(timeout=timeout_s, transport=transport)

    def _request(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            r = self._client.request(
                method, self.base_url + path, headers={"X-Nexus-Lab": "1"}, **kwargs
            )
            body = r.json()
        except (httpx.HTTPError, ValueError) as e:
            raise LabUnavailable(
                f"lab agent at {self.base_url} not answering ({type(e).__name__})"
            ) from e
        if r.status_code == 422:
            raise ValueError(body.get("error", "the lab refused the request"))
        if r.status_code >= 400 or not isinstance(body, dict):
            raise LabUnavailable(f"lab agent returned HTTP {r.status_code}")
        return body

    def status(self, *, timeout_s: float = 15.0) -> dict[str, Any]:
        return self._request("GET", "/status", timeout=timeout_s)

    def inject(self, req: InjectRequest) -> dict[str, Any]:
        body = {
            "fault_type": req.fault_type.value,
            "node_id": req.node_id,
            "severity": req.severity,
            "duration_s": req.duration_s,
        }
        return self._request("POST", "/faults", json=body)["record"]

    def clear(self) -> list[dict[str, Any]]:
        return self._request("POST", "/faults/clear")["cleared"]


def ground_truth_from(
    record: dict[str, Any],
    topology: Topology,
    *,
    injected_at: datetime | None = None,
    interval_s: float = 5.0,
) -> GroundTruth:
    """The agent's fault record as the same `GroundTruth` the simulator writes.

    `injected_at` is taken from this machine's clock so it lines up with the frame timestamps.
    `affected_nodes` is the topological spread expected of the fault, as in the simulator; `seed`
    holds the lab's fault number.
    """
    injected_at = injected_at or utcnow()
    node = next((n for n in topology.nodes if n.id == record["node_id"]), None)
    if node is None:
        raise ValueError(f"unknown node {record['node_id']!r}")
    kind = FaultType(record["fault_type"])
    duration = float(record["duration_s"])
    spec = FaultSpec(
        kind=kind,
        node_id=node.id,
        severity=float(record["severity"]),
        start_tick=0,
        duration_ticks=max(1, round(duration / interval_s)),
    )
    return GroundTruth(
        scenario_id=record["scenario_id"],
        fault_type=kind,
        node_id=node.id,
        slice_id=node.slice_id,
        severity=float(record["severity"]),
        injected_at=injected_at,
        duration_s=duration,
        ends_at=injected_at + timedelta(seconds=duration),
        downstream_gain=1.0,
        seed=int(record["number"]),
        affected_nodes=propagation(topology, spec, interval_s),
    )
