"""What each real fault runs in the lab. Standard library only.

The lab agent (inside WSL) and the backend (on Windows) both import this file, so the text the
Dashboard shows under "What will run in the lab" is built from the same parameters the agent runs.
"""

FAULT_TYPES = ("congestion", "cpu_overload", "packet_loss", "latency_spike", "vnf_degradation")
KINDS = ("gnb", "router", "upf", "app")
NODES = tuple(f"{kind}_{n}" for n in (1, 2, 3) for kind in KINDS)
SLICES = {1: "eMBB", 2: "URLLC", 3: "mMTC"}

# configured capacity of every data link of a slice, Mbit/s (also the simulated radio capacity)
CAPACITY_MBIT = {1: 100.0, 2: 40.0, 3: 12.0}
CPU_QUOTA_CORES = {"gnb": 1.0, "router": 0.25, "upf": 0.5, "app": 0.5}
MIN_DURATION_S, MAX_DURATION_S = 10.0, 900.0


def slice_no(node_id: str) -> int:
    return int(node_id.rsplit("_", 1)[1])


def node_kind(node_id: str) -> str:
    return node_id.rsplit("_", 1)[0]


def validate(fault_type: str, node_id: str, severity: float, duration_s: float) -> None:
    """Raise ValueError for anything outside the allow-lists."""
    if fault_type not in FAULT_TYPES:
        raise ValueError(f"unknown fault type {fault_type!r}")
    if node_id not in NODES:
        raise ValueError(f"unknown node {node_id!r}")
    if not 0.05 <= float(severity) <= 1.0:
        raise ValueError("severity must be between 0.05 and 1")
    if not MIN_DURATION_S <= float(duration_s) <= MAX_DURATION_S:
        raise ValueError(f"duration must be {MIN_DURATION_S:g} to {MAX_DURATION_S:g} s")


def parameters(fault_type: str, node_id: str, severity: float) -> dict[str, float]:
    """The numbers behind one fault: what the agent applies for this severity."""
    s = float(severity)
    cap = CAPACITY_MBIT[slice_no(node_id)]
    if fault_type == "congestion":
        # rate limit between 45 % and 20 % of capacity, plus a TCP flood from the slice's UE
        return {"rate_mbit": round(cap * (0.45 - 0.25 * s), 2), "flood_streams": 4}
    if fault_type == "packet_loss":
        return {"loss_pct": round(3 + 17 * s, 1)}
    if fault_type == "latency_spike":
        return {"delay_ms": round(15 + 85 * s)}
    if fault_type == "cpu_overload":
        return {"stress_workers": 2, "stress_load_pct": round(55 + 45 * s)}
    # vnf_degradation: the function is stopped for part of every 200 ms cycle
    return {"frozen_pct": round(35 + 50 * s), "cycle_ms": 200}


def describe(fault_type: str, node_id: str, severity: float) -> str:
    """One line for the UI: the commands this fault runs."""
    p = parameters(fault_type, node_id, severity)
    n = slice_no(node_id)
    kind = node_kind(node_id)
    where = f"{node_id}'s data interfaces"
    if fault_type == "congestion":
        return f"iperf3 flood from UE {n} + tc rate limit {p['rate_mbit']:g} mbit on {where}"
    if fault_type == "packet_loss":
        return f"tc netem loss {p['loss_pct']:g}% on {where}"
    if fault_type == "latency_spike":
        return f"tc netem delay {p['delay_ms']:g} ms on {where}"
    if fault_type == "cpu_overload":
        return (
            f"stress-ng --cpu {p['stress_workers']:g} --cpu-load {p['stress_load_pct']:g} "
            f"inside {node_id}'s cgroup ({CPU_QUOTA_CORES[kind]:g} CPU quota)"
        )
    if kind == "router":
        share = p["frozen_pct"]
        return f"duty-cycle throttling: {where} drop to 2 mbit for {share:g}% of every second"
    return (
        f"duty-cycle throttling: {node_id}'s processes frozen {p['frozen_pct']:g}% of every "
        f"{p['cycle_ms']:g} ms"
    )


def scenario_id(fault_type: str, node_id: str, number: int) -> str:
    return f"SCN-lab_{fault_type}_{node_id}-{number:03d}"
