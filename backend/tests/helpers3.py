"""Builders for the Stage 3 tests."""

from app.config_loader import load_effects, load_safety
from app.diagnosis.actions import ActionCatalogue
from app.diagnosis.context import DiagnosisContext, build_context
from app.diagnosis.kb import KnowledgeBase
from app.diagnosis.providers import OfflineProvider
from app.diagnosis.safety import SafetyGate
from app.schemas.diagnosis import Diagnosis
from app.schemas.enums import ActionName, DiagnosisProvider, FaultType, RiskClass
from tests.helpers import GRAPH, inject, run_ticks, warm

CATALOGUE = ActionCatalogue(load_effects(), GRAPH)
KB = KnowledgeBase()
OFFLINE = OfflineProvider(CATALOGUE)


def gate(**overrides) -> SafetyGate:
    cfg = load_safety().model_copy(update=overrides)
    return SafetyGate(cfg, CATALOGUE)


def context_for(kind: str, node: str, severity: float = 0.8, ticks: int = 8) -> DiagnosisContext:
    """Warm a simulation, inject one fault, and build the diagnosis context for its incident."""
    sim, engine = warm(42, 40)
    inject(sim, kind, node, severity, 60)
    run_ticks(sim, engine, ticks)
    inc = sorted(engine.incidents.incidents.values(), key=lambda i: i.id)[0]
    return build_context(inc, engine, KB)


def diag(
    action: ActionName = ActionName.SCALE_CAPACITY,
    *,
    node: str = "upf_1",
    fault: FaultType | None = FaultType.CONGESTION,
    confidence: float = 0.9,
    risk: RiskClass = RiskClass.LOW,
    validated: bool = True,
) -> Diagnosis:
    return Diagnosis(
        incident_id="INC-001",
        affected_node=node,
        root_cause=f"test fault at {node}",
        recommended_action=action,
        risk_classification=risk,
        requires_human_review=False,
        provider=DiagnosisProvider.OFFLINE,
        confidence=confidence,
        validation_passed=validated,
        fault_type=fault,
    )
