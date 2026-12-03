"""Provenance trace for one incident: where each result came from, step by step (roadmap 10).

Built from what the incident, the model and the explanation already hold. A step with no data
says so instead of being filled in.
"""

from .detect.windows import FEATURES
from .schemas.causal import CausalGraphResponse
from .schemas.common import utcnow
from .schemas.enums import CalibrationStatus, DataSource
from .schemas.explain import Explanation
from .schemas.incident import Incident
from .schemas.model import ModelInfo
from .schemas.stage5 import CheckpointIdentity, Provenance, ProvenanceStep
from .sim.baseline import METRIC_NAMES

UNITS = {
    "cpu": "fraction",
    "memory": "fraction",
    "packet_loss": "fraction",
    "prb_utilization": "fraction",
    "latency_ms": "ms",
    "throughput_mbps": "Mbps",
}


def build_provenance(
    inc: Incident,
    expl: Explanation,
    model: ModelInfo,
    source_label: str,
    causal: CausalGraphResponse | None = None,
) -> Provenance:
    pred = inc.prediction
    window = pred.window if pred else None
    quality = {m.metric: m.quality for m in expl.metric_changes}

    src = expl.source
    real = src in (DataSource.OPEN5GS_LIVE, DataSource.OPEN5GS_RECORDED)
    tele = ProvenanceStep(
        key="telemetry",
        title="Telemetry",
        summary=source_label,
        details=[
            f"Source id: {src.value}",
            "Real 5G core metrics" if real else "Not live 5G telemetry",
            f"Incident opened {inc.opened_at.isoformat()}",
            f"Alerts: {len(inc.alerts)}",
        ],
    )
    norm = ProvenanceStep(
        key="normalised",
        title="Normalised metrics",
        summary="6 metrics, canonical units",
        details=[
            f"{m}: {UNITS[m]}" + (f", {quality[m]}" if m in quality else "") for m in METRIC_NAMES
        ]
        + ["A missing metric stays null with quality unavailable; nothing is imputed."],
    )
    steps_len = window.length if window else (model.window_length or 12)
    inp_details = [
        f"Window of {steps_len} steps",
        "Features: " + ", ".join(FEATURES),
        "Input: baseline-relative z, standardised values and a missing-value mask",
    ]
    if window:
        inp_details.append(f"Window {window.start.isoformat()} to {window.end.isoformat()}")
    inp = ProvenanceStep(
        key="model_input",
        title="Model input",
        summary=f"{steps_len} steps x {len(FEATURES)} features",
        details=inp_details,
        available=window is not None or model.loaded,
    )
    mech = expl.mechanism or (pred.mechanism if pred else None)
    mech_details = [f"Model id: {expl.model_id}"] if expl.model_id else []
    if not model.loaded and model.fallback_reason:
        mech_details.append(f"Fallback reason: {model.fallback_reason}")
    if expl.risk is not None:
        mech_details.append(f"Score {expl.risk:.3f}")
    mech_step = ProvenanceStep(
        key="mechanism",
        title="Scoring mechanism",
        summary=mech.value if mech else "not scored",
        details=mech_details,
        available=mech is not None,
    )
    if expl.interval is not None and expl.calibration_status != CalibrationStatus.UNAVAILABLE:
        iv = expl.interval
        cal_summary = f"{expl.calibration_status.value}: [{iv.lower:.3f}, {iv.upper:.3f}]"
        cal_details = [
            f"Target coverage {iv.target_coverage:.0%}",
            f"Calibration windows: {model.calibration.calibration_windows}",
        ]
        if model.calibration.measured_coverage is not None:
            cal_details.append(
                f"Measured coverage {model.calibration.measured_coverage:.1%} on a held-out "
                "simulator split"
            )
        cal_ok = True
    else:
        cal_summary = "Calibration unavailable"
        cal_details = [expl.calibration_note or "No calibrated interval for this score"]
        cal_ok = False
    cal = ProvenanceStep(
        key="calibration",
        title="Calibration",
        summary=cal_summary,
        details=cal_details,
        available=cal_ok,
    )
    dx = inc.diagnosis
    ev_details: list[str] = []
    n_ev = 0
    if dx is not None:
        n_ev = len(dx.supporting_evidence)
        ev_details.append(f"Diagnosis by: {dx.provider_label or dx.provider.value}")
        if dx.fallback_reason:
            ev_details.append(f"Model fallback: {dx.fallback_reason}")
        if dx.retrieved_context is not None:
            rc = dx.retrieved_context
            ev_details.append(
                f"GraphRAG: {len(rc.incidents)} of {rc.graph_incidents} historical incidents, "
                f"{len(rc.neighbourhood)} topology neighbours"
            )
        ev_details += [e.split("|")[0] for e in dx.supporting_evidence[:5]]
    ev_details.append(
        f"{len(expl.relevant_edges)} NOTEARS edges among them: plausible, not proven causal"
    )
    if causal is not None and causal.available and causal.method is not None:
        m = causal.method
        ev_details.append(
            f"Metric graph: linear NOTEARS on {m.data}, L1 {m.lambda1}, threshold {m.threshold}, "
            f"{m.bootstraps} bootstraps, seed {m.seed}"
        )
    evidence = ProvenanceStep(
        key="evidence",
        title="Diagnosis evidence",
        summary=f"{len(expl.abnormal_metrics)} abnormal metrics, {n_ev} evidence lines",
        details=ev_details,
        available=dx is not None,
    )
    sr = inc.safety_result
    if sr is not None:
        failed = ", ".join(sr.failed_checks) if sr.failed_checks else "none"
        safety = ProvenanceStep(
            key="safety",
            title="Safety decision",
            summary=f"{sr.decision.value}: {sr.action.value}",
            details=[sr.summary, f"Failed checks: {failed}"]
            + [
                f"{c.name}: {'pass' if c.passed else 'fail'} ({c.value} vs {c.limit})"
                for c in sr.checks
            ],
        )
    else:
        safety = ProvenanceStep(
            key="safety",
            title="Safety decision",
            summary="Not decided yet",
            details=["The safety gate runs after diagnosis."],
            available=False,
        )
    steps = [tele, norm, inp, mech_step, cal, evidence, safety]
    return Provenance(
        incident_id=inc.id,
        node_id=expl.node_id,
        generated_at=utcnow(),
        source=src,
        source_label=source_label,
        steps=steps,
        checkpoint=CheckpointIdentity(
            loaded=model.loaded,
            model_id=model.model_id,
            sha256=model.checkpoint_sha256,
            architecture=model.architecture,
            trained_on=model.trained_on,
            feature_order=model.feature_order,
            note=None if model.loaded else (model.fallback_reason or "No checkpoint in use"),
        ),
        mechanism=mech,
        calibration_status=expl.calibration_status,
        attention_disclaimer=(
            expl.attention.disclaimer
            if expl.attention
            else "Attention is shown only when the GRU scores the node; it is not an explanation."
        ),
        complete=all(s.available for s in steps),
    )
