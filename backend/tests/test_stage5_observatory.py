"""Observatory: Jensen-Shannon divergence, shadow selection, simulated versus uploaded kinds."""

import math

import pytest

from app.observatory import histogram, jensen_shannon
from tests.test_stage5_uploads import csv_rows, post


def test_jsd_identical_is_zero_and_disjoint_is_one():
    p = [0.2, 0.3, 0.5, 0.0]
    assert jensen_shannon(p, p) == pytest.approx(0.0, abs=1e-12)
    assert jensen_shannon([1, 0, 0, 0], [0, 0, 0, 1]) == pytest.approx(1.0, abs=1e-12)


def test_jsd_known_value_and_symmetry():
    p, q = [0.5, 0.5], [0.9, 0.1]
    m = [0.7, 0.3]

    def kl(a, b):
        return sum(x * math.log2(x / y) for x, y in zip(a, b, strict=True) if x > 0)

    expected = 0.5 * kl(p, m) + 0.5 * kl(q, m)
    assert jensen_shannon(p, q) == pytest.approx(expected)
    assert jensen_shannon(p, q) == pytest.approx(jensen_shannon(q, p))
    assert 0 < jensen_shannon(p, q) < 1


def test_jsd_normalises_counts_and_rejects_bad_input():
    assert jensen_shannon([2, 6], [1, 3]) == pytest.approx(0.0, abs=1e-12)
    with pytest.raises(ValueError):
        jensen_shannon([1, 2], [1, 2, 3])
    with pytest.raises(ValueError):
        jensen_shannon([0, 0], [1, 1])
    with pytest.raises(ValueError):
        jensen_shannon([-1, 2], [1, 1])


def test_histogram_probabilities_sum_to_one():
    h = histogram([0.1, 0.2, 0.9, 5.0], [0, 0.5, 1.0])  # 5.0 is clipped into the last bin
    assert h == [0.5, 0.5] and histogram([], [0, 1]) == []


def test_observatory_without_a_shadow_says_so(client):
    client.post("/api/sim/step", json={"steps": 30})
    o = client.get("/api/observatory").json()
    assert o["active_kind"] == "simulated" and o["active_label"] == "Simulation data"
    assert o["shadow_source"] is None and o["divergence"] is None and o["level"] == "unavailable"
    assert "Upload a telemetry file" in o["unavailable_reason"]
    assert "not proof" in o["disclaimer"]
    assert o["composition"][0]["role"] == "active"


def test_observatory_compares_simulation_with_an_upload(client):
    client.post("/api/sim/step", json={"steps": 40})
    # 200 uploaded rows with high CPU, far from the simulated baseline
    lines = ["timestamp,node_id,cpu,latency_ms"]
    for i in range(200):
        lines.append(
            f"2026-03-01T{i // 3600:02d}:{(i % 3600) // 60:02d}:{i % 60:02d}Z,upf_1,0.97,300"
        )
    assert post(client, "telemetry", "far.csv", "\n".join(lines) + "\n").status_code == 200
    o = client.get("/api/observatory").json()
    assert o["shadow_source"] == "upload" and o["shadow_kind"] == "uploaded"
    assert o["shadow_label"] == "Uploaded data"
    assert "cannot verify" in o["kind_note"]
    by = {d["metric"]: d for d in o["distributions"]}
    assert by["cpu"]["divergence"] > 0.5 and by["latency_ms"]["divergence"] > 0.5
    assert abs(sum(by["cpu"]["active"]) - 1) < 1e-3 and abs(sum(by["cpu"]["shadow"]) - 1) < 1e-3
    assert by["memory"]["divergence"] is None  # the upload has no memory column: not invented
    assert o["divergence"] is not None and o["level"] in {"moderate", "high"}
    roles = {c["source"]: c["role"] for c in o["composition"]}
    assert roles == {"simulation": "active", "upload": "shadow"}
    assert sum(c["share"] for c in o["composition"]) == pytest.approx(1.0)


def test_observatory_small_shadow_reports_no_score(client):
    client.post("/api/sim/step", json={"steps": 40})
    assert post(client, "telemetry", "tiny.csv", csv_rows(5)).status_code == 200
    o = client.get("/api/observatory").json()
    assert o["divergence"] is None and "Fewer than" in o["unavailable_reason"]


def test_active_source_with_no_frames_is_not_called_real(client):
    """Audit fix: a live source that stored nothing must not read as 'real Open5GS data'."""
    client.post("/api/sim/step", json={"steps": 30})  # simulation frames become the shadow
    assert client.post("/api/sources/switch", json={"source": "open5gs_live"}).status_code == 200
    o = client.get("/api/observatory").json()
    assert "no frames" in o["kind_note"]
    assert "real Open5GS data" not in o["kind_note"]
