"""Settings loaded from environment variables (keys match .env.example, T15, T28)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8-sig", extra="ignore"
    )

    host: str = "127.0.0.1"  # T28: local only by default
    port: int = 8000
    data_source: Literal["simulation", "open5gs_live", "open5gs_recorded", "upload"] = "simulation"
    sim_seed: int = 42
    # auto = a local Ollama model when it is reachable, otherwise the offline rules (T85)
    llm_provider: Literal["auto", "offline", "anthropic", "openai", "ollama"] = "auto"
    anthropic_api_key: str = Field(default="", repr=False)
    openai_api_key: str = Field(default="", repr=False)
    ollama_url: str = "http://127.0.0.1:11434"
    anthropic_model: str = "claude-haiku-5-5"
    openai_model: str = "gpt-4o-mini"
    ollama_model: str = "qwen2.5:3b"
    llm_budget_s: float = Field(default=90.0, gt=0)  # per diagnosis, one retry included
    prometheus_url: str = "http://localhost:9090"
    session_path: Path = REPO_ROOT / "fixtures" / "open5gs_session.jsonl"  # recorded session (T20)
    lab_agent_url: str = "http://localhost:9200"  # scripts/lab/agent.py inside WSL
    lab_data_dir: Path = REPO_ROOT / "data" / "lab"
    lab_model_dir: Path = REPO_ROOT / "backend" / "models" / "gru_lab"  # used on lab sources

    database_url: str = f"sqlite:///{(REPO_ROOT / 'backend' / 'nexus.sqlite').as_posix()}"
    config_dir: Path = REPO_ROOT / "config"
    scenarios_dir: Path = REPO_ROOT / "scenarios"
    collector_enabled: bool = True
    collector_interval_s: float = 5.0  # simulated seconds between frames (T30)
    preroll_ticks: int = 36  # quiet simulated history generated at start so scoring is warm
    collector_speed: float = 1.0  # wall-clock speed multiplier; tests never really sleep
    frontend_origins: list[str] = ["http://127.0.0.1:5173", "http://localhost:5173"]
    diagnose_after_s: float = 15.0  # simulated s after an incident opens before diagnosis
    # earliest provisional diagnosis (no action) when the signature is already clear (T95);
    # negative turns it off
    provisional_after_s: float = 0.0
    scorer: Literal["auto", "heuristic"] = "auto"  # auto = GRU when the checkpoint is valid (T51)
    model_dir: Path | None = None  # default: backend/models/gru_v2
    log_level: str = "INFO"


@lru_cache
def get_settings() -> Settings:
    return Settings()
