"""Model input construction. One function builds the tensor for training and serving (T23).

Channel order per time step (18 channels), also saved in the checkpoint metadata:
  0-5   z_<metric>    deviation from the node's quiet baseline, asinh(z / 5) so huge z stay bounded
  6-11  raw_<metric>  the raw value in canonical units (T5), standardised by the fitted scaler
  12-17 mask_<metric> 1 where a real value exists, 0 where it was missing

Missing values are forward-filled for at most 2 steps (model input only, never stored); anything
still missing becomes 0 in the z and raw channels and 0 in the mask channel.
"""

from dataclasses import dataclass

import numpy as np

from ..detect.windows import FEATURES, WINDOW_LENGTH, ffill_array

Z_SCALE = 5.0
N_CHANNELS = 3 * len(FEATURES)
CHANNEL_ORDER: tuple[str, ...] = tuple(
    [f"z_{m}" for m in FEATURES] + [f"raw_{m}" for m in FEATURES] + [f"mask_{m}" for m in FEATURES]
)


@dataclass(frozen=True)
class Scaler:
    """Standardisation of the raw channels, fitted on training windows only."""

    mean: np.ndarray  # (6,)
    std: np.ndarray  # (6,)

    def to_dict(self) -> dict:
        return {
            "features": list(FEATURES),
            "mean": [float(v) for v in self.mean],
            "std": [float(v) for v in self.std],
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Scaler":
        if list(d.get("features", [])) != list(FEATURES):
            raise ValueError("scaler feature order does not match the code's feature order")
        mean, std = np.asarray(d["mean"], float), np.asarray(d["std"], float)
        if mean.shape != (len(FEATURES),) or std.shape != mean.shape or (std <= 0).any():
            raise ValueError("scaler is malformed")
        return cls(mean, std)

    @classmethod
    def fit(cls, windows: np.ndarray) -> "Scaler":
        """windows: (N, T, 6) raw values, NaN allowed."""
        flat = windows.reshape(-1, windows.shape[-1])
        mean = np.nanmean(flat, axis=0)
        std = np.nanstd(flat, axis=0)
        return cls(mean, np.maximum(std, 1e-6))


def build_input(
    values: np.ndarray, base_mean: np.ndarray, base_std: np.ndarray, scaler: Scaler
) -> np.ndarray:
    """(T, 6) raw window + baseline stats -> (T, 18) float32 model input."""
    if values.ndim != 2 or values.shape[1] != len(FEATURES):
        raise ValueError(f"window must have shape (T, {len(FEATURES)}), got {values.shape}")
    filled = ffill_array(values, 2)
    ok = ~np.isnan(filled)
    with np.errstate(invalid="ignore", divide="ignore"):
        z = (filled - base_mean) / base_std
    z = np.where(np.isfinite(z), np.arcsinh(z / Z_SCALE), 0.0)
    raw = np.where(ok, (filled - scaler.mean) / scaler.std, 0.0)
    return np.concatenate([z, raw, ok.astype(float)], axis=1).astype(np.float32)


def build_batch(
    values: np.ndarray, base_mean: np.ndarray, base_std: np.ndarray, scaler: Scaler
) -> np.ndarray:
    """(N, T, 6) windows with (N, 6) baselines -> (N, T, 18)."""
    return np.stack(
        [build_input(values[i], base_mean[i], base_std[i], scaler) for i in range(len(values))]
    )


__all__ = [
    "CHANNEL_ORDER",
    "FEATURES",
    "N_CHANNELS",
    "WINDOW_LENGTH",
    "Scaler",
    "build_batch",
    "build_input",
]
