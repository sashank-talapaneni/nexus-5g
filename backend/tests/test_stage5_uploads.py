"""Upload ingestion (T28): strict parsing, 10 MB limit, units, all-or-nothing, never executed."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import uploads
from app.models import TelemetryRow, UploadRow

HEADER = "timestamp,node_id,cpu,memory,latency_ms,packet_loss,throughput_mbps,prb_utilization"


def csv_rows(n: int = 30, node: str = "upf_1", start_min: int = 0) -> str:
    lines = [HEADER]
    for i in range(n):
        m, s = divmod(i * 5, 60)
        ts = f"2026-02-01T00:{start_min + m:02d}:{s:02d}Z"
        lines.append(f"{ts},{node},{0.3 + i % 5 / 100},0.4,{20 + i % 3},0.01,400,")
    return "\n".join(lines) + "\n"


def post(client: TestClient, kind: str, name: str, body: bytes | str):
    data = body.encode() if isinstance(body, str) else body
    return client.post(f"/api/upload/{kind}", params={"filename": name}, content=data)


def stored(client: TestClient) -> tuple[int, int]:
    rt = client.app.state.runtime
    with rt.session_factory() as s:
        frames = s.scalar(
            select(func.count()).select_from(TelemetryRow).where(TelemetryRow.source == "upload")
        )
        ups = s.scalar(select(func.count()).select_from(UploadRow))
    return frames, ups


def test_valid_csv_is_stored_as_uploaded_data(client):
    r = post(client, "telemetry", "lab run.csv", csv_rows())
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["accepted"] and body["record"]["rows"] == 30 and body["record"]["nodes"] == 1
    assert body["record"]["label"] == "Uploaded data" and body["record"]["source"] == "upload"
    # an empty cell is null with quality unavailable, never invented
    assert body["record"]["quality_counts"]["unavailable"] == 30
    assert stored(client) == (30, 1)
    # uploaded frames never leak into the live telemetry view
    live = client.get("/api/telemetry", params={"node": "upf_1"}).json()["frames"]
    assert all(f["source"] == "simulation" for f in live)
    status = {s["source"]: s for s in client.get("/api/sources/status").json()}
    assert status["upload"]["health"] == "ok" and not status["upload"]["active"]
    assert status["upload"]["label"] == "Uploaded data"


def test_valid_json_object_and_list_forms(client):
    frame = {
        "timestamp": "2026-02-01T00:00:00Z",
        "node_id": "gnb_1",
        "metrics": {"cpu": 0.4, "latency_ms": 12.0},
    }
    r = post(
        client, "telemetry", "a.json", json.dumps({"frames": [frame], "units": {"cpu": "fraction"}})
    )
    assert r.status_code == 200 and r.json()["record"]["rows"] == 1
    frame2 = {**frame, "timestamp": "2026-02-01T00:00:05Z"}
    assert post(client, "telemetry", "b.json", json.dumps([frame2])).status_code == 200
    assert stored(client) == (2, 2)


@pytest.mark.parametrize(
    ("name", "body", "needle"),
    [
        ("notes.txt", "hello", "Unsupported file type"),
        ("data.exe", "MZ", "Unsupported file type"),
        ("noext", "x", "Unsupported file type"),
        ("empty.csv", "", "empty"),
        ("bin.csv", b"timestamp,node_id\x00\x01\x02", "binary"),
        ("latin.csv", HEADER.encode() + b"\n2026-02-01T00:00:00Z,upf_1,\xff\xfe\n", "UTF-8"),
        ("bad.json", "{not json", "not valid JSON"),
        ("wrongshape.json", json.dumps({"hello": 1}), "Unknown top-level keys"),
        ("scalar.json", "42", "Expected a list"),
    ],
)
def test_wrong_types_and_broken_files_store_nothing(client, name, body, needle):
    r = post(client, "telemetry", name, body)
    assert r.status_code == 422
    out = r.json()
    assert not out["accepted"] and out["stored_nothing"]
    assert needle in json.dumps(out["errors"]), out
    assert stored(client) == (0, 0)


def test_file_over_10mb_is_refused_with_413(client):
    big = b"a" * (uploads.MAX_BYTES + 1)
    r = post(client, "telemetry", "huge.csv", big)
    assert r.status_code == 413 and "10 MB" in r.json()["detail"]
    assert stored(client) == (0, 0)


def test_oversized_body_without_content_length_is_still_capped(client):
    def chunks():
        for _ in range(11):
            yield b"x" * (1024 * 1024)

    r = client.post("/api/upload/telemetry", params={"filename": "s.csv"}, content=chunks())
    assert r.status_code == 413
    assert stored(client) == (0, 0)


def test_malicious_looking_content_is_rejected_as_data_and_never_run(client):
    evil = (
        HEADER
        + "\n2026-02-01T00:00:00Z,=cmd|' /C calc'!A0,0.3,0.4,20,0.01,400,\n"
        + "2026-02-01T00:00:05Z,<script>alert(1)</script>,0.3,0.4,20,0.01,400,\n"
        + "2026-02-01T00:00:10Z,upf_1,=1+1,0.4,20,0.01,400,\n"
        + '2026-02-01T00:00:15Z,"upf_1\'; DROP TABLE telemetry_frames;--",0.3,0.4,20,0.01,400,\n'
    )
    r = post(client, "telemetry", "../../etc/passwd<>.csv", evil)
    assert r.status_code == 422
    out = r.json()
    assert out["error_count"] == 4
    assert all(len(e["message"]) <= 220 for e in out["errors"])
    assert stored(client) == (0, 0)
    # the table is intact and the app still answers
    assert client.get("/api/telemetry").status_code == 200
    assert uploads.sanitize_filename("../../etc/passwd<>.csv") == "passwd__.csv"


def test_python_and_json_payloads_are_not_evaluated(client):
    deep = "[" * 5000 + "]" * 5000
    r = post(client, "telemetry", "deep.json", deep)
    assert r.status_code == 422 and "not valid JSON" in r.json()["errors"][0]["message"]
    payload = json.dumps(
        [{"timestamp": "__import__('os').system('x')", "node_id": "upf_1", "metrics": {"cpu": 0.2}}]
    )
    r = post(client, "telemetry", "x.json", payload)
    assert r.status_code == 422 and stored(client) == (0, 0)


@pytest.mark.parametrize(
    ("row", "needle"),
    [
        (
            "2026-02-01T00:00:00Z,upf_1,82.0,0.4,20,0.01,400,",
            "outside 0-1",
        ),  # percent, not fraction
        ("2026-02-01T00:00:00Z,upf_1,0.3,0.4,-5,0.01,400,", "negative"),
        ("2026-02-01T00:00:00Z,upf_1,0.3,0.4,abc,0.01,400,", "not a number"),
        ("2026-02-01T00:00:00Z,upf_1,0.3,0.4,nan,0.01,400,", "not finite"),
        ("2026-02-01 00:00:00,upf_1,0.3,0.4,20,0.01,400,", "no timezone"),
        ("not-a-time,upf_1,0.3,0.4,20,0.01,400,", "not ISO 8601"),
        ("2026-02-01T00:00:00Z,ghost_9,0.3,0.4,20,0.01,400,", "unknown node_id"),
        ("2026-02-01T00:00:00Z,upf_1,,,,,,", "no usable metrics"),
        ("2026-02-01T00:00:00Z,upf_1,0.3", "cells but the header has"),
    ],
)
def test_invalid_rows_reject_the_whole_file(client, row, needle):
    body = csv_rows(3, start_min=10) + row + "\n"
    r = post(client, "telemetry", "mix.csv", body)
    assert r.status_code == 422
    assert needle in json.dumps(r.json()["errors"]), r.json()
    assert stored(client) == (0, 0)  # the good rows were not stored either


def test_invalid_units_are_rejected_in_csv_and_json(client):
    csv_units = (
        "timestamp,node_id,cpu,cpu_unit,latency_ms\n2026-02-01T00:00:00Z,upf_1,0.4,percent,20\n"
    )
    r = post(client, "telemetry", "u.csv", csv_units)
    assert r.status_code == 422 and "send 'fraction'" in r.json()["errors"][0]["message"]
    js = json.dumps(
        [
            {
                "timestamp": "2026-02-01T00:00:00Z",
                "node_id": "upf_1",
                "metrics": {"latency_ms": 0.02},
                "units": {"latency_ms": "s"},
            }
        ]
    )
    r = post(client, "telemetry", "u.json", js)
    assert r.status_code == 422 and "send 'ms'" in r.json()["errors"][0]["message"]
    ok = "timestamp,node_id,cpu,cpu_unit\n2026-02-01T00:00:00Z,upf_1,0.4,fraction\n"
    assert post(client, "telemetry", "ok.csv", ok).status_code == 200


def test_unknown_columns_and_keys_and_source_spoofing_are_rejected(client):
    r = post(
        client,
        "telemetry",
        "c.csv",
        "timestamp,node_id,cpu,secret\n2026-02-01T00:00:00Z,upf_1,0.4,x\n",
    )
    assert r.status_code == 422 and "Unknown columns" in r.json()["errors"][0]["message"]
    r = post(client, "telemetry", "m.csv", "timestamp,cpu\n2026-02-01T00:00:00Z,0.4\n")
    assert "Missing required column" in json.dumps(r.json()["errors"])
    spoof = json.dumps(
        [
            {
                "timestamp": "2026-02-01T00:00:00Z",
                "node_id": "upf_1",
                "source": "open5gs_live",
                "metrics": {"cpu": 0.4},
            }
        ]
    )
    r = post(client, "telemetry", "s.json", spoof)
    assert r.status_code == 422 and "source must be 'upload'" in json.dumps(r.json()["errors"])
    extra = json.dumps(
        [
            {
                "timestamp": "2026-02-01T00:00:00Z",
                "node_id": "upf_1",
                "metrics": {"cpu": 0.4},
                "fault_label": True,
            }
        ]
    )
    assert post(client, "telemetry", "e.json", extra).status_code == 422
    assert stored(client) == (0, 0)


def test_duplicates_inside_a_file_and_across_uploads(client):
    dup = (
        csv_rows(2, start_min=20).rstrip() + "\n" + csv_rows(2, start_min=20).splitlines()[1] + "\n"
    )
    r = post(client, "telemetry", "d.csv", dup)
    assert r.status_code == 422 and "Duplicate node and timestamp" in json.dumps(r.json()["errors"])
    body = csv_rows(5)
    assert post(client, "telemetry", "one.csv", body).status_code == 200
    again = post(client, "telemetry", "two.csv", body)
    assert again.status_code == 422 and "already uploaded" in json.dumps(again.json()["errors"])
    overlap = post(client, "telemetry", "three.csv", csv_rows(6))
    assert overlap.status_code == 422 and "already exist" in json.dumps(overlap.json()["errors"])
    assert stored(client) == (5, 1)


def test_only_first_errors_are_listed_but_all_are_counted(client):
    rows = [HEADER] + [
        f"2026-02-01T00:{i // 60:02d}:{i % 60:02d}Z,upf_1,9,0.4,20,0.01,400," for i in range(50)
    ]
    r = post(client, "telemetry", "many.csv", "\n".join(rows) + "\n")
    out = r.json()
    assert out["error_count"] == 50 and len(out["errors"]) == uploads.MAX_ERRORS_SHOWN
    assert out["errors"][0]["where"] == "row 2"


def test_database_failure_during_store_leaves_nothing_behind(client, monkeypatch):
    rt = client.app.state.runtime
    real_commit = None

    with rt.session_factory() as s:
        real_commit = type(s).commit

    def boom(self):
        raise RuntimeError("disk full")

    monkeypatch.setattr("sqlalchemy.orm.Session.commit", boom)
    with pytest.raises(RuntimeError):
        with rt.session_factory() as s:
            uploads.ingest_telemetry(s, rt.topology, "x.csv", csv_rows(4).encode())
    monkeypatch.setattr("sqlalchemy.orm.Session.commit", real_commit)
    assert stored(client) == (0, 0)


TOPOLOGY = {
    "version": 1,
    "slices": ["eMBB"],
    "nodes": [
        {"id": "gnb_1", "type": "gnb", "slice_id": "eMBB"},
        {"id": "upf_1", "type": "upf", "slice_id": "eMBB"},
    ],
    "edges": [{"source": "gnb_1", "target": "upf_1", "kind": "chain"}],
}


def test_topology_upload_validates_and_scopes_telemetry_uploads(client):
    topo = client.get("/api/topology").json()
    ok = post(client, "topology", "t.json", json.dumps(topo))
    assert ok.status_code == 200 and ok.json()["record"]["nodes"] == 12
    assert client.get("/api/uploads").json()["topology_in_use"] is True
    # the live topology is untouched
    assert len(client.get("/api/topology").json()["nodes"]) == 12


def test_bad_topologies_are_rejected(client):
    cases = [
        ("t.csv", "x", "Unsupported file type"),
        ("t.json", "[]", "Expected a JSON object"),
        (
            "t.json",
            json.dumps(
                {**TOPOLOGY, "edges": [{"source": "gnb_1", "target": "upf_9", "kind": "chain"}]}
            ),
            "unknown node",
        ),
        (
            "t.json",
            json.dumps(
                {
                    **TOPOLOGY,
                    "nodes": [{"id": "upf_1", "type": "gnb", "slice_id": "eMBB"}],
                    "edges": [],
                }
            ),
            "does not match type",
        ),
        ("t.json", json.dumps({**TOPOLOGY, "evil": "x"}), "extra"),
        ("t.json", "{bad", "not valid JSON"),
    ]
    for name, body, needle in cases:
        r = post(client, "topology", name, body)
        assert r.status_code == 422, (name, body)
        assert needle.lower() in json.dumps(r.json()["errors"]).lower(), (needle, r.json())
    assert client.get("/api/uploads").json()["uploads"] == []


def test_uploads_listing_reports_limits(client):
    out = client.get("/api/uploads").json()
    assert out["max_bytes"] == 10 * 1024 * 1024 and "timestamp" in out["telemetry_columns"]


def test_upload_message_uses_singular_and_plural(client):
    assert uploads.plural(1, "node") == "1 node"
    assert uploads.plural(2, "node") == "2 nodes"
    assert uploads.plural(0, "edge") == "0 edges"
    one = post(client, "telemetry", "one.csv", csv_rows(30, node="upf_1")).json()["message"]
    assert "from 1 node as" in one and "1 nodes" not in one
    both = csv_rows(30, node="gnb_2") + "".join(csv_rows(30, node="gnb_1").splitlines(True)[1:])
    two = post(client, "telemetry", "two.csv", both).json()["message"]
    assert "from 2 nodes as" in two
