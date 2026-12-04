"""Replay a scenario file through the HTTP API and compare the outcome with its expected output.

Works with any client that has `.get(path)` and `.post(path, json=...)` returning objects with
`.json()` (httpx.Client against a running server, or FastAPI's TestClient in tests). Replay is
simulation only: it injects faults with `/api/sim/inject` and advances time with `/api/sim/step`.
"""

from dataclasses import dataclass, field
from typing import Any

from .sim.scenarios import Scenario

WARM_STEPS = 45  # one 12-step window plus the quiet baseline
MAX_STEPS = 60


@dataclass
class DemoResult:
    scenario: str
    incident: dict[str, Any] | None
    decisions: list[dict[str, Any]] = field(default_factory=list)
    mismatches: list[str] = field(default_factory=list)
    steps: int = 0

    @property
    def ok(self) -> bool:
        return self.incident is not None and not self.mismatches


def _blast_radius(incident: dict[str, Any]) -> int | None:
    for c in (incident.get("safety_result") or {}).get("checks", []):
        if c["name"] == "Blast radius":
            return c["value"]
    return None


def compare(expected: dict[str, Any], incident: dict[str, Any]) -> list[str]:
    """Differences between a scenario's `expected` block and the diagnosed incident."""
    diag, gate = incident.get("diagnosis") or {}, incident.get("safety_result") or {}
    top = ((incident.get("localisation") or {}).get("ranked") or [{}])[0].get("node_id")
    actual = {
        "root_cause_node": top,
        "fault_type": diag.get("fault_type"),
        "action": diag.get("recommended_action"),
        "decision": gate.get("decision"),
        "failed_checks": gate.get("failed_checks"),
        "blast_radius": _blast_radius(incident),
        "diagnosis_label": diag.get("provider_label"),
    }
    out = [
        f"{key}: expected {want!r}, got {actual[key]!r}"
        for key, want in expected.items()
        if key in actual and actual[key] != want
    ]
    needle = expected.get("reason_contains")
    if needle and needle not in (gate.get("summary") or ""):
        out.append(f"reason_contains: {needle!r} not in {gate.get('summary')!r}")
    return out


def run_demo(client: Any, scenario: Scenario, *, warm: bool | None = None) -> DemoResult:
    """Replay with the offline rules, then restore the reasoner that was selected.

    The expected outcomes are those of the rules, and stepped simulated time runs far ahead of a
    local model that needs tens of seconds to answer.
    """
    selected = client.get("/api/llm").json().get("selected", "offline")
    if selected == "offline":
        return _replay(client, scenario, warm)
    client.post("/api/llm/select", json={"provider": "offline"})
    try:
        return _replay(client, scenario, warm)
    finally:
        client.post("/api/llm/select", json={"provider": selected})


def _replay(client: Any, scenario: Scenario, warm: bool | None) -> DemoResult:
    steps = 0

    def step(n: int) -> None:
        nonlocal steps
        client.post("/api/sim/step", json={"steps": n})
        steps += n

    state = client.get("/api/state").json()
    if warm is None:
        warm = state["engine"]["warming_up"]
    if warm:
        step(WARM_STEPS)
    # A new alert near a still-open incident would join it, so start from a settled network.
    client.post("/api/sim/clear")
    for _ in range(MAX_STEPS):
        live = [
            i
            for i in client.get("/api/incidents").json()["incidents"]
            if i["status"] not in ("resolved", "closed")
        ]
        if not live:
            break
        step(1)
    known = {i["id"] for i in client.get("/api/incidents").json()["incidents"]}
    for f in scenario.faults:
        body = {
            "fault_type": f.fault_type.value,
            "node_id": f.node_id,
            "severity": f.severity,
            "duration_s": max(10.0, f.duration_ticks * 5.0),
            "downstream_gain": f.downstream_gain,
        }
        r = client.post("/api/sim/inject", json=body)
        if r.status_code != 200:
            return DemoResult(
                scenario.name, None, mismatches=[f"inject failed: {r.text}"], steps=steps
            )
    incident = None
    for _ in range(MAX_STEPS):
        step(1)
        fresh = [
            i
            for i in client.get("/api/incidents").json()["incidents"]
            if i["id"] not in known and i.get("safety_result")
        ]
        if fresh:
            incident = sorted(fresh, key=lambda i: i["id"])[0]
            break
    if incident is None:
        return DemoResult(
            scenario.name, None, mismatches=["no diagnosed incident appeared"], steps=steps
        )
    decisions = client.get(f"/api/audit/decisions?incident={incident['id']}").json()["decisions"]
    mismatches = compare(scenario.expected, incident)
    if not decisions:
        mismatches.append("no audit record stored for the incident")
    return DemoResult(scenario.name, incident, decisions, mismatches, steps)
