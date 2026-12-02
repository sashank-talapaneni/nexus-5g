"""Action simulator (T44): estimated before and after metrics from explicit assumptions.

Everything it returns is a simulation, enforced by `ActionSimulation.simulated: Literal[True]`. It does
arithmetic on the metrics it is given and has no handle on anything real.
"""

from ..schemas.enums import ActionName
from ..schemas.safety import ActionSimulation
from ..schemas.telemetry import FRACTION_METRICS
from .actions import ActionCatalogue


def simulate_action(
    catalogue: ActionCatalogue,
    incident_id: str,
    action: ActionName,
    before: dict[str, float | None],
) -> ActionSimulation:
    spec = catalogue.spec(action)
    out_before: dict[str, float | None] = {}
    out_after: dict[str, float | None] = {}
    for metric, rule in spec.effects.items():
        value = before.get(metric)
        out_before[metric] = None if value is None else round(value, 4)
        if value is None:
            out_after[metric] = None  # missing stays missing, never invented (T6)
            continue
        new = value * rule.k if rule.op == "mul" else value + rule.k
        new = max(0.0, new)
        if metric in FRACTION_METRICS:
            new = min(1.0, new)
        out_after[metric] = round(new, 4)
    assumptions = [
        *spec.assumptions,
        "Simulated estimate from fixed effect factors in config/effects.yaml, not a prediction of a real network.",
    ]
    return ActionSimulation(
        incident_id=incident_id,
        action=action,
        before=out_before,
        after=out_after,
        assumptions=assumptions,
        risk=spec.risk,
    )
