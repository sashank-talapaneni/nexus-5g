"""Checkpoint, scaler, feature order and metadata JSON, saved and loaded together (T23).

`load_artifacts` validates everything before the model is used: files exist, the checkpoint hash
matches the metadata, feature order and window length match the code, the state dict loads.
Any failure raises ModelUnavailable with a readable reason, and the runtime then falls back to
`heuristic_fallback` (never presented as neural inference).
"""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import torch

from ..detect.windows import FEATURES, WINDOW_LENGTH
from ..settings import REPO_ROOT
from .calibration import CalibrationError, ConformalCalibration
from .features import CHANNEL_ORDER, Scaler
from .model import CausalAttentionGRU, hyperparameters

DEFAULT_MODEL_DIR = REPO_ROOT / "backend" / "models" / "gru_v2"
SCHEMA_VERSION = 1
ARCHITECTURE = (
    "CausalAttentionGRU: 2-layer GRU, causal temporal multi-head attention, LayerNorm, sigmoid "
    "head, window 12. Each node window is scored alone; there is no graph message passing."
)


class ModelUnavailable(Exception):
    """The GRU cannot be used; the message says why."""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class LoadedModel:
    model: CausalAttentionGRU
    scaler: Scaler
    metadata: dict
    sha256: str
    calibration: ConformalCalibration | None
    directory: Path

    @property
    def model_id(self) -> str:
        return str(self.metadata["model_id"])


def save_artifacts(directory: Path, model: CausalAttentionGRU, scaler: Scaler, extra: dict) -> dict:
    directory.mkdir(parents=True, exist_ok=True)
    ckpt = directory / "model.pt"
    torch.save(model.state_dict(), ckpt)
    sc = directory / "scaler.json"
    # LF on every OS: the hash below must match the bytes git checks out (T92)
    sc.write_text(json.dumps(scaler.to_dict(), indent=2), newline="\n")
    digest = sha256_file(ckpt)
    meta = {
        "schema_version": SCHEMA_VERSION,
        "model_id": f"{directory.name}-{digest[:8]}",
        "architecture": ARCHITECTURE,
        "hyperparameters": hyperparameters(model),
        "window_length": WINDOW_LENGTH,
        "feature_order": list(FEATURES),
        "channel_order": list(CHANNEL_ORDER),
        "scaler": scaler.to_dict(),
        "torch_version": torch.__version__,
        "checkpoint_file": ckpt.name,
        "checkpoint_sha256": digest,
        "scaler_sha256": sha256_file(sc),
        **extra,
    }
    (directory / "metadata.json").write_text(json.dumps(meta, indent=2))
    return meta


def load_artifacts(directory: Path | None = None) -> LoadedModel:
    d = Path(directory) if directory else DEFAULT_MODEL_DIR
    meta_path, ckpt, scaler_path = d / "metadata.json", d / "model.pt", d / "scaler.json"
    for p in (meta_path, ckpt, scaler_path):
        if not p.is_file():
            raise ModelUnavailable(f"missing model file {p.name} in {d}")
    try:
        meta = json.loads(meta_path.read_text())
        scaler = Scaler.from_dict(json.loads(scaler_path.read_text()))
    except (ValueError, KeyError, TypeError) as exc:
        raise ModelUnavailable(f"model metadata or scaler is unreadable: {exc}") from exc
    digest = sha256_file(ckpt)
    if digest != meta.get("checkpoint_sha256"):
        raise ModelUnavailable("checkpoint hash does not match metadata (file changed or corrupt)")
    if sha256_file(scaler_path) != meta.get("scaler_sha256"):
        raise ModelUnavailable("scaler hash does not match metadata")
    if meta.get("feature_order") != list(FEATURES) or meta.get("channel_order") != list(
        CHANNEL_ORDER
    ):
        raise ModelUnavailable("feature order in the checkpoint differs from the code")
    if meta.get("window_length") != WINDOW_LENGTH:
        raise ModelUnavailable("window length in the checkpoint differs from the code")
    try:
        model = CausalAttentionGRU(**meta["hyperparameters"])
        state = torch.load(ckpt, map_location="cpu", weights_only=True)
        model.load_state_dict(state)
    except Exception as exc:
        raise ModelUnavailable(f"checkpoint could not be loaded: {exc}") from exc
    model.eval()
    calibration = None
    cal_path = d / "calibration.json"
    if cal_path.is_file():
        try:
            calibration = ConformalCalibration.from_dict(json.loads(cal_path.read_text()))
        except (ValueError, CalibrationError):
            calibration = None  # flagged as unavailable; scores are still produced
    return LoadedModel(model, scaler, meta, digest, calibration, d)
