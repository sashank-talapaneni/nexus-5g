"""A diagnosis context with chosen metric deviations, for rule tests."""

from app.diagnosis.context import DiagnosisContext
from app.schemas.diagnosis import MetricChange
from app.schemas.enums import NodeType
from app.schemas.graph import GraphContext

METRICS = ("cpu", "memory", "latency_ms", "packet_loss", "throughput_mbps", "prb_utilization")


def context_with_z(z: dict[str, float]) -> DiagnosisContext:
    return DiagnosisContext(
        incident_id="INC-001",
        node_id="upf_1",
        detected_node="upf_1",
        node_type=NodeType.UPF,
        slice_id="eMBB",
        mechanism=None,
        risk_score=0.9,
        localisation_score=0.8,
        localisation_evidence=[],
        alert_message="",
        abnormal=[
            MetricChange(metric=m, baseline=1.0, current=1.0, change_pct=0.0, z=z.get(m, 0.0))
            for m in METRICS
        ],
        graph=GraphContext(node_id="upf_1", neighbours=[], affected_slices=["eMBB"]),
    )
