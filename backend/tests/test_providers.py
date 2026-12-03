"""Diagnosis providers: offline rules, strict output validation, safe fallback (T8, T19)."""

import pytest

from app.diagnosis.providers import ProviderOutput, classify, resolve_diagnosis
from app.schemas.enums import ActionName, DiagnosisProvider, FaultType
from tests.helpers3 import CATALOGUE, OFFLINE, context_for

CASES = [
    ("congestion", "upf_1", FaultType.CONGESTION, ActionName.SCALE_CAPACITY),
    ("congestion", "router_1", FaultType.CONGESTION, ActionName.ALTERNATE_PATH),
    ("cpu_overload", "app_2", FaultType.CPU_OVERLOAD, ActionName.SCALE_CAPACITY),
    ("vnf_degradation", "upf_2", FaultType.VNF_DEGRADATION, ActionName.MIGRATE_WORKLOAD),
    ("packet_loss", "router_2", FaultType.PACKET_LOSS, ActionName.ALTERNATE_PATH),
    ("latency_spike", "gnb_2", FaultType.LATENCY_SPIKE, ActionName.LOW_LATENCY_ROUTE),
]


@pytest.fixture(scope="module")
def ctx_upf():
    return context_for("congestion", "upf_1")


@pytest.mark.parametrize(("kind", "node", "fault", "action"), CASES)
def test_offline_diagnosis_names_the_injected_fault_and_a_catalogue_action(
    kind, node, fault, action
):
    ctx = context_for(kind, node)
    assert ctx.node_id == node
    assert classify(ctx).fault == fault
    d = resolve_diagnosis(ctx, OFFLINE, OFFLINE)
    assert d.fault_type == fault and d.recommended_action == action
    assert d.provider == DiagnosisProvider.OFFLINE and d.provider_label == "Offline rules"
    assert d.validation_passed and not d.requires_human_review
    assert d.confidence_label == "confidence, not calibrated" and 0 <= d.confidence <= 1
    assert d.recommended_action in set(ActionName)
    assert CATALOGUE.valid_for(d.recommended_action, d.fault_type)


MILD = [c for c in CASES if c[1] != "router_1"]


@pytest.mark.parametrize(("kind", "node", "fault", "action"), MILD)
def test_mild_faults_are_still_named_correctly_once_the_incident_has_settled(
    kind, node, fault, action
):
    """Severity 0.4 gives weak signatures (rule thresholds were set from these development runs)."""
    ctx = context_for(kind, node, severity=0.4, ticks=10)
    assert ctx.node_id == node and classify(ctx).fault == fault


def test_offline_diagnosis_is_deterministic(ctx_upf):
    a = resolve_diagnosis(ctx_upf, OFFLINE, OFFLINE)
    b = resolve_diagnosis(ctx_upf, OFFLINE, OFFLINE)
    assert a.model_dump() == b.model_dump()


def test_evidence_has_sources_and_similar_incidents(ctx_upf):
    d = resolve_diagnosis(ctx_upf, OFFLINE, OFFLINE)
    sources = {e.split("|")[1] for e in d.supporting_evidence}
    assert {"Telemetry", "Localisation", "Incident KB"} <= sources
    assert len(d.similar_incidents) == 3
    assert any(m.metric == "prb_utilization" and (m.z or 0) > 4 for m in d.abnormal_metrics)


def test_graph_context_is_compact_and_has_relationships(ctx_upf):
    g = ctx_upf.graph
    assert g.node_id == "upf_1" and len(g.neighbours) <= 8
    assert {"router_1", "app_1"} <= {n.node_id for n in g.neighbours}
    assert g.metric_relationships
    assert all(r.note == "plausible relationship" for r in g.metric_relationships)


class Fake:
    kind = DiagnosisProvider.LLM
    label = "LLM"

    def __init__(self, raw=None, exc=None):
        self.raw, self.exc = raw, exc

    def diagnose(self, ctx):
        if self.exc:
            raise self.exc
        return self.raw


def good(**over):
    out = {
        "root_cause": "UPF congestion at upf_1",
        "supporting_evidence": ["PRB utilization high|Telemetry"],
        "recommended_action": "scale_capacity",
        "risk_classification": "low",
        "requires_human_review": False,
        "confidence": 0.8,
        "fault_type": "congestion",
    }
    out.update(over)
    return out


def test_valid_llm_output_is_accepted_and_labelled_llm(ctx_upf):
    d = resolve_diagnosis(ctx_upf, Fake(good()), OFFLINE)
    assert d.provider == DiagnosisProvider.LLM and d.provider_label == "LLM"
    assert d.validation_passed and d.confidence == 0.8
    assert d.confidence_label == "confidence, not calibrated"


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "not json at all",
        ["a", "list"],
        {},
        {k: v for k, v in good().items() if k != "recommended_action"},
        good(recommended_action="delete_all_routes"),
        good(recommended_action="restart_open5gs"),
        good(recommended_action=None),
        good(confidence=1.7),
        good(confidence=-0.1),
        good(confidence="very sure"),
        good(risk_classification="harmless"),
        good(requires_human_review="maybe"),
        good(root_cause=""),
        good(supporting_evidence="a string, not a list"),
        good(extra_field="rm -rf /"),
    ],
)
def test_malformed_provider_output_falls_back_to_offline_with_human_review(ctx_upf, raw):
    d = resolve_diagnosis(ctx_upf, Fake(raw), OFFLINE)
    assert d.provider == DiagnosisProvider.OFFLINE and d.provider_label == "Offline rules"
    assert d.requires_human_review is True and d.validation_passed is False
    assert d.recommended_action in set(ActionName)
    assert any(n.startswith("fail:") for n in d.validation_notes)
    assert d.root_cause.startswith("UPF congestion")  # the offline diagnosis, not the model's


def test_provider_exception_falls_back_safely(ctx_upf):
    d = resolve_diagnosis(ctx_upf, Fake(exc=TimeoutError("network down")), OFFLINE)
    assert d.provider == DiagnosisProvider.OFFLINE and d.requires_human_review
    assert "provider raised TimeoutError" in d.validation_notes[0]


def test_provider_output_model_rejects_unknown_fields():
    with pytest.raises(ValueError):
        ProviderOutput.model_validate(good(shell="rm -rf /"))


def test_no_signature_means_review_requested():
    ctx = context_for("latency_spike", "gnb_2")
    for m in ctx.abnormal:  # emulate "no clear metric signature"
        m.z = 0.0
    out = OFFLINE.diagnose(ctx)
    assert out["requires_human_review"] is True


def test_answer_that_contradicts_the_telemetry_fails_validation_and_goes_to_review(ctx_upf):
    # the metrics show congestion; a well-formed answer claiming CPU overload must not pass
    d = resolve_diagnosis(ctx_upf, Fake(good(fault_type="cpu_overload")), OFFLINE)
    assert d.validation_passed is False and d.requires_human_review is True
    assert d.fault_type == FaultType.CPU_OVERLOAD and d.provider_label == "LLM"
    assert any(n.startswith("fail: Evidence consistent with telemetry") for n in d.validation_notes)
