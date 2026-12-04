"""Safety gate (T10): one result per constraint, any failure means escalate to a human.

All thresholds come from `config/safety.yaml`. The gate reads facts; it never executes anything.
Blast radius is computed from the topology for the chosen action and node, so a fault on the shared
router fabric is escalated because the action really would touch many nodes, not because of a flag.
"""

from ..config_loader import SafetyConfig
from ..schemas.diagnosis import Diagnosis
from ..schemas.enums import ActionName, RiskClass, SafetyDecision
from ..schemas.safety import SafetyCheck, SafetyResult
from .actions import ActionCatalogue

RISK_ORDER = {RiskClass.LOW: 0, RiskClass.MEDIUM: 1, RiskClass.HIGH: 2}
EPS = 1e-9  # a value exactly at its limit passes; this only absorbs float rounding


class SafetyGate:
    def __init__(self, cfg: SafetyConfig, catalogue: ActionCatalogue) -> None:
        self.cfg = cfg
        self.catalogue = catalogue

    def evaluate(
        self,
        diagnosis: Diagnosis,
        *,
        node_id: str | None = None,
        interval_width: float | None = None,
    ) -> SafetyResult:
        cfg, cat = self.cfg, self.catalogue
        action: ActionName = diagnosis.recommended_action
        node = node_id or diagnosis.affected_node
        spec = cat.spec(action)
        checks: list[SafetyCheck] = []

        ok = diagnosis.confidence + EPS >= cfg.min_confidence
        checks.append(
            SafetyCheck(
                name="Confidence",
                value=round(diagnosis.confidence, 3),
                limit=f"≥ {cfg.min_confidence:.2f}",
                passed=ok,
                reason=(
                    f"Confidence {diagnosis.confidence:.2f} is at or above {cfg.min_confidence:.2f}"
                    if ok
                    else f"Confidence {diagnosis.confidence:.2f} is below {cfg.min_confidence:.2f}"
                ),
            )
        )

        # The risk used is the worse of the catalogue's and the provider's claim, so a provider can
        # never lower the risk of an action.
        risk = max(spec.risk, diagnosis.risk_classification, key=RISK_ORDER.__getitem__)
        ok = RISK_ORDER[risk] <= RISK_ORDER[cfg.required_risk]
        checks.append(
            SafetyCheck(
                name="Risk class",
                value=risk.value,
                limit=cfg.required_risk.value,
                passed=ok,
                reason=(
                    f"Action risk is {risk.value}"
                    if ok
                    else f"Action risk {risk.value} is above the allowed {cfg.required_risk.value}"
                ),
            )
        )

        radius = cat.blast_radius(action, node)
        ok = radius <= cfg.max_blast_radius
        reach = ", ".join(cat.affected_nodes(action, node))
        checks.append(
            SafetyCheck(
                name="Blast radius",
                value=radius,
                limit=f"≤ {cfg.max_blast_radius}",
                passed=ok,
                reason=(
                    f"Affects {radius} components ({reach})"
                    if ok
                    else f"Blast radius {radius} exceeds {cfg.max_blast_radius}: the action would touch {reach}"
                ),
            )
        )

        ok = spec.downtime_s <= cfg.max_downtime_s + EPS
        checks.append(
            SafetyCheck(
                name="Downtime",
                value=f"{spec.downtime_s:g} s",
                limit=f"≤ {cfg.max_downtime_s:g} s",
                passed=ok,
                reason=(
                    f"Estimated downtime {spec.downtime_s:g} s is within the limit"
                    if ok
                    else f"Estimated downtime {spec.downtime_s:g} s exceeds {cfg.max_downtime_s:g} s"
                ),
            )
        )

        if interval_width is None:
            ok = cfg.on_missing_interval == "skip"
            checks.append(
                SafetyCheck(
                    name="Uncertainty",
                    value="unavailable",
                    limit=f"≤ {cfg.max_interval_width:.2f}",
                    passed=ok,
                    reason=(
                        "Calibration unavailable, so the interval width was not evaluated"
                        if ok
                        else "Calibration unavailable and policy requires an interval"
                    ),
                )
            )
        else:
            ok = interval_width <= cfg.max_interval_width + EPS
            checks.append(
                SafetyCheck(
                    name="Uncertainty",
                    value=round(interval_width, 3),
                    limit=f"≤ {cfg.max_interval_width:.2f}",
                    passed=ok,
                    reason=(
                        "Interval width is within the limit"
                        if ok
                        else f"Interval width {interval_width:.2f} exceeds {cfg.max_interval_width:.2f}"
                    ),
                )
            )

        valid = cat.valid_for(action, diagnosis.fault_type)
        trusted = diagnosis.validation_passed
        ok = (valid or not cfg.require_action_valid_for_fault) and trusted
        if ok:
            reason = "Action is valid for this fault"
        elif not trusted:
            reason = "Provider output failed validation, so the action is not trusted"
        else:
            fault = diagnosis.fault_type.value if diagnosis.fault_type else "an unknown fault"
            reason = f"{action.value} is not an approved response to {fault}"
        checks.append(
            SafetyCheck(
                name="Action valid",
                value="yes" if ok else "no",
                limit="yes",
                passed=ok,
                reason=reason,
            )
        )

        broken = [c for c in checks if not c.passed]
        failed = [c.name for c in broken]
        decision = SafetyDecision.ESCALATED if failed else SafetyDecision.PERMITTED
        if failed:
            summary = f"{broken[0].reason}. Escalated to human review."
            if len(broken) > 1:
                summary += f" Also failed: {', '.join(failed[1:])}. "
                summary += " ".join(f"{c.reason}." for c in broken[1:])
        else:
            summary = f"All {len(checks)} checks passed"
        return SafetyResult(
            incident_id=diagnosis.incident_id,
            action=action,
            decision=decision,
            checks=checks,
            failed_checks=failed,
            summary=summary,
        )
