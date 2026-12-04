# Dataset (Stage 4)

Everything here is **simulator data** (T0, T23). It shows the system works on the simulator, not on real 5G networks.

## Source
`backend/app/sim` (seeded, 12 nodes, 5 fault generators). Scenarios come from `app/detect/evalkit.make_scenarios`: every (fault kind, node) pair once per seed, with seed-derived severity (0.45 to 1.0), start tick (30 to 38), duration (40 to 70 ticks), and downstream gain, plus healthy runs. Tick interval is 5 s.

Regenerate: `cd backend; uv run python ../scripts/make_dataset.py` (writes `results/dataset/*.npz`, not committed; `results/dataset_manifest.json` is committed).

## Samples
One sample is one node window at one tick, recorded by the real `DetectionEngine` (hook `window_hook`), so training sees exactly what serving sees:
- `x`: raw window, 12 steps by 6 metrics in canonical units (T5), order cpu, memory, latency_ms, packet_loss, throughput_mbps, prb_utilization. Missing values stay NaN.
- the node's quiet-baseline mean and std at that moment (the engine's rolling baseline, 20-tick warm-up).
- a label, node, scenario, tick and fault kind.

Units: cpu, memory, packet_loss, prb_utilization are fractions 0-1; latency_ms in ms; throughput_mbps in Mbps.

## Labels
From the injected intensity `s = severity x envelope x propagation factor`, the same number the simulator applies to that node at that tick:
- **1** if `s >= 0.25` at the window's last tick (the node shows the fault or a propagated symptom).
- **0** if `s < 0.05` at the last tick (clean now, even if the window still holds older fault samples).
- **excluded** in between (ramp edges). Excluded windows are not used for training, calibration or window-level metrics.

Detection is also evaluated at tick level through the real alert engine (see `docs/EVALUATION_LOG.md`); there a tick is positive while a fault is active and ticks in the ramp-down tail are ignored.

## Splits (scenario level, T23)
A split is a set of seeds and every scenario's seed derives from its split seed, so no scenario, and therefore no window, is in two splits.

| Split | Seeds | Scenarios (faulted / healthy) | Labelled windows (positive / negative) | Used for |
|---|---|---|---|---|
| train | 101-103 | 189 (180 / 9) | 33,290 / 121,526 | fit GRU, scaler, forest, metric graph |
| val | 104 | 63 (60 / 3) | 10,767 / 40,231 | early stopping |
| calibration | 105-106 | 126 (120 / 6) | 22,240 / 80,729 | split conformal (102,969 usable windows) |
| test | 9001-9003 | 183 (180 / 3) | 31,356 / 114,363 | held-out evaluation and coverage only |

Total 561 scenarios. Test seeds are the Stage 2 held-out seeds (T43) and were never used for tuning.

## Hard family (Stage 8, T93)

The easy family above is unchanged. `app/sim/hard.py` and `detect/evalkit.make_hard_scenarios` add a second, harder one:

- measurement noise 2x or 3x (the underlying fault effects are unchanged),
- bursts of missing values: 1 to 3 metrics of a node for 2 to 6 ticks, starting with probability 0.01 to 0.04 per node and tick (healthy scenarios 0.02), recorded as `null` with quality `unavailable`,
- baseline drift of CPU, memory, latency and PRB utilisation, up to 5 to 20% by tick 120,
- slow onsets: about half the faults ramp up over 8 to 30 ticks,
- overlap: about half the scenarios add a second fault on a node of another slice while the first is running,
- stronger downstream symptoms, so a downstream node more often looks worse than the true source.

Seeds: development 21001, train 20101-20103, val 20104, calibration 20105-20106, test 29001-29003, forecast 29101-29103. The family was committed before any model was run on its test seeds and has not been changed since. With two faults a window is positive if either one reaches the intensity threshold, and localisation is counted per injected fault.

| Split | Seeds | Scenarios (faulted / healthy) | Labelled windows (positive / negative) | Used for |
|---|---|---|---|---|
| hard_train | 20101-20103 | 189 (180 / 9) | 49,534 / 116,877 | also used to fit the GRU |
| hard_val | 20104 | 63 (60 / 3) | 15,315 / 39,933 | early stopping and width choice |
| hard_calibration | 20105-20106 | 126 (120 / 6) | 32,909 / 79,124 | split conformal |
| hard_test | 29001-29003 | 183 (180 / 3) | 51,302 / 107,966 | held-out evaluation only |

The current model (`gru_v2`) is trained on the easy, hard and lab train splits plus an augmented copy of half of the simulated windows (extra noise and missing runs), and calibrated on the easy, hard and lab calibration splits (`scripts/train_model.py`). It is still a simulator: harder, but not real data.

## Limits
The same 60 (kind, node) pairs recur in every split with different severity, timing and noise, so the test set does not contain unseen fault kinds or an unseen topology. Both families share the same simulator structure (the easy one is easy and deterministic), so scores are higher than real data would give.

## Lab data (Stage 9): `data/lab/`

Real captures from the Open5GS + UERANSIM lab (docs/LAB_SETUP.md): software 5G with a simulated radio on one laptop, not a physical network. Faults are real processes and link settings with ground truth. Record with `powershell -File scripts\lab\capture.ps1` (about 3.5 hours, resumable).

**Files.** One `LAB-<nnn>-<fault>-<node>.jsonl.gz` per session (format 2, docs/OPEN5GS_METRICS.md; the header holds `session_id`, `split`, `ground_truth`) and `manifest.json` with the plan. 48 samples at 5 s: 30 healthy, 12 with the fault, 6 recovery. Healthy sessions have no ground truth.

**Splits** are whole sessions, fixed by seed 42 before recording (T72), so no window of a session is in two splits.

| Split | Sessions | Use |
|---|---|---|
| train | 16 (15 faulted, 1 healthy) | fine-tune the GRU |
| val | 6 (5, 1) | early stopping and choosing which model serves lab sources |
| calibration | 11 (10, 1) | split conformal |
| test | 12 (10, 2) | reported once; never used to choose anything |

**Labels** (T73, `app/lab/dataset.py`): positive is the injected node while the fault is on, after its first sample; the first fault sample, other nodes the fault is expected to reach (severity x topology factor >= 0.05) and 4 recovery samples are excluded; the rest are negative. Windows start after the engine's 24-sample warm-up.

**A fault can outlast its injection.** Loss on a gNB's radio side can drop the UE, and traffic then stays at zero past the end of the session (LAB-018). The healthy lead-in of every session was checked for user traffic (T79); the tail was not required to recover.

**Limits.** 45 short sessions, one machine, one traffic pattern, one fault at a time; each fault type appears on only two test nodes. Numbers from it have wide uncertainty.
