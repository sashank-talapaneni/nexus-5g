"""Fine-tune the simulation GRU on the lab train split (Stage 9).

Run after the lab capture:  cd backend; uv run python ../scripts/train_lab.py
Starts from backend/models/gru_v1 (same scaler), trains on the lab train sessions, early-stops on
the lab val sessions and calibrates on the lab calibration sessions. The lab test split is read only
at the very end, to report coverage; it never changes weights, calibration or the choice of model.
Writes backend/models/gru_lab/. Whether the app uses it for lab sources is decided on
the val split (F1 at 0.5), not on test.
"""

import json
import random
import shutil
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.lab.dataset import load_split, window_arrays  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR, load_artifacts, save_artifacts  # noqa: E402
from app.ml.calibration import (  # noqa: E402
    CalibrationError,
    empirical_coverage,
    fit_conformal,
)
from app.ml.features import build_batch  # noqa: E402
from app.ml.scorer import predict_proba  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

SEED = 42
EPOCHS = 40
BATCH = 128
LR = 3e-4
MAX_POS_WEIGHT = 20.0
DATA = ROOT / "data" / "lab"
OUT = ROOT / "backend" / "models" / "gru_lab"


def f1(p: np.ndarray, y: np.ndarray) -> float:
    pred = p >= 0.5
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    return 2 * tp / (2 * tp + fp + fn) if tp else 0.0


def main() -> int:
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(4)
    topo, cfg = load_topology(), load_scoring()
    graph = DependencyGraph(topo)
    arrays, counts = {}, {}
    for split in ("train", "val", "calibration"):
        sessions = load_split(DATA, split, topo)
        if not sessions:
            raise SystemExit(f"no recorded {split} sessions in {DATA}")
        a = window_arrays(sessions, topo, cfg, graph).usable()
        arrays[split] = a
        counts[split] = {
            "sessions": len(sessions),
            "windows": int(len(a.y)),
            "positive": int((a.y == 1).sum()),
        }
    print(counts, flush=True)

    base = load_artifacts(DEFAULT_MODEL_DIR)
    scaler = base.scaler

    def batch(a):
        return build_batch(a.x, a.base_mean, a.base_std, scaler)

    xt, xv, xc = (batch(arrays[s]) for s in ("train", "val", "calibration"))
    yt, yv = arrays["train"].y, arrays["val"].y
    sim_val_f1 = f1(predict_proba(base, xv), yv)

    model = base.model
    pos_weight = min(MAX_POS_WEIGHT, float((yt == 0).sum()) / max(1, int((yt == 1).sum())))
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(pos_weight))
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    xt_t, yt_t = torch.from_numpy(xt), torch.from_numpy(yt.astype(np.float32))
    xv_t, yv_t = torch.from_numpy(xv), torch.from_numpy(yv.astype(np.float32))
    gen = torch.Generator().manual_seed(SEED)

    def val_loss() -> float:
        model.eval()
        with torch.no_grad():
            return float(loss_fn(model(xv_t)[0], yv_t))

    # epoch 0 (the simulation weights) is a candidate too: fine-tuning has to beat it on val
    best = val_loss()
    best_state, best_epoch = {k: v.clone() for k, v in model.state_dict().items()}, 0
    history = [{"epoch": 0, "val_loss": best}]
    for epoch in range(1, EPOCHS + 1):
        model.train()
        perm = torch.randperm(len(xt_t), generator=gen)
        total = 0.0
        for i in range(0, len(perm), BATCH):
            idx = perm[i : i + BATCH]
            opt.zero_grad()
            loss = loss_fn(model(xt_t[idx])[0], yt_t[idx])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += float(loss) * len(idx)
        v = val_loss()
        history.append({"epoch": epoch, "train_loss": total / len(perm), "val_loss": v})
        if v < best:
            best, best_epoch = v, epoch
            best_state = {k: t.clone() for k, t in model.state_dict().items()}
    model.load_state_dict(best_state)
    model.eval()

    lab_val_f1 = f1(predict_proba(base, xv), yv)  # base.model now holds the fine-tuned weights
    use_live = lab_val_f1 > sim_val_f1
    OUT.mkdir(parents=True, exist_ok=True)
    calibration = None
    try:
        calibration = fit_conformal(predict_proba(base, xc), arrays["calibration"].y)
        test = window_arrays(load_split(DATA, "test", topo), topo, cfg, graph).usable()
        cov = empirical_coverage(predict_proba(base, batch(test)), test.y, calibration)
        calibration = replace(
            calibration,
            measured_coverage=cov["coverage"],
            test_windows=cov["windows"],
            coverage_by_class=cov["by_class"],
            mean_width=cov["mean_width"],
        )
        (OUT / "calibration.json").write_text(json.dumps(calibration.to_dict(), indent=2))
    except CalibrationError as e:
        (OUT / "calibration.json").unlink(missing_ok=True)
        print("calibration not possible:", e)
    for extra in ("aux_rf.joblib", "metric_graph.json"):  # explanations still from simulator data
        shutil.copyfile(DEFAULT_MODEL_DIR / extra, OUT / extra)
    meta = save_artifacts(
        OUT,
        model,
        scaler,
        {
            "seed": SEED,
            "created_note": "simulation GRU fine-tuned on the lab train split; CPU",
            "base_model": base.model_id,
            "use_live": use_live,
            "aux_rf_sha256": base.metadata.get("aux_rf_sha256"),
            "training": {
                "epochs_max": EPOCHS,
                "best_epoch": best_epoch,
                "batch": BATCH,
                "lr": LR,
                "pos_weight": pos_weight,
                "splits": counts,
                "val_f1_simulation_model": sim_val_f1,
                "val_f1_lab_model": lab_val_f1,
                "history": history,
            },
        },
    )
    meta["model_id"] = "gru_lab-" + meta["checkpoint_sha256"][:8]
    (OUT / "metadata.json").write_text(json.dumps(meta, indent=2))
    print(
        f"saved {meta['model_id']}: best epoch {best_epoch}, val F1 sim {sim_val_f1:.3f} vs lab "
        f"{lab_val_f1:.3f}, used for lab sources: {use_live}"
    )
    if calibration:
        print("calibration", calibration.to_dict())
    return 0


if __name__ == "__main__":
    sys.exit(main())
