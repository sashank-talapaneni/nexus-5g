"""IntelligenceService: model info, metric graph, per-incident explanations and forecasts.

It reads engine state but never changes it. Anything the model cannot supply (no checkpoint, no
interval, no history) is reported as unavailable with a reason, never invented.
"""

import json
import logging
from datetime import datetime
from pathlib import Path

import numpy as np

from ..causal.graph import cached_causal_graph, relevant, to_relationship
from ..config_loader import ScoringConfig, SlaConfig
from ..detect.alerts import risk_class
from ..detect.engine import DetectionEngine
from ..detect.windows import FEATURES, make_window
from ..schemas.common import utcnow
from ..schemas.diagnosis import MetricChange
from ..schemas.enums import CalibrationStatus, DataSource, Mechanism
from ..schemas.explain import (
    AttentionInfo,
    AttentionStep,
    AuxExplanation,
    AuxFeature,
    Explanation,
    MetricChangeExplained,
)
from ..schemas.forecast import Forecast
from ..schemas.incident import Incident
from ..schemas.model import CalibrationInfo, MetricGraphResponse, ModelInfo
from ..settings import REPO_ROOT
from . import aux_rf
from .artifacts import ModelUnavailable
from .calibration import MIN_CALIBRATION_WINDOWS
from .features import build_input
from .forecast import make_forecast
from .metric_graph import NOTE, PRIOR_EDGES, MetricEdge, load_graph
from .scorer import GruScorer, ModelStatus, predict_proba

log = logging.getLogger("nexus.intelligence")
ABNORMAL_Z = 2.5
ATTENTION_DISCLAIMER = (
    "Attention weights show which time steps the GRU weighted when scoring the latest step. "
    "They are a hint about the model's focus, not an explanation of why a fault happened."
)


class IntelligenceService:
    def __init__(
        self,
        status: ModelStatus,
        scorer: GruScorer | None,
        scoring: ScoringConfig,
        sla: SlaConfig,
        results_dir: Path | None = None,
        data_set: str = "simulation",
    ) -> None:
        self.status = status
        self.scorer = scorer
        self.scoring = scoring
        self.sla = sla
        self.causal = cached_causal_graph(data_set)  # NOTEARS graph for this data (T83)
        self.results_dir = results_dir or REPO_ROOT / "results"
        self.edges: list[MetricEdge] = []
        self.graph_meta: dict = {}
        self.aux: aux_rf.AuxExplainer | None = None
        self.aux_error: str | None = None
        if status.loaded is not None:
            d = status.loaded.directory
            try:
                self.edges, self.graph_meta = load_graph(d / "metric_graph.json")
            except (OSError, ValueError, KeyError) as exc:
                log.warning("metric graph unavailable: %s", exc)
            try:
                self.aux = aux_rf.AuxExplainer(d, status.loaded.metadata.get("aux_rf_sha256"))
            except ModelUnavailable as exc:
                self.aux_error = str(exc)
                log.warning("auxiliary forest unavailable: %s", exc)

    # ---- model and calibration --------------------------------------------------------------
    def calibration_info(self) -> CalibrationInfo:
        state = self.status.calibration
        cal = state.cal
        if cal is None:
            return CalibrationInfo(
                status=CalibrationStatus.UNAVAILABLE,
                note=self.status.reason or "No calibration file for this model",
            )
        return CalibrationInfo(
            status=state.status,
            method=cal.label,
            target_coverage=cal.target,
            calibration_windows=cal.n,
            meets_min_windows=cal.n >= MIN_CALIBRATION_WINDOWS,
            q=cal.q,
            measured_coverage=cal.measured_coverage,
            test_windows=cal.test_windows,
            coverage_by_class=cal.coverage_by_class,
            mean_interval_width=cal.mean_width,
            fitted_at=cal.fitted_at,
            note=state.stale_reason,
        )

    def _evaluation_summary(self) -> dict:
        path = self.results_dir / "model_eval.json"
        if not path.is_file():
            return {}
        try:
            r = json.loads(path.read_text())
            out = {
                "source": "results/model_eval.json (held-out simulator test split)",
                "gru_f1": r["temporal_gru"]["f1"],
                "heuristic_f1": r["heuristic"]["f1"],
                "threshold_f1": r["threshold"]["f1"],
                "gru_roc_auc": r["temporal_gru"]["roc_auc"],
                "gru_fpr": r["temporal_gru"]["fpr"],
            }
            if r.get("model_id") != self.status.loaded.model_id if self.status.loaded else True:
                out["note"] = "Evaluation was run for a different checkpoint"
            return out
        except (OSError, ValueError, KeyError):
            return {}

    def model_info(self) -> ModelInfo:
        loaded = self.status.loaded
        lat = None
        if self.scorer is not None and self.scorer.latency_ms:
            lat = float(np.median(self.scorer.latency_ms))
        if loaded is None:
            return ModelInfo(
                loaded=False,
                mechanism=Mechanism.HEURISTIC_FALLBACK,
                fallback_reason=self.status.reason or "No model loaded",
                calibration=self.calibration_info(),
            )
        tr = loaded.metadata.get("training", {})
        splits = tr.get("splits", {})
        trained = ", ".join(
            f"{k} {v.get('scenarios')} scenarios" for k, v in splits.items() if "scenarios" in v
        )
        return ModelInfo(
            loaded=True,
            mechanism=Mechanism.TEMPORAL_GRU,
            model_id=loaded.model_id,
            checkpoint_sha256=loaded.sha256,
            architecture=loaded.metadata.get("architecture"),
            window_length=loaded.metadata.get("window_length"),
            feature_order=list(loaded.metadata.get("feature_order", [])),
            trained_on=f"simulator: {trained}" if trained else "simulator",
            calibration=self.calibration_info(),
            inference_latency_ms_median=lat,
            evaluation=self._evaluation_summary(),
        )

    def metric_graph(self) -> MetricGraphResponse:
        return MetricGraphResponse(
            edges=[e.to_schema() for e in self.edges],
            method="correlation of worsening-direction deviations, constrained by directional "
            "priors, kept when at least 2 of 3 slices agree (cross-slice voting)",
            built_from=(
                f"{self.graph_meta.get('built_from', '?')}, "
                f"{self.graph_meta.get('windows', 0)} windows"
                if self.edges
                else None
            ),
            priors=[f"{a} -> {b}" for a, b in PRIOR_EDGES],
            note=NOTE,
        )

    # ---- explanations -----------------------------------------------------------------------
    def explain(self, inc: Incident, engine: DetectionEngine, source_label: str) -> Explanation:
        node = inc.localisation.top if inc.localisation and inc.localisation.top else inc.node_id
        pred = engine.latest.get(node) or inc.prediction
        evidence = engine.node_evidence(node)
        live = bool(evidence)
        if not live and inc.diagnosis is not None:
            evidence = list(inc.diagnosis.abnormal_metrics)  # stored with the diagnosis
        abnormal = {m.metric for m in evidence if m.z is not None and abs(m.z) >= ABNORMAL_Z}
        if not abnormal and inc.diagnosis is not None:
            abnormal = {m.metric for m in inc.diagnosis.abnormal_metrics}
        edges = relevant(self.causal, abnormal)
        rows = []
        for m in evidence:
            links = [
                f"{e.cause_metric} -> {e.effect_metric}: plausible relationship, NOTEARS weight"
                f" {e.weight:+.2f}, stability {e.stability:.2f}"
                for e in self.causal.edges
                if m.metric in (e.cause_metric, e.effect_metric)
                and {e.cause_metric, e.effect_metric} <= abnormal
            ]
            rows.append(
                MetricChangeExplained(
                    **m.model_dump(), abnormal=m.metric in abnormal, linked_evidence=links
                )
            )
        rows.sort(key=lambda r: -abs(r.z or 0.0))
        aux, attention = self._model_views(engine, node, pred.score if pred else None)
        status = pred.calibration_status if pred else CalibrationStatus.UNAVAILABLE
        limits = [
            f"Evidence source: {source_label}. Simulated data is never live 5G telemetry.",
            "Relationships between metrics are plausible associations within a directional "
            "prior, not causal proof.",
            "The interval is a calibrated interval for the window label, measured on simulator "
            "data; it is not a guarantee.",
            "Risk is a fault-classification score for the current window, not a prediction of "
            "a future fault.",
        ]
        if pred is not None and pred.mechanism != Mechanism.TEMPORAL_GRU:
            limits.append(
                "This score comes from the heuristic fallback, not the GRU: "
                + (self.status.reason or "the GRU could not score this window")
            )
        if not live:
            limits.append(
                "The incident is no longer in live state, so metric changes come from the "
                "stored diagnosis."
            )
        return Explanation(
            incident_id=inc.id,
            node_id=node,
            generated_at=utcnow(),
            live=live,
            risk=pred.score if pred else None,
            risk_class=risk_class(pred.score, engine.cfg.alerts) if pred else inc.risk,
            mechanism=pred.mechanism if pred else None,
            model_id=pred.model_id if pred else None,
            interval=pred.interval if pred else None,
            calibration_status=status,
            calibration_note=self.status.calibration.stale_reason
            or (None if pred and pred.interval else "Calibration unavailable for this score"),
            drivers=list(pred.features) if pred else [],
            abnormal_metrics=[m for m in evidence if m.metric in abnormal],
            metric_changes=rows,
            relevant_edges=[to_relationship(e) for e in edges],
            evidence_source=source_label,
            source=inc.source if inc.source else DataSource.SIMULATION,
            aux_model=aux,
            attention=attention,
            limits=limits,
        )

    def _model_views(self, engine: DetectionEngine, node: str, primary: float | None):
        st = engine.nodes.get(node)
        baseline = st.baseline.stats() if st else None
        if st is None or baseline is None or len(st.frames) < engine.cfg.window.length:
            return None, None
        window = make_window(
            list(st.frames),
            interval_s=engine.interval_s,
            max_gap_factor=engine.cfg.window.max_gap_factor,
        )
        aux = None
        if self.aux is not None:
            feats = aux_rf.summary_features(window.values, baseline.mean, baseline.std)
            score = self.aux.predict(feats)
            top = self.aux.shap_top(feats, 5)
            aux = AuxExplanation(
                label=aux_rf.LABEL,
                score=score,
                top_features=[AuxFeature(feature=f, value=v, shap=s) for f, v, s in top],
                agrees_with_primary=None if primary is None else (score >= 0.5) == (primary >= 0.5),
            )
        attention = None
        if self.status.loaded is not None:
            x = build_input(window.values, baseline.mean, baseline.std, self.status.loaded.scaler)
            _, attn = predict_proba(self.status.loaded, x[None], attention=True)
            w = attn[0]
            attention = AttentionInfo(
                steps=[
                    AttentionStep(timestamp=t, weight=float(min(1.0, max(0.0, a))))
                    for t, a in zip(window.timestamps, w, strict=True)
                ],
                disclaimer=ATTENTION_DISCLAIMER,
            )
        return aux, attention

    # ---- forecasting ------------------------------------------------------------------------
    def forecast(
        self,
        node_id: str,
        slice_id: str,
        frames: list,
        engine: DetectionEngine,
        now: datetime | None = None,
    ) -> Forecast:
        frames = sorted(frames, key=lambda f: f.timestamp)
        ts = [f.timestamp for f in frames]
        series = {m: [getattr(f.metrics, m).value for f in frames] for m in FEATURES}
        st = engine.nodes.get(node_id)
        baseline = st.baseline.stats() if st else None
        return make_forecast(
            node_id,
            slice_id,
            ts,
            series,
            sla=self.sla,
            cfg=self.scoring,
            baseline=baseline,
            generated_at=now or utcnow(),
        )


__all__ = ["IntelligenceService", "MetricChange"]
