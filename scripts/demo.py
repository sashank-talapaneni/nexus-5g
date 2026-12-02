"""Replay a scenario against a running backend and check it against the expected output.

Usage (backend must be running, simulation source):
    uv run --project backend python scripts/demo.py demo_a          # UPF congestion, permitted and simulated
    uv run --project backend python scripts/demo.py demo_b          # shared router fault, escalated
    uv run --project backend python scripts/demo.py congestion_upf1 --base http://127.0.0.1:8000

`demo_a` and `demo_b` are aliases for the Demo A and Demo B scenario files. Nothing here touches a
real network: it injects a simulated fault and steps simulated time.

Exit code 0 when the outcome matches the scenario's `expected` block, 1 otherwise.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

import httpx  # noqa: E402

from app.demo import run_demo  # noqa: E402
from app.sim.scenarios import load_by_name  # noqa: E402

ALIASES = {"demo_a": "congestion_upf1", "demo_b": "shared_router_fault"}


def main() -> int:
    # Windows pipes default to cp1252, which cannot print the safety limits ("≥ 0.70").
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("scenario", help="scenario file name (without .json) or demo_a / demo_b")
    ap.add_argument("--base", default="http://127.0.0.1:8000", help="backend URL")
    ap.add_argument("--clear", action="store_true", help="clear injected faults when finished")
    args = ap.parse_args()

    scenario = load_by_name(ALIASES.get(args.scenario, args.scenario))
    print(f"Scenario {scenario.scenario_id}: {scenario.description}")
    with httpx.Client(base_url=args.base, timeout=60) as client:
        try:
            client.get("/api/health").raise_for_status()
        except httpx.HTTPError as exc:
            print(
                f"Backend not reachable at {args.base} ({exc}). Start it with: python scripts/dev.py"
            )
            return 1
        result = run_demo(client, scenario)
        if args.clear:
            client.post("/api/sim/clear")

    inc = result.incident
    if inc is None:
        print("FAIL:", "; ".join(result.mismatches))
        return 1
    gate, diag = inc["safety_result"], inc["diagnosis"]
    print(
        f"{inc['id']} {inc['status']}: {inc['title']}  ({diag['provider_label']}, "
        f"confidence {diag['confidence']:.2f}, not calibrated)"
    )
    print(f"Action {diag['recommended_action']} -> {gate['decision'].upper()}")
    for c in gate["checks"]:
        print(
            f"  {'pass' if c['passed'] else 'FAIL'}  {c['name']:<13} value {c['value']!s:<12} limit {c['limit']!s:<8} {c['reason']}"
        )
    if inc.get("simulation"):
        sim = inc["simulation"]
        print("Simulated outcome (estimate, nothing real changed):")
        for k, before in sim["before"].items():
            print(f"  {k:<16} {before} -> {sim['after'][k]}")
    print(f"Audit records stored: {', '.join(d['id'] for d in result.decisions) or 'none'}")
    if result.mismatches:
        print("MISMATCH with expected output:")
        for m in result.mismatches:
            print("  -", m)
        return 1
    print(f"PASS: matches the expected output ({result.steps} simulated steps)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
