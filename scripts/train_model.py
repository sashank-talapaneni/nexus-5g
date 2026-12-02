"""Train the CausalAttentionGRU, calibrate it, fit the auxiliary forest and metric graph (Stage 4).

Run (after make_dataset.py):  cd backend; uv run python ../scripts/train_model.py
Reproducible: seed 42, CPU, fixed thread count. Artifacts go to backend/models/gru_v1/:
model.pt, scaler.json, metadata.json (with SHA-256 hashes), calibration.json, aux_rf.joblib,
metric_graph.json. Training uses the train split, early stopping uses val, conformal uses the
calibration split, and coverage is measured on the held-out test split (never used to tune).
"""

import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import (
    load_scoring,  # noqa: E402
    load_topology,  # noqa: E402
)
from app.ml import aux_rf  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR, save_artifacts  # noqa: E402
from app.ml.calibration import empirical_coverage, fit_conformal  # noqa: E402
from app.ml.dataset import SPLIT_SEEDS, Arrays  # noqa: E402
from app.ml.features import Scaler, build_batch  # noqa: E402
from app.ml.metric_graph import graph_from_arrays, save_graph  # noqa: E402
from app.ml.model import CausalAttentionGRU  # noqa: E402
from app.ml.scorer import predict_proba  # noqa: E402

SEED = 42
EPOCHS = 14
BATCH = 512
LR = 2e-3
OUT = DEFAULT_MODEL_DIR


def seed_everything() -> None:
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(4)


def load(split: str) -> Arrays:
    return Arrays.load(ROOT / "results" / "dataset" / f"{split}.npz").usable()


def metrics(p: np.ndarray, y: np.ndarray, thr: float = 0.5) -> dict:
    pred = p >= thr
    tp = int((pred & (y == 1)).sum())
    fp = int((pred & (y == 0)).sum())
    fn = int((~pred & (y == 1)).sum())
    pr = tp / (tp + fp) if tp + fp else 0.0
    rc = tp / (tp + fn) if tp + fn else 0.0
    return {"precision": pr, "recall": rc, "f1": 2 * pr * rc / (pr + rc) if pr + rc else 0.0}


class _Loaded:
    """Just enough of LoadedModel for predict_proba during training."""

    def __init__(self, model):
        self.model = model


def score(model, x: np.ndarray) -> np.ndarray:
    model.eval()
    out = []
    for i in range(0, len(x), 4096):
        out.append(predict_proba(_Loaded(model), x[i : i + 4096]))
    return np.concatenate(out)


def main() -> None:
    seed_everything()
    t0 = time.time()
    train, val, cal, test = (load(s) for s in ("train", "val", "calibration", "test"))
    print(
        {
            s: len(a.y)
            for s, a in zip(("train", "val", "cal", "test"), (train, val, cal, test), strict=True)
        }
    )
    scaler = Scaler.fit(train.x)
    xt = build_batch(train.x, train.base_mean, train.base_std, scaler)
    xv = build_batch(val.x, val.base_mean, val.base_std, scaler)
    print(f"features built in {time.time() - t0:.0f}s", flush=True)

    model = CausalAttentionGRU()
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
    loss_fn = nn.BCEWithLogitsLoss()
    xt_t, yt_t = torch.from_numpy(xt), torch.from_numpy(train.y.astype(np.float32))
    best, best_state, history = 1e9, None, []
    g = torch.Generator().manual_seed(SEED)
    for epoch in range(EPOCHS):
        model.train()
        perm = torch.randperm(len(xt_t), generator=g)
        total = 0.0
        for i in range(0, len(perm), BATCH):
            idx = perm[i : i + BATCH]
            opt.zero_grad()
            logits, _ = model(xt_t[idx])
            loss = loss_fn(logits, yt_t[idx])
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            total += float(loss) * len(idx)
        sched.step()
        pv = score(model, xv)
        yv = val.y.astype(float)
        vloss = float(-np.mean(yv * np.log(pv + 1e-7) + (1 - yv) * np.log(1 - pv + 1e-7)))
        m = metrics(pv, val.y)
        history.append(
            {"epoch": epoch + 1, "train_loss": total / len(perm), "val_loss": vloss, **m}
        )
        print(history[-1], f"{time.time() - t0:.0f}s", flush=True)
        if vloss < best:
            best, best_state = vloss, {k: v.clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)

    # ---- conformal calibration on the calibration split, coverage on the test split ----------
    xc = build_batch(cal.x, cal.base_mean, cal.base_std, scaler)
    xs = build_batch(test.x, test.base_mean, test.base_std, scaler)
    pc, ps = score(model, xc), score(model, xs)
    cal_fit = fit_conformal(pc, cal.y)
    cov = empirical_coverage(ps, test.y, cal_fit)
    from dataclasses import replace  # noqa: PLC0415

    cal_fit = replace(
        cal_fit,
        measured_coverage=cov["coverage"],
        test_windows=cov["windows"],
        coverage_by_class=cov["by_class"],
        mean_width=cov["mean_width"],
    )

    # ---- auxiliary random forest (explains itself, not the GRU) --------------------------------
    rng = np.random.default_rng(SEED)
    sub = rng.choice(len(train.y), size=min(60000, len(train.y)), replace=False)
    feats = aux_rf.batch_summary(train.x[sub], train.base_mean[sub], train.base_std[sub])
    rf = aux_rf.train_rf(feats, train.y[sub], SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    rf_hash = aux_rf.save_rf(rf, OUT)
    ftest = aux_rf.batch_summary(test.x, test.base_mean, test.base_std)
    rf_test = metrics(rf.predict_proba(ftest)[:, 1], test.y)

    # ---- metric graph from the training split (worsening-direction z per slice) ----------------
    topo = load_topology()
    scoring = load_scoring()
    edges = graph_from_arrays(train, topo, scoring.heuristic.bad_direction)
    slices = sorted({n.slice_id for n in topo.nodes})
    save_graph(
        OUT / "metric_graph.json",
        edges,
        {"built_from": "train split", "windows": int(len(train.y)), "slices": slices},
    )

    (OUT / "calibration.json").write_text(json.dumps(cal_fit.to_dict(), indent=2))
    manifest = json.loads((ROOT / "results" / "dataset_manifest.json").read_text())
    meta = save_artifacts(
        OUT,
        model,
        scaler,
        {
            "seed": SEED,
            "created_note": "trained from scratch on simulator data; CPU",
            "training": {
                "epochs_run": EPOCHS,
                "batch": BATCH,
                "lr": LR,
                "best_val_loss": best,
                "history": history,
                "splits": {k: manifest[k] for k in SPLIT_SEEDS},
                "label_rule": "node window positive when injected intensity >= "
                f"{manifest['positive_intensity']} at the last tick; negative when < "
                f"{manifest['negative_intensity']} at the last tick; others excluded",
            },
            "aux_rf_sha256": rf_hash,
            "aux_rf_test": rf_test,
        },
    )
    print("saved", meta["model_id"], "calibration", cal_fit.to_dict(), "rf_test", rf_test)
    print(f"done in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
