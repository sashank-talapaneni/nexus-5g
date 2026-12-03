"""Stage 10: the incident knowledge graph and GraphRAG retrieval (T84)."""

import json

import pytest

from app.config_loader import load_topology
from app.db import make_engine
from app.diagnosis.evidence import build_evidence
from app.diagnosis.graphrag import (
    EXPANSION,
    SEEDS,
    GraphRetriever,
    build_graph,
    load_lab_incidents,
    parse_symptom,
    read_graph,
    save_graph,
)
from app.diagnosis.kb import load_kb
from app.diagnosis.providers import resolve_diagnosis
from app.settings import REPO_ROOT
from tests.helpers3 import OFFLINE, context_for


HELD_OUT = {
    "id": "LAB-003",
    "title": "t",
    "fault_type": "congestion",
    "component_types": ["upf"],
    "symptoms": ["latency high"],
    "node_id": "upf_1",
    "session": "LAB-003",
    "split": "test",
    "severity": 0.5,
}


@pytest.fixture(scope="module")
def graph():
    return build_graph(load_kb(), load_lab_incidents(), load_topology())


def kinds(g, kind):
    return [n for n, a in g.nodes(data=True) if a["kind"] == kind]


def test_graph_has_the_required_nodes_and_edges(graph):
    incidents = kinds(graph, "incident")
    assert len(incidents) >= 30
    for kind in ("fault", "component", "symptom", "action", "node"):
        assert kinds(graph, kind), kind
    assert len(kinds(graph, "node")) == 12
    edge_kinds = {k for _, _, k in graph.edges(keys=True)}
    assert {
        "has_symptom",
        "on_component",
        "is_fault",
        "leads_to",
        "resolved_by",
        "depends_on",
    } <= edge_kinds


def test_lab_incidents_are_real_and_never_from_the_held_out_split(graph):
    lab = load_lab_incidents()
    assert lab and all(i.split != "test" for i in lab)
    manifest = json.loads((REPO_ROOT / "data" / "lab" / "manifest.json").read_text("utf-8"))
    held_out = {s["file"][:7] for s in manifest["sessions"] if s["split"] == "test"}
    assert held_out and not held_out & {i.id for i in lab}
    for i in lab:  # no action was ever executed on a lab fault
        assert not [
            k for _, _, k in graph.out_edges(f"incident:{i.id}", keys=True) if k == "resolved_by"
        ]


def test_a_held_out_session_is_refused(tmp_path):
    path = tmp_path / "lab.json"
    doc = {
        "version": 1,
        "note": "x",
        "incidents": [dict(HELD_OUT)],
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    with pytest.raises(ValueError, match="held-out"):
        load_lab_incidents(path)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("latency very high", ("latency_ms", "up")),
        ("packet loss slightly up", ("packet_loss", "up")),
        ("throughput low", ("throughput_mbps", "down")),
        ("prb utilization high", ("prb_utilization", "up")),
        ("cpu moderately high on the upf", ("cpu", "up")),
        ("cpu normal", None),
        ("several slices slow", None),
    ],
)
def test_symptom_patterns(text, expected):
    assert parse_symptom(text) == expected


def test_graph_survives_the_database(graph, tmp_path):
    from sqlalchemy.orm import Session

    from app.runtime import migrate

    url = f"sqlite:///{(tmp_path / 'kg.sqlite').as_posix()}"
    migrate(url)
    engine = make_engine(url)
    with Session(engine) as s:
        save_graph(s, graph)
        save_graph(s, graph)  # replacing is safe
        back = read_graph(s)
    engine.dispose()
    assert set(back.nodes) == set(graph.nodes)
    assert set(back.edges(keys=True)) == set(graph.edges(keys=True))


def test_retrieval_is_bounded_relevant_and_deterministic():
    ctx = context_for("congestion", "upf_1")
    rag = ctx.rag
    assert 0 < len(rag.incidents) <= SEEDS + EXPANSION + 1
    assert sum(i.seed for i in rag.incidents) == SEEDS
    assert rag.incidents[0].fault_type == "congestion"
    assert rag.incidents[0].shared_symptoms and rag.graph_incidents >= 30
    ids = {n.id for n in rag.nodes}
    assert all(e.src in ids and e.dst in ids for e in rag.edges)
    assert "node:upf_1" in ids and len(rag.nodes) < 60, "the context stays compact"
    retriever = GraphRetriever.from_config()
    args = ("latency very high", [("latency_ms", "up")], "upf_1", ["app_1"])
    assert retriever.retrieve(*args) == retriever.retrieve(*args)


def test_evidence_is_numbered_and_used_is_marked():
    ctx = context_for("congestion", "upf_1")
    items = build_evidence(ctx)
    assert [i.id for i in items] == [f"E{n}" for n in range(1, len(items) + 1)]
    assert {i.kind for i in items} == {"metric", "causal", "incident", "topology"}
    d = resolve_diagnosis(ctx, OFFLINE, OFFLINE)
    used = {(i.kind, i.used) for i in d.evidence_items}
    assert ("metric", "yes") in used and ("incident", "yes") in used
    assert ("causal", "yes") not in used, "the offline rules do not read the learned edges"
    assert d.retrieved_context == ctx.rag
