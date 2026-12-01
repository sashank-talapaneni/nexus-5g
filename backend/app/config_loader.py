"""Typed loaders for config/*.json|yaml. Everything is validated with Pydantic."""

import json
from pathlib import Path
from typing import Self

import yaml
from pydantic import Field, model_validator

from .schemas.common import ApiModel, NodeIdStr
from .schemas.enums import NodeType, RiskClass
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


class SliceSla(ApiModel):
    max_latency_ms: float = Field(gt=0)
    max_packet_loss: float = Field(ge=0, le=1)
    max_utilization: float = Field(gt=0, le=1)


class SlaConfig(ApiModel):
    slices: dict[str, SliceSla]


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
