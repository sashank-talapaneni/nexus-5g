"""Train the CausalAttentionGRU, calibrate it, fit the auxiliary forest and metric graph.

Run (after make_dataset.py), from backend/:
  uv run python ../scripts/train_model.py             # train, choose on val, calibrate
  uv run python ../scripts/train_model.py --measure   # then measure coverage on the test splits

Stage 8: the training data is the easy simulator train split, the hard-family train split and the
lab train sessions, plus a noisier copy with missing runs (train only). Two network widths are
trained and one is chosen on the val splits by alert F1 through the real engine. Conformal
calibration uses the easy, hard and lab calibration splits. No test split influences a choice;
`--measure` only writes the measured coverage into calibration.json.
Reproducible: seed 42, CPU. Artifacts go to backend/models/gru_v2/ (gru_v1 is kept unchanged).
"""

import argparse
import json
import random
import shutil
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import torch
from torch import nn

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_sla, load_topology  # noqa: E402
from app.detect import evalkit as ek  # noqa: E402
from app.lab.dataset import load_split, window_arrays  # noqa: E402
from app.ml import aux_rf  # noqa: E402
from app.ml import dataset as ds  # noqa: E402
from app.ml.artifacts import DEFAULT_MODEL_DIR, load_artifacts, save_artifacts  # noqa: E402
from app.ml.calibration import (  # noqa: E402
    ConformalCalibration,
    empirical_coverage,
    fit_conformal,
)
from app.ml.features import Scaler, build_batch  # noqa: E402
from app.ml.metric_graph import graph_from_arrays, save_graph  # noqa: E402
from app.ml.model import CausalAttentionGRU  # noqa: E402
from app.ml.scorer import GruScorer, load_model_status, predict_proba  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

SEED = 42
EPOCHS = 14
BATCH = 512
LR = 2e-3
HIDDEN = (48, 64)
AUG_SHARE = 0.5  # share of train windows that get a degraded copy
AUG_NOISE = 1.5  # largest extra noise, in baseline standard deviations
AUG_MISSING = 0.10  # chance per window and metric of a missing run
WARM_TICKS = 30
OUT = DEFAULT_MODEL_DIR
DATASET = ROOT / "results" / "dataset"
LAB = ROOT / "data" / "lab"


def seed_everything() -> None:
    random.seed(SEED)
    np.random.seed(SEED)
    torch.manual_seed(SEED)
    torch.set_num_threads(8)


def load(split: str) -> ds.Arrays:
    return ds.Arrays.load(DATASET / f"{split}.npz").usable()


def lab(split: str) -> ds.Arrays:
    topo = load_topology()
    return window_arrays(
        load_split(LAB, split, topo), topo, load_scoring(), DependencyGraph(topo)
    ).usable()


def augment(a: ds.Arrays, rng: np.random.Generator) -> ds.Arrays:
    """A degraded copy of some train windows: extra noise and short runs of missing values."""
    pick = np.flatnonzero(rng.random(len(a.y)) < AUG_SHARE)
    mask = np.zeros(len(a.y), bool)
    mask[pick] = True
    out = a.select(mask)
    x = out.x.astype(np.float64)
    n, steps, metrics = x.shape
    level = rng.uniform(0.0, AUG_NOISE, size=(n, 1, 1))
    x += level * out.base_std[:, None, :] * rng.standard_normal(x.shape)
    x = np.maximum(x, 0.0)
    lost = rng.random((n, metrics)) < AUG_MISSING
    start = rng.integers(0, steps, size=(n, metrics))
    length = rng.integers(2, 7, size=(n, metrics))
    t = np.arange(steps)[None, :, None]
    run = (t >= start[:, None, :]) & (t < (start + length)[:, None, :]) & lost[:, None, :]
    x[run] = np.nan
    out.x = x.astype(np.float32)
    return out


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


def fit(hidden: int, xt, yt, xv, yv, t0) -> tuple[CausalAttentionGRU, float, list]:
    seed_everything()
    model = CausalAttentionGRU(hidden=hidden)
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
    loss_fn = nn.BCEWithLogitsLoss()
    xt_t, yt_t = torch.from_numpy(xt), torch.from_numpy(yt.astype(np.float32))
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
        y = yv.astype(float)
        vloss = float(-np.mean(y * np.log(pv + 1e-7) + (1 - y) * np.log(1 - pv + 1e-7)))
        history.append(
            {
                "epoch": epoch + 1,
                "train_loss": total / len(perm),
                "val_loss": vloss,
                **metrics(pv, yv),
            }
        )
        print(hidden, history[-1], f"{time.time() - t0:.0f}s", flush=True)
        if vloss < best:
            best, best_state = vloss, {k: v.clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return model, best, history


# ---- choosing on val: alerts through the real engine ----------------------------------------
_CTX: dict = {}


def _init(directory: str) -> None:
    torch.set_num_threads(1)
    topo, cfg = load_topology(), load_scoring()
    status = load_model_status(Path(directory))
    _CTX.update(
        topo=topo,
        cfg=cfg,
        sla=load_sla(),
        graph=DependencyGraph(topo),
        scorer=GruScorer(status.loaded, status.calibration, cfg),
    )


def _run(sc: ek.EvalScenario):
    r = ek.run_scenario(
        sc,
        _CTX["topo"],
        _CTX["cfg"],
        _CTX["sla"],
        _CTX["graph"],
        with_threshold=False,
        scorer=_CTX["scorer"],
    )
    return [(x.tick, x.positive, x.ignore, x.alert_active) for x in r.records]


def val_alerts(directory: Path) -> dict:
    """Tick F1 and false-positive rate on the easy and hard val scenarios."""
    topo = load_topology()
    out = {}
    with ProcessPoolExecutor(8, initializer=_init, initargs=(str(directory),)) as ex:
        for name in ("val", "hard_val"):
            tp = fp = fn = tn = 0
            for records in ex.map(_run, ds.split_scenarios(name, topo), chunksize=2):
                for tick, positive, ignore, alert in records:
                    if tick < WARM_TICKS or ignore:
                        continue
                    tp += positive and alert
                    fn += positive and not alert
                    fp += (not positive) and alert
                    tn += not (positive or alert)
            out[name] = {"f1": 2 * tp / (2 * tp + fp + fn), "fpr": fp / (fp + tn)}
    return out


def train() -> None:
    t0 = time.time()
    seed_everything()
    parts = {
        "train": [load("train"), load("hard_train"), lab("train")],
        "val": [load("val"), load("hard_val")],
        "calibration": [load("calibration"), load("hard_calibration"), lab("calibration")],
    }
    names = {
        "train": ("easy", "hard", "lab"),
        "val": ("easy", "hard"),
        "calibration": ("easy", "hard", "lab"),
    }
    counts = {s: dict(zip(names[s], (len(a.y) for a in p), strict=True)) for s, p in parts.items()}
    clean = ds.Arrays.concat(parts["train"])
    extra = augment(clean, np.random.default_rng(SEED))
    train_set = ds.Arrays.concat([clean, extra])
    counts["train"]["augmented_copy"] = len(extra.y)
    val, cal = ds.Arrays.concat(parts["val"]), ds.Arrays.concat(parts["calibration"])
    print(counts, flush=True)
    scaler = Scaler.fit(clean.x)
    xt = build_batch(train_set.x, train_set.base_mean, train_set.base_std, scaler)
    xv = build_batch(val.x, val.base_mean, val.base_std, scaler)
    print(f"features built in {time.time() - t0:.0f}s", flush=True)

    candidates = {}
    work = Path(tempfile.mkdtemp(prefix="nexus-gru-"))
    for hidden in HIDDEN:
        model, best, history = fit(hidden, xt, train_set.y, xv, val.y, t0)
        d = work / f"gru_{hidden}"
        save_artifacts(d, model, scaler, {})
        alerts = val_alerts(d)
        score_ = (alerts["val"]["f1"] + alerts["hard_val"]["f1"]) / 2
        candidates[hidden] = (score_, model, best, history, alerts)
        print(hidden, "val alerts", alerts, f"{time.time() - t0:.0f}s", flush=True)
    shutil.rmtree(work, ignore_errors=True)
    hidden = max(candidates, key=lambda h: candidates[h][0])
    _, model, best, history, alerts = candidates[hidden]
    print("chosen hidden", hidden, flush=True)

    pc = score(model, build_batch(cal.x, cal.base_mean, cal.base_std, scaler))
    cal_fit = fit_conformal(pc, cal.y)
    for name, a in zip(names["val"], parts["val"], strict=True):
        p = score(model, build_batch(a.x, a.base_mean, a.base_std, scaler))
        print(f"coverage on {name} val", empirical_coverage(p, a.y, cal_fit), flush=True)

    rng = np.random.default_rng(SEED)
    sub = rng.choice(len(clean.y), size=min(60000, len(clean.y)), replace=False)
    feats = aux_rf.batch_summary(clean.x[sub], clean.base_mean[sub], clean.base_std[sub])
    rf = aux_rf.train_rf(feats, clean.y[sub], SEED)
    OUT.mkdir(parents=True, exist_ok=True)
    rf_hash = aux_rf.save_rf(rf, OUT)
    test = load("test")
    rf_test = metrics(
        rf.predict_proba(aux_rf.batch_summary(test.x, test.base_mean, test.base_std))[:, 1], test.y
    )

    # the correlation graph stays on the easy train split, so it is comparable with gru_v1's
    topo = load_topology()
    easy = parts["train"][0]
    edges = graph_from_arrays(easy, topo, load_scoring().heuristic.bad_direction)
    slices = sorted({n.slice_id for n in topo.nodes})
    save_graph(
        OUT / "metric_graph.json",
        edges,
        {"built_from": "train split", "windows": int(len(easy.y)), "slices": slices},
    )
    (OUT / "calibration.json").write_text(json.dumps(cal_fit.to_dict(), indent=2))
    manifest = json.loads((ROOT / "results" / "dataset_manifest.json").read_text())
    meta = save_artifacts(
        OUT,
        model,
        scaler,
        {
            "seed": SEED,
            "created_note": "trained from scratch on easy, hard and lab train data; CPU",
            "training": {
                "epochs_run": EPOCHS,
                "batch": BATCH,
                "lr": LR,
                "hidden_candidates": {
                    str(h): {"val_alerts": c[4], "best_val_loss": c[2]}
                    for h, c in candidates.items()
                },
                "chosen_hidden": hidden,
                "best_val_loss": best,
                "history": history,
                "windows": counts,
                "augmentation": {
                    "share": AUG_SHARE,
                    "noise_in_baseline_std": AUG_NOISE,
                    "missing_run_chance": AUG_MISSING,
                },
                "splits": {
                    k: manifest[k]
                    for k in [*ds.SPLIT_SEEDS, "hard_train", "hard_val", "hard_calibration"]
                },
                "lab_splits": ["train", "calibration"],
                "label_rule": "node window positive when injected intensity >= "
                f"{manifest['positive_intensity']} at the last tick; negative when < "
                f"{manifest['negative_intensity']} at the last tick; others excluded",
            },
            "aux_rf_sha256": rf_hash,
            "aux_rf_test": rf_test,
        },
    )
    print("saved", meta["model_id"], cal_fit.to_dict())
    print(f"done in {time.time() - t0:.0f}s")


def measure() -> None:
    """Coverage and width of the stored calibration on the easy and hard test splits."""
    loaded = load_artifacts(OUT)
    cal: ConformalCalibration = loaded.calibration
    result = {}
    for name, split in (("easy", "test"), ("hard", "hard_test")):
        a = load(split)
        p = score(loaded.model, build_batch(a.x, a.base_mean, a.base_std, loaded.scaler))
        result[name] = empirical_coverage(p, a.y, cal)
        print(name, result[name])
    easy = result["easy"]
    cal = replace(
        cal,
        measured_coverage=easy["coverage"],
        test_windows=easy["windows"],
        coverage_by_class=easy["by_class"],
        mean_width=easy["mean_width"],
    )
    (OUT / "calibration.json").write_text(json.dumps(cal.to_dict(), indent=2))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--measure", action="store_true")
    if ap.parse_args().measure:
        measure()
    else:
        train()
