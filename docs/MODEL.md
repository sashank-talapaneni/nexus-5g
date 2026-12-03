# Model (Stage 4)

## What it is
`CausalAttentionGRU` (`backend/app/ml/model.py`): a **GRU with temporal attention**. A 2-layer GRU (hidden 48) reads a 12-step window of one node, then 4-head temporal self-attention with a causal mask (a step sees itself and earlier steps only), a residual connection with LayerNorm, and a sigmoid head on the last step. "Causal" refers to that mask, not to causal inference.

It does **no graph message passing**: each node window is scored on its own. Topology enters only through localisation and the dependency graph, not the network.

## Input (18 channels per step, order saved in the checkpoint metadata)
1. `z_<metric>` x6: deviation from the node's quiet baseline, `asinh(z / 5)`.
2. `raw_<metric>` x6: raw canonical value, standardised by the scaler fitted on training windows.
3. `mask_<metric>` x6: 1 where a value exists.

Missing values are forward-filled for at most 2 steps (model input only, never stored or shown), then become 0 with mask 0. Nothing is invented in the data itself (T6).

## Training
Train split only (see `docs/DATASET.md`), BCE loss, Adam lr 2e-3 with cosine decay, batch 512, 14 epochs, best validation loss kept, seed 42, CPU, PyTorch 2.5.1 (CPU build, pinned, T29). Command: `cd backend; uv run python ../scripts/train_model.py`.

## Artifacts (`backend/models/gru_v1/`)
`model.pt` (state dict), `scaler.json`, `metadata.json` (hyperparameters, feature and channel order, window length, splits, training history, SHA-256 of checkpoint and scaler), `calibration.json`, `aux_rf.joblib`, `metric_graph.json`. The loader (`app/ml/artifacts.py`) refuses the model if a file is missing, a hash differs, the feature order or window length differs from the code, or the weights do not load. It then falls back to `heuristic_fallback`, shown in the API (`/api/model`) and UI with the reason. Checkpoint loading uses `weights_only=True`; the forest pickle is loaded only after its hash matches.

## Mechanisms
`temporal_gru` when the model scores a window; `heuristic_fallback` when the checkpoint is unusable, or for a single window the GRU cannot score (no baseline yet, fewer than 3 metrics with at least 8 values). Each prediction carries its own mechanism, model id and calibration status. `mlp_checkpoint` is not implemented.

## Calibration
Split conformal on `|label - score|`, 90% target, 102,969 calibration windows, `q = 0.00044`. Measured coverage on the held-out test windows: 90.7% (fault class 96.3%, clean class 89.2%). The interval covers the 0/1 window label; it is very narrow (mean width 0.0005) because the model is sharp on this easy simulator. If labels are missing in live use, the last valid calibration is kept and flagged `stale`; missing labels are never treated as healthy.

## Explanations
- Drivers: occlusion (a metric set back to its baseline) per scored window.
- Attention strip: last-step attention over the 12 steps, a hint about focus, not an explanation.
- Auxiliary random forest (60 trees, depth 8) on summary features, with SHAP. SHAP explains **that forest, not the GRU**, and is labelled so.
- Metric graph: linear NOTEARS (below). The older correlation graph is kept only as the comparison (T52, T83). Every edge is a plausible relationship, not causation.

## Lab model (Stage 9, `backend/models/gru_lab/`, `gru_lab-715ee524`)
The simulation GRU fine-tuned on the lab train sessions (`scripts/train_lab.py`: same scaler, class weight 14.2,
learning rate 3e-4, early stopping on lab val, best epoch 33), with log(class weight) then taken off the output
bias (T78). Calibrated on the 11 lab calibration sessions (1,819 windows, q = 0.00017). It serves the lab sources
because it beat the simulation model on lab val (alert F1 0.94 vs 0.80 at the same false-positive rate, window F1
0.83 vs 0.77); simulation sources keep `gru_v1`. Explanations still use the simulator's forest; the metric graph is the lab NOTEARS graph.

On the lab test split it is **not** the best method: the heuristic is slightly better at detection and clearly
better at localisation and diagnosis (EVALUATION_REPORT section 17). Its interval covers 90.0% of test windows
overall but **0% of fault windows**: the marginal guarantee is met only because most windows are healthy.

## Metric graph: linear NOTEARS (`app/causal/`, T83)
Augmented Lagrangian with the acyclicity constraint h(W) = trace(exp(W*W)) - d = 0, L1 0.02, edge threshold 0.3,
200 bootstraps, seed 42, per slice and fault context on baseline deviations. Directions that cannot be physical are
masked. An edge is kept with bootstrap stability >= 0.5 in at least 2 of 3 slices. Outputs are
`models/causal/notears_{simulation,lab}.json` (`scripts/build_causal_graph.py`). On a known test graph the method
recovers it exactly (`test_stage10_notears.py`); on this project's data it agrees only partly with the correlation
graph, and no edge is proven causal.

## Reasoner: incident knowledge graph and local LLM (T84 to T86)
- Knowledge graph: 30 written incidents and 29 real lab incidents (never the test split), with fault, component,
  symptom, action and topology nodes. Retrieval: 3 seeds by symptom-signature similarity, up to 2 graph-expanded,
  plus the one the offline rules cite, and the topology neighbourhood.
- Model: Ollama `qwen2.5:3b` (CPU), temperature 0, seed 42, JSON-schema constrained output, 90 s budget, one retry.
- It sees numbered evidence inside a delimited data block and can only answer with a catalogue action. Its answer
  is validated and checked against the metric rules (T81); on failure the offline rules answer or a person is asked.
- It is not trained or fine-tuned here. Its confidence is not calibrated. Hosted Anthropic and OpenAI providers
  are implemented and tested with injected transports but were never called with a real key.
- Measured results: [EVALUATION_REPORT](EVALUATION_REPORT.md) section 18.

## Limits
`gru_v1` is trained and tested on simulator data only; it learned this topology's fault shapes. The lab model saw 15 faulted lab sessions of software 5G on one laptop. Do not read the scores as evidence for real networks. Risk is a fault-classification score for the current window, not a forecast of future faults.
