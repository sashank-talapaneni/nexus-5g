import pytest
from pydantic import ValidationError

from app.schemas import (
    ActionName,
    ActionSimulation,
    Diagnosis,
    FaultType,
    Incident,
    Mechanism,
    Prediction,
    RiskClass,
    TelemetryFrame,
)
from tests.conftest import metric, valid_frame


def test_valid_frame_parses_and_is_utc() -> None:
    f = TelemetryFrame.model_validate(valid_frame())
    assert f.timestamp.utcoffset().total_seconds() == 0
    assert f.fault_label is None


def test_wrong_units_rejected() -> None:
    frame = valid_frame()
    frame["metrics"]["cpu"] = metric(82.0)  # percent instead of fraction (T5)
    with pytest.raises(ValidationError, match="fraction"):
        TelemetryFrame.model_validate(frame)


def test_negative_latency_rejected() -> None:
    frame = valid_frame()
    frame["metrics"]["latency_ms"] = metric(-1.0)
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(frame)


def test_null_metric_with_unavailable_quality_ok() -> None:
    frame = valid_frame()
    frame["metrics"]["memory"] = {"value": None, "quality": "unavailable"}
    f = TelemetryFrame.model_validate(frame)
    assert f.metrics.memory.value is None


def test_null_metric_with_measured_quality_rejected() -> None:
    frame = valid_frame()
    frame["metrics"]["memory"] = {"value": None, "quality": "measured"}
    with pytest.raises(ValidationError, match="unavailable"):
        TelemetryFrame.model_validate(frame)


def test_value_with_unavailable_quality_rejected() -> None:
    frame = valid_frame()
    frame["metrics"]["memory"] = {"value": 0.5, "quality": "unavailable"}
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(frame)


def test_naive_timestamp_rejected() -> None:
    with pytest.raises(ValidationError, match="UTC"):
        TelemetryFrame.model_validate(valid_frame(timestamp="2026-01-01T00:00:00"))


def test_bad_node_id_and_type_mismatch_rejected() -> None:
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(valid_frame(node_id="UPF-1"))
    with pytest.raises(ValidationError, match="node_type"):
        TelemetryFrame.model_validate(valid_frame(node_type="gnb"))


def test_unknown_source_and_extra_fields_rejected() -> None:
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(valid_frame(source="made_up"))
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(valid_frame(surprise=1))


def test_ground_truth_fields_optional_and_checked() -> None:
    f = TelemetryFrame.model_validate(
        valid_frame(fault_label=True, fault_type="upf_congestion", scenario_id="SCN-upf-42")
    )
    assert f.fault_type == FaultType.UPF_CONGESTION
    with pytest.raises(ValidationError):
        TelemetryFrame.model_validate(valid_frame(fault_label=False, fault_type="upf_congestion"))


def test_enum_catalogues() -> None:
    assert len(FaultType) == 5
    assert {a.value for a in ActionName} == {
        "reroute_slice",
        "scale_capacity",
        "alternate_path",
        "migrate_workload",
        "low_latency_route",
    }
    assert {r.value for r in RiskClass} == {"low", "medium", "high"}
    assert {m.value for m in Mechanism} == {"temporal_gru", "mlp_checkpoint", "heuristic_fallback"}


def test_prediction_requires_mechanism_and_optional_interval() -> None:
    base = {
        "node_id": "upf_1",
        "slice_id": "eMBB",
        "timestamp": "2026-01-01T00:00:00Z",
        "score": 0.7,
    }
    with pytest.raises(ValidationError):
        Prediction.model_validate(base)
    p = Prediction.model_validate({**base, "mechanism": "heuristic_fallback"})
    assert p.interval is None and p.calibration_status == "unavailable"
    with pytest.raises(ValidationError):
        Prediction.model_validate({**base, "score": 1.5, "mechanism": "temporal_gru"})


def test_diagnosis_action_must_be_in_catalogue() -> None:
    d = {
        "incident_id": "INC-001",
        "affected_node": "upf_1",
        "root_cause": "Suspected UPF congestion",
        "supporting_evidence": ["Latency increased"],
        "recommended_action": "reroute_slice",
        "risk_classification": "medium",
        "requires_human_review": True,
        "provider": "offline",
        "confidence": 0.6,
    }
    ok = Diagnosis.model_validate(d)
    assert ok.confidence_label == "confidence, not calibrated"
    with pytest.raises(ValidationError):
        Diagnosis.model_validate({**d, "recommended_action": "reboot_everything"})
    with pytest.raises(ValidationError, match="INC-"):
        Diagnosis.model_validate({**d, "incident_id": "INC-1x"})


def test_simulation_flag_cannot_be_false() -> None:
    base = {
        "incident_id": "INC-001",
        "action": "reroute_slice",
        "before": {"latency_ms": 80.0},
        "after": {"latency_ms": 30.0},
        "assumptions": ["synthetic model"],
        "risk": "low",
    }
    assert ActionSimulation.model_validate(base).simulated is True
    with pytest.raises(ValidationError):
        ActionSimulation.model_validate({**base, "simulated": False})


def test_incident_minimal() -> None:
    i = Incident.model_validate(
        {
            "id": "INC-001",
            "status": "open",
            "title": "UPF congestion",
            "opened_at": "2026-01-01T00:00:00Z",
            "node_id": "upf_1",
            "slice_id": "eMBB",
            "source": "simulation",
        }
    )
    assert i.diagnosis is None and i.audit == []
