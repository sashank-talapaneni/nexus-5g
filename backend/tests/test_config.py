import json
import re
import shutil
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config_loader import Topology, load_safety, load_sla, load_topology
from app.schemas.common import NODE_ID_RE
from app.settings import get_settings


def test_safety_values_match_t10() -> None:
    s = load_safety()
    assert s.min_confidence == 0.70
    assert s.required_risk == "low"
    assert s.max_blast_radius == 4
    assert s.max_downtime_s == 10
    assert s.max_interval_width == 0.30
    assert s.require_action_valid_for_fault is True


def test_sla_has_all_three_slices_with_sane_limits() -> None:
    sla = load_sla()
    assert set(sla.slices) == {"eMBB", "URLLC", "mMTC"}
    assert sla.slices["URLLC"].max_latency_ms < sla.slices["eMBB"].max_latency_ms
    for s in sla.slices.values():
        assert 0 <= s.max_packet_loss <= 1 and 0 < s.max_utilization <= 1


def test_topology_shape() -> None:
    t = load_topology()
    assert len(t.nodes) == 12
    assert {n.slice_id for n in t.nodes} == {"eMBB", "URLLC", "mMTC"}
    for slice_id in t.slices:
        types = sorted(n.type.value for n in t.nodes if n.slice_id == slice_id)
        assert types == ["app", "gnb", "router", "upf"]


def test_topology_edges_reference_real_nodes_and_ids_follow_t13() -> None:
    t = load_topology()
    ids = {n.id for n in t.nodes}
    assert all(NODE_ID_RE.match(i) for i in ids)
    assert all(e.source in ids and e.target in ids for e in t.edges)


def test_shared_router_fabric_exists() -> None:
    t = load_topology()
    by_id = {n.id: n for n in t.nodes}
    cross = [
        e
        for e in t.edges
        if by_id[e.source].type.value == "router"
        and by_id[e.target].type.value == "router"
        and by_id[e.source].slice_id != by_id[e.target].slice_id
    ]
    assert len(cross) >= 2
    # A router fault touches several slices through its neighbours.
    reached = {by_id[x].slice_id for x in t.neighbours("router_1")}
    assert len(reached | {by_id["router_1"].slice_id}) >= 3


def test_every_node_is_connected() -> None:
    t = load_topology()
    assert all(t.neighbours(n.id) for n in t.nodes)


def test_bad_edge_rejected() -> None:
    data = json.loads((get_settings().config_dir / "topology.json").read_text())
    data["edges"].append({"source": "upf_1", "target": "upf_9", "kind": "x"})
    with pytest.raises(ValidationError, match="unknown node"):
        Topology.model_validate(data)


def test_bad_node_id_rejected() -> None:
    data = json.loads((get_settings().config_dir / "topology.json").read_text())
    data["nodes"][0]["id"] = "gnb-1"
    with pytest.raises(ValidationError):
        Topology.model_validate(data)


def test_loader_validates_bad_yaml(tmp_path: Path) -> None:
    for name in ("topology.json", "safety.yaml", "sla.yaml"):
        shutil.copy(get_settings().config_dir / name, tmp_path / name)
    (tmp_path / "safety.yaml").write_text("min_confidence: 5\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        load_safety(tmp_path)


def test_env_example_keys_are_known_settings() -> None:
    env = (get_settings().config_dir.parent / ".env.example").read_text(encoding="utf-8-sig")
    keys = {m.group(1).lower() for m in re.finditer(r"^([A-Z_0-9]+)=", env, re.M)}
    from app.settings import Settings

    assert keys <= set(Settings.model_fields)
