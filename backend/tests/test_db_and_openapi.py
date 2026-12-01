import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.db import make_engine
from scripts.export_openapi import BACKEND, build_schema


def test_migration_creates_tables(tmp_path: Path, monkeypatch) -> None:
    url = f"sqlite:///{(tmp_path / 't.sqlite').as_posix()}"
    cfg = Config(str(BACKEND / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    engine = make_engine(url)
    tables = set(inspect(engine).get_table_names())
    assert {
        "telemetry_frames",
        "ground_truth",
        "topology",
        "diagnoses",
        "incidents",
        "alerts",
        "audit_events",
        "ingestion_rejects",
    } <= tables
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"


def test_openapi_contains_contract_models() -> None:
    spec = build_schema()
    names = set(spec["components"]["schemas"])
    for expected in (
        "TelemetryFrame",
        "Prediction",
        "Incident",
        "Diagnosis",
        "SafetyResult",
        "ActionSimulation",
        "AuditEvent",
        "SourceStatus",
        "Forecast",
        "Alert",
        "GraphContext",
        "SafetyCheck",
    ):
        assert expected in names
    assert "/api/health" in spec["paths"]


def test_committed_openapi_is_up_to_date() -> None:
    committed = json.loads((BACKEND / "openapi.json").read_text(encoding="utf-8"))
    assert committed == json.loads(
        json.dumps(build_schema())
    ), "backend/openapi.json is stale: run `uv run python scripts/export_openapi.py`"
