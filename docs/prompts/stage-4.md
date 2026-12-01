# Stage 4: real intelligence (roadmap Phases 3, 4, 7)

You are working on NEXUS-5G. Read CLAUDE.md, docs/DECISIONS.md, docs/PROGRESS.md and docs/NEXUS-5G-roadmap.pdf first.

GOAL: replace the heuristic with a trained model, add calibrated uncertainty, causal evidence and forecasting, all behind the existing interfaces. Install PyTorch CPU build and pin it (T29).

1. Dataset: generate labelled data from the simulator with at least 200 scenarios and scenario-level train, validation, calibration and test splits (T23: never split inside a scenario). Document sources, labels, features, units and splits in docs/DATASET.md.
2. Model: CausalAttentionGRU as in T23 (2-layer GRU, temporal multi-head attention, LayerNorm, sigmoid head, window 12), trained on CPU with a reproducible seed. Save the checkpoint, scaler, feature order and metadata JSON together, with a checkpoint hash. Describe it truthfully as a GRU with temporal attention (no graph message passing) in docs/MODEL.md.
3. Model loading with mechanism temporal_gru; if the checkpoint is missing, invalid or there is too little history, fall back to heuristic_fallback with the mechanism clearly shown. Never present a fallback as neural inference.
4. Evaluation on the held-out test split against the threshold baseline and the heuristic: precision, recall, F1, ROC-AUC, false-positive rate and inference latency, overall and per fault type. Targets are in DECISIONS.md Part 4. Write results to docs/EVALUATION_LOG.md and the data to results/*.json. If the GRU does not beat the best baseline by 0.03 F1, say so plainly.
5. Split conformal calibration (T23): at least 1,000 calibration windows, 90% target, measured empirical coverage on the test split (target 87-93%). If labels are missing in live use, keep the last valid calibration and flag it; never treat missing labels as healthy. Attach the interval and calibration status to Predictions.
6. Metric graph from correlation plus direction priors (CPU to latency to loss to throughput) with cross-slice edge voting; mark every edge as a plausible relationship, not causation. Explainability output per incident: risk and mechanism, interval, abnormal metrics and recent changes, relevant edges, evidence source and limits. A metric-change explanation (baseline versus now versus change versus linked evidence). An auxiliary random forest with SHAP, always labelled as explaining the auxiliary model, not the GRU.
7. Forecasting using real timestamps (not sample counts; unavailable if intervals are irregular), trend extrapolation plus heuristic risk, SLA checks from config/sla.yaml, time to breach, preventive action, and the method label. Evaluate against a last-value persistence baseline at +1, +3 and +5 minutes (target at least 10% better) and the time-to-breach accuracy target in Part 4. Do not reuse the detection AUC as forecast evidence.
8. API and OpenAPI updates; Intelligence page wired (Uncertainty, Causal evidence, Forecast, Provenance tabs; the provenance tab can show what exists now, Stage 5 completes it); Dashboard, Diagnosis and the incident bar now show the calibrated interval and the real mechanism.
9. Tests: model loader and fallback, preprocessing order and scaler, calibration coverage logic, graph construction, forecast time handling, and the failure scenarios "missing model checkpoint" and "missing calibration labels".

GATE: a labelled fault produces a risk score from temporal_gru with model identity, interval and alert; detection and coverage numbers are recorded against the Part 4 targets; fallback is labelled; all tests pass. NEXT PROMPT: /stage 5

RUN RULES (apply to this whole run)
- Environment: Windows 11, PowerShell, VS Code, Git for Windows, uv, Node 20. Everything must run natively on Windows. No bash-only scripts. Use `uv run ...` and `npm ...`. Playwright needs `npx playwright install chromium` once.
- Do not ask me questions or wait for approval. All decisions are in docs/DECISIONS.md. If something is truly undecided, choose the best option, add the next T<n> entry with a one-line reason, and continue. Stop only for a decision that cannot be undone and is not covered there.
- First check `git log` and docs/PROGRESS.md. If part of this work is already done, continue from there and do not redo it.
- Write your plan to docs/plans/<stage>.md (files, interfaces, tests), then build straight away. Do not wait for me to approve it.
- Follow docs/DECISIONS.md and docs/NEXUS-5G-roadmap.pdf. For any UI work, match docs/design/NEXUS-5G-screens.pdf: open the relevant page with the Read tool (pages parameter) and compare your result to it.
- Prove it works. Run the tests, start the app, and for UI take Playwright screenshots and actually look at them. Fix what fails. Never say something works unless you ran it.
- Never fake results. Benchmarks use held-out scenarios. If a pass mark in docs/DECISIONS.md Part 4 is missed, improve the system (never the test) and, if still missed, report the real number.
- Commit after each working milestone (small commits, imperative messages, no secrets, do not push). Never leave the repo broken.
- If you are running low on context or hit a usage limit, first update docs/PROGRESS.md (done, in progress, next step, exact commands to resume) and commit.
- When finished: update docs/PROGRESS.md (tick the stage only if its gate is met; add a session-log line), then reply in at most 10 lines: what works, test results with numbers, anything not done, and which prompt to run next.
