"""Shared enums. These are part of the API contract (T31)."""

from enum import StrEnum


class MetricQuality(StrEnum):
    MEASURED = "measured"
    DERIVED = "derived"
    SUBSTITUTED = "substituted"
    UNAVAILABLE = "unavailable"


class DataSource(StrEnum):
    SIMULATION = "simulation"
    OPEN5GS_LIVE = "open5gs_live"
    OPEN5GS_RECORDED = "open5gs_recorded"
    UPLOAD = "upload"


class NodeType(StrEnum):
    GNB = "gnb"
    ROUTER = "router"
    UPF = "upf"
    APP = "app"


class SliceId(StrEnum):
    EMBB = "eMBB"
    URLLC = "URLLC"
    MMTC = "mMTC"


class FaultType(StrEnum):
    CONGESTION = "congestion"
    CPU_OVERLOAD = "cpu_overload"
    PACKET_LOSS = "packet_loss"
    VNF_DEGRADATION = "vnf_degradation"
    LATENCY_SPIKE = "latency_spike"


class ActionName(StrEnum):
    """The approved action catalogue. The LLM may only choose from these."""

    REROUTE_SLICE = "reroute_slice"
    SCALE_CAPACITY = "scale_capacity"
    ALTERNATE_PATH = "alternate_path"
    MIGRATE_WORKLOAD = "migrate_workload"
    LOW_LATENCY_ROUTE = "low_latency_route"


class RiskClass(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class Mechanism(StrEnum):
    """How a risk score was produced (T7). Shown beside every score."""

    TEMPORAL_GRU = "temporal_gru"
    # Reserved by roadmap 8.4; not implemented and never produced (T104).
    MLP_CHECKPOINT = "mlp_checkpoint"
    HEURISTIC_FALLBACK = "heuristic_fallback"


class CalibrationStatus(StrEnum):
    CALIBRATED = "calibrated"
    UNAVAILABLE = "unavailable"
    STALE = "stale"  # last valid calibration kept because fresh labels were missing


class IncidentStatus(StrEnum):
    OPEN = "open"
    DIAGNOSING = "diagnosing"  # Stage 2 lifecycle (T41)
    RESOLVED = "resolved"
    DIAGNOSED = "diagnosed"
    SIMULATED = "simulated"
    ESCALATED = "escalated"
    CLOSED = "closed"


class AlertSeverity(StrEnum):
    WARNING = "warning"
    FAULT = "fault"


class DiagnosisProvider(StrEnum):
    OFFLINE = "offline"
    LLM = "llm"


class SafetyDecision(StrEnum):
    PERMITTED = "permitted"
    ESCALATED = "escalated"


class AuditEventType(StrEnum):
    ALERT_RAISED = "alert_raised"
    INCIDENT_OPENED = "incident_opened"
    DIAGNOSIS_CREATED = "diagnosis_created"
    SAFETY_EVALUATED = "safety_evaluated"
    ACTION_SIMULATED = "action_simulated"
    ESCALATED_TO_HUMAN = "escalated_to_human"
    INCIDENT_CLOSED = "incident_closed"


class SourceHealth(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    DOWN = "down"
    NOT_CONFIGURED = "not_configured"
