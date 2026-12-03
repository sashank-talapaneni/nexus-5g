import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings

# tests never depend on a local model being installed or running
os.environ["LLM_PROVIDER"] = "offline"
os.environ["OLLAMA_URL"] = ""


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Isolated database per test; the collector is off so tests drive time with /api/sim/step."""
    return Settings(
        _env_file=None,
        database_url=f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}",
        collector_enabled=False,
        preroll_ticks=0,
        scorer="heuristic",  # Stage 1-3 tests pin the deterministic heuristic; GRU tests opt in
    )


@pytest.fixture
def client(settings: Settings) -> TestClient:
    return TestClient(create_app(settings))


def metric(value: float | None, quality: str = "measured") -> dict:
    if value is None:
        quality = "unavailable"
    return {"value": value, "quality": quality}


def valid_frame(**overrides) -> dict:
    frame = {
        "timestamp": "2026-01-01T00:00:00Z",
        "slice_id": "eMBB",
        "node_id": "upf_1",
        "node_type": "upf",
        "source": "simulation",
        "metrics": {
            "cpu": metric(0.82),
            "memory": metric(0.55),
            "packet_loss": metric(0.01),
            "prb_utilization": metric(0.6),
            "latency_ms": metric(23.4),
            "throughput_mbps": metric(410.0),
        },
    }
    frame.update(overrides)
    return frame
