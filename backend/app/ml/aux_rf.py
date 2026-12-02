"""Auxiliary random forest with SHAP (T53).

This forest is a separate, simpler model trained on summary features of the same windows. SHAP
values explain THIS forest, not the GRU, and the UI and API say so. It exists because SHAP on
the GRU would be slow and harder to read; agreement between the two is a sanity check only.
"""

from pathlib import Path

import joblib
import numpy as np

from ..detect.windows import FEATURES
from .artifacts import ModelUnavailable, sha256_file

LABEL = "Explains the auxiliary random forest, not the GRU"
Z_CLIP = 50.0
FEATURE_NAMES: tuple[str, ...] = tuple(
    f"{m}:{k}" for m in FEATURES for k in ("z_last", "z_mean3", "z_slope")
)


def summary_features(values: np.ndarray, base_mean: np.ndarray, base_std: np.ndarray) -> np.ndarray:
    """(T, 6) raw window + baseline -> 18 values: last z, mean z of last 3, z slope per step."""
    with np.errstate(invalid="ignore", divide="ignore"):
        z = (values - base_mean) / base_std
    z = np.clip(np.nan_to_num(z, nan=0.0, posinf=Z_CLIP, neginf=-Z_CLIP), -Z_CLIP, Z_CLIP)
    t = np.arange(z.shape[0], dtype=float)
    t = t - t.mean()
    slope = (t[:, None] * (z - z.mean(axis=0))).sum(axis=0) / (t**2).sum()
    out = np.stack([z[-1], z[-3:].mean(axis=0), slope], axis=1)  # (6, 3)
    return out.reshape(-1)


def batch_summary(x: np.ndarray, base_mean: np.ndarray, base_std: np.ndarray) -> np.ndarray:
    return np.stack([summary_features(x[i], base_mean[i], base_std[i]) for i in range(len(x))])


def train_rf(features: np.ndarray, y: np.ndarray, seed: int = 42):
    from sklearn.ensemble import RandomForestClassifier  # noqa: PLC0415

    rf = RandomForestClassifier(
        n_estimators=60, max_depth=8, min_samples_leaf=20, random_state=seed, n_jobs=4
    )
    rf.fit(features, y)
    return rf


def save_rf(rf, directory: Path) -> str:
    path = directory / "aux_rf.joblib"
    joblib.dump(rf, path, compress=3)
    return sha256_file(path)


class AuxExplainer:
    """Loads the forest only after its hash matches the metadata (pickle files are code)."""

    def __init__(self, directory: Path, expected_sha256: str | None) -> None:
        path = directory / "aux_rf.joblib"
        if not path.is_file():
            raise ModelUnavailable("auxiliary random forest file is missing")
        if expected_sha256 is None or sha256_file(path) != expected_sha256:
            raise ModelUnavailable("auxiliary random forest hash does not match metadata")
        self.rf = joblib.load(path)
        self._explainer = None

    def predict(self, feats: np.ndarray) -> float:
        return float(self.rf.predict_proba(feats[None])[0, 1])

    def shap_top(self, feats: np.ndarray, k: int = 5) -> list[tuple[str, float, float]]:
        """(feature name, feature value, SHAP value toward 'fault') of the k largest effects."""
        if self._explainer is None:
            import shap  # noqa: PLC0415  (slow import, only needed here)

            self._explainer = shap.TreeExplainer(self.rf)
        sv = self._explainer.shap_values(feats[None])
        arr = np.asarray(sv[1] if isinstance(sv, list) else sv)
        vals = arr[0, :, 1] if arr.ndim == 3 else arr[0]
        order = np.argsort(-np.abs(vals))[:k]
        return [(FEATURE_NAMES[i], float(feats[i]), float(vals[i])) for i in order]
