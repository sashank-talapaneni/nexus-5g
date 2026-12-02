import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.db import Base
from app.topology.graph import DependencyGraph, PropertyGraph, classify_relationship
from tests.helpers import GRAPH, TOPOLOGY


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def pg(session):
    g = PropertyGraph(session)
    g.load(TOPOLOGY)
    return g


def test_hops_and_reach():
    assert GRAPH.hops("upf_1", "upf_1") == 0
    assert GRAPH.hops("upf_1", "app_1") == 1
    assert GRAPH.hops("gnb_1", "app_1") == 3
    assert GRAPH.hops("gnb_1", "app_3") == 4  # via the router fabric
    assert GRAPH.downstream("upf_1") == {"app_1"}
    assert {"gnb_1", "router_1"} <= GRAPH.upstream("upf_1")
    assert GRAPH.downstream("app_1") == frozenset()


def test_neighbourhood_is_bounded():
    assert set(GRAPH.neighbourhood("upf_1", 1)) == {"router_1", "app_1"}
    two = GRAPH.neighbourhood("upf_1", 2)
    assert {"gnb_1", "router_2", "router_3"} <= set(two)
    assert all(h <= 2 for h, *_ in two.values())
    assert "upf_1" not in two


def test_relationship_labels():
    assert classify_relationship("d", ["upf_1", "app_1"]) == "downstream"
    assert classify_relationship("uu", ["upf_1", "router_1", "gnb_1"]) == "upstream"
    assert classify_relationship("f", ["router_1", "router_2"]) == "shared router fabric"
    assert classify_relationship("fd", ["router_1", "router_2", "upf_2"]) == "shared router fabric"
    assert classify_relationship("ud", ["a", "b", "c"]).startswith("related via")


@pytest.mark.parametrize("hops", [1, 2, 3])
def test_sql_neighbourhood_matches_in_memory_graph(pg, hops):
    for node in TOPOLOGY.nodes:
        sql = pg.neighbourhood(node.id, hops)
        mem = GRAPH.neighbourhood(node.id, hops)
        assert {n.node_id for n in sql.neighbours} == set(mem)
        for n in sql.neighbours:
            h, path, dirs, kinds = mem[n.node_id]
            assert n.hops == h
            assert n.path == path
            assert n.relationship == classify_relationship(dirs, path)
        for p in sql.paths:
            assert p.nodes[0] == node.id and p.nodes[-1] == p.target
            assert p.kinds == mem[p.target][3] and len(p.kinds) == p.hops


def test_sql_graph_content_and_risk_overlay(pg):
    nb = pg.neighbourhood("upf_1", 1, risks={"app_1": 0.42})
    by = {n.node_id: n for n in nb.neighbours}
    assert by["app_1"].relationship == "downstream" and by["app_1"].risk == 0.42
    assert by["router_1"].relationship == "upstream" and by["router_1"].risk is None
    assert [p.nodes for p in nb.paths if p.target == "app_1"] == [["upf_1", "app_1"]]


def test_load_is_idempotent_and_unknown_node_fails(pg):
    pg.load(TOPOLOGY)
    assert len(pg.neighbourhood("router_1", 1).neighbours) == 4
    with pytest.raises(KeyError):
        pg.neighbourhood("upf_9", 2)


def test_graph_built_from_config_matches_topology_file():
    g = DependencyGraph(TOPOLOGY)
    assert set(g.types) == {n.id for n in TOPOLOGY.nodes}
    assert len(g.types) == 12
