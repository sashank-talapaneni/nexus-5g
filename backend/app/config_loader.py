"""Typed loaders for config/*.json|yaml. Everything is validated with Pydantic."""

import json
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import Field, model_validator

from .schemas.common import ApiModel, NodeIdStr
from .schemas.enums import ActionName, FaultType, NodeType, RiskClass
from .settings import get_settings


class TopologyNode(ApiModel):
    id: NodeIdStr
    type: NodeType
    slice_id: str


class TopologyEdge(ApiModel):
    source: NodeIdStr
    target: NodeIdStr
    kind: str


class Topology(ApiModel):
    version: int
    slices: list[str]
    nodes: list[TopologyNode]
    edges: list[TopologyEdge]

    @model_validator(mode="after")
    def _integrity(self) -> Self:
        ids = [n.id for n in self.nodes]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate node ids")
        known = set(ids)
        for e in self.edges:
            if e.source not in known or e.target not in known:
                raise ValueError(f"edge {e.source}->{e.target} references an unknown node")
        for n in self.nodes:
            if not n.id.startswith(n.type.value + "_"):
                raise ValueError(f"node {n.id} does not match type {n.type.value}")
            if n.slice_id not in self.slices:
                raise ValueError(f"node {n.id} uses unknown slice {n.slice_id}")
        return self

    def neighbours(self, node_id: str) -> list[str]:
        out: list[str] = []
        for e in self.edges:
            if e.source == node_id:
                out.append(e.target)
            elif e.target == node_id:
                out.append(e.source)
        return out


class SafetyConfig(ApiModel):
    min_confidence: float = Field(ge=0, le=1)
    required_risk: RiskClass
    max_blast_radius: int = Field(ge=0)
    max_downtime_s: float = Field(ge=0)
    max_interval_width: float = Field(ge=0, le=1)
    require_action_valid_for_fault: bool
    on_missing_interval: Literal["skip", "fail"] = "skip"


class SliceSla(ApiModel):
    max_latency_ms: float = Field(gt=0)
    max_packet_loss: float = Field(ge=0, le=1)
    max_utilization: float = Field(gt=0, le=1)


class SlaConfig(ApiModel):
    slices: dict[str, SliceSla]


class WindowConfig(ApiModel):
    length: int = Field(ge=2)
    min_values_per_metric: int = Field(ge=1)
    min_scorable_metrics: int = Field(ge=1)
    max_gap_factor: float = Field(gt=1)


class BaselineConfig(ApiModel):
    history_ticks: int = Field(ge=5)
    min_ticks: int = Field(ge=3)
    freeze_above: float = Field(ge=0, le=1)
    rel_floor: float = Field(ge=0)
    abs_floor: dict[str, float]


class HeuristicConfig(ApiModel):
    recent_steps: int = Field(ge=1)
    dead_zone: float = Field(ge=0)
    saturation: float = Field(gt=0)
    trend_weight: float = Field(ge=0, le=1)
    weights: dict[str, float]
    bad_direction: dict[str, int]


class ThresholdBaselineConfig(ApiModel):
    cpu: float
    memory: float
    prb_utilization: float
    packet_loss: float
    latency_slice_sla: bool
    throughput_floor_mbps: float


class AlertConfig(ApiModel):
    warning_score: float = Field(ge=0, le=1)
    fault_score: float = Field(ge=0, le=1)
    raise_ticks: int = Field(ge=1)
    immediate_score: float = Field(ge=0, le=1)  # raise at once at or above this score
    clear_score: float = Field(ge=0, le=1)
    clear_ticks: int = Field(ge=1)
    incident_join_hops: int = Field(ge=0)
    risk_medium: float = Field(ge=0, le=1)
    risk_high: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def _order(self) -> Self:
        if not self.clear_score < self.warning_score <= self.fault_score:
            raise ValueError("need clear_score < warning_score <= fault_score (hysteresis)")
        return self


class LocalisationConfig(ApiModel):
    lookback_ticks: int = Field(ge=3)
    anomalous_score: float = Field(ge=0, le=1)
    onset_score: float = Field(ge=0, le=1)
    max_hops: int = Field(ge=1)
    onset_tau_ticks: float = Field(gt=0)
    weights: dict[str, float]
    resource_metrics: list[str]
    resource_dead_zone: float = Field(ge=0)
    resource_saturation: float = Field(gt=0)


class ScoringConfig(ApiModel):
    window: WindowConfig
    baseline: BaselineConfig
    heuristic: HeuristicConfig
    threshold_baseline: ThresholdBaselineConfig
    alerts: AlertConfig
    localisation: LocalisationConfig


def _dir(config_dir: Path | None) -> Path:
    return config_dir or get_settings().config_dir


def load_topology(config_dir: Path | None = None) -> Topology:
    path = _dir(config_dir) / "topology.json"
    return Topology.model_validate(json.loads(path.read_text(encoding="utf-8")))


def load_safety(config_dir: Path | None = None) -> SafetyConfig:
    path = _dir(config_dir) / "safety.yaml"
    return SafetyConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_sla(config_dir: Path | None = None) -> SlaConfig:
    path = _dir(config_dir) / "sla.yaml"
    return SlaConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def load_scoring(config_dir: Path | None = None) -> ScoringConfig:
    path = _dir(config_dir) / "scoring.yaml"
    return ScoringConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class EffectRule(ApiModel):
    op: Literal["mul", "add"]
    k: float


class ActionSpec(ApiModel):
    label: str
    description: str
    risk: RiskClass
    downtime_s: float = Field(ge=0)
    blast_scope: Literal["downstream", "node"]
    valid_for: list[FaultType]
    effects: dict[str, EffectRule]
    assumptions: list[str] = Field(min_length=1)


class EffectsConfig(ApiModel):
    actions: dict[ActionName, ActionSpec]
    recommendations: dict[FaultType, dict[NodeType, ActionName]]

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if set(self.actions) != set(ActionName):
            raise ValueError("effects.yaml must define exactly the five catalogue actions")
        for fault in FaultType:
            for ntype in NodeType:
                try:
                    action = self.recommendations[fault][ntype]
                except KeyError as exc:
                    raise ValueError(
                        f"no recommendation for {fault.value} on {ntype.value}"
                    ) from exc
                if fault not in self.actions[action].valid_for:
                    raise ValueError(
                        f"{action.value} is recommended for {fault.value} but is not valid for it"
                    )
        return self


def load_effects(config_dir: Path | None = None) -> EffectsConfig:
    path = _dir(config_dir) / "effects.yaml"
    return EffectsConfig.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
