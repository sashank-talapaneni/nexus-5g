"""Incident knowledge base and deterministic retrieval (T9, T24)."""

import collections

import numpy as np

from app.diagnosis.kb import DIM, KnowledgeBase, embed, load_kb, tokens
from app.schemas.enums import FaultType


def test_kb_has_30_synthetic_incidents_5_or_6_per_fault():
    kb = load_kb()
    assert len(kb) == 30
    assert len({i.id for i in kb}) == 30
    counts = collections.Counter(i.fault_type for i in kb)
    assert set(counts) == set(FaultType)
    assert all(5 <= n <= 6 for n in counts.values()), counts
    assert all(i.synthetic and i.symptoms and i.known_cause and i.corrective_action for i in kb)


def test_embedding_is_deterministic_unit_length_and_order_stable():
    a, b = embed("latency high. packet loss up"), embed("latency high. packet loss up")
    assert a.shape == (DIM,) and np.array_equal(a, b)
    assert abs(float(np.linalg.norm(a)) - 1.0) < 1e-9
    assert float(np.linalg.norm(embed(""))) == 0.0  # empty text is the zero vector, not NaN
    assert tokens("PRB_utilization is HIGH") == ["prb", "utilization", "high"]


def test_cosine_similarity_is_higher_for_overlapping_text():
    base = embed("cpu very high. latency high")
    assert float(base @ embed("cpu very high. latency high")) > 0.999
    assert float(base @ embed("cpu very high. memory normal")) > float(
        base @ embed("packet loss very high")
    )


def test_search_is_deterministic_and_sorted():
    kb = KnowledgeBase()
    q = "component upf. prb utilization high. latency high. packet loss up. throughput low"
    r1, r2 = kb.search(q, 5), kb.search(q, 5)
    assert [(i.id, m) for i, m in r1] == [(i.id, m) for i, m in r2]
    sims = [m for _, m in r1]
    assert sims == sorted(sims, reverse=True) and all(0 <= s <= 1 for s in sims)


def test_each_fault_signature_retrieves_its_own_category_first():
    kb = KnowledgeBase()
    queries = {
        FaultType.CONGESTION: "component upf. prb utilization high. latency high. packet loss up. throughput low",
        FaultType.CPU_OVERLOAD: "component app. cpu very high. latency high. memory slightly up. packet loss normal",
        FaultType.VNF_DEGRADATION: "component upf. memory high. cpu high. latency high. throughput low",
        FaultType.PACKET_LOSS: "component router. packet loss very high. throughput low. latency normal",
        FaultType.LATENCY_SPIKE: "component gnb. latency very high. throughput slightly low. packet loss normal",
    }
    for fault, q in queries.items():
        top = kb.search(q, 3)
        assert top[0][0].fault_type == fault, (fault, [(i.id, i.fault_type.value) for i, _ in top])


def test_similar_returns_schema_objects():
    sim = KnowledgeBase().similar("latency very high", 3)
    assert len(sim) == 3 and sim[0].kb_id.startswith("KB-") and 0 <= sim[0].match <= 1
