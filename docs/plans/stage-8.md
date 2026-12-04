# Stage 8 plan: hardening and the three missed marks

Save point: `save-before-8`. Pass marks, easy test seeds and the lab test split are not touched.

## 1. Hard scenario family (`backend/app/sim/hard.py`)
- `HardSimulator(Simulator)`: measurement noise x2 or x3, missing-data bursts, baseline drift. The easy
  simulator stays byte-identical.
- `detect/evalkit.make_hard_scenarios`: slow onsets, two overlapping faults on different slices, more
  downstream-looks-worse cases. Own seeds: dev 21001, train 20101-20103, val 20104, calibration 20105-20106,
  test 29001-29003, forecast 29101-29103.
- Definition is frozen (committed) before any model is evaluated on its test seeds.
- Tests: determinism, easy simulator unchanged, seed sets disjoint, labels cover both faults.

## 2. GRU (`scripts/train_model.py` -> `backend/models/gru_v2/`)
- Train = easy + hard + lab train; val = easy + hard val; calibration = easy + hard + lab calibration.
- Noise and missing-value augmentation on train only. Choices made on val only. `gru_v1` stays for comparison.
- Lab model re-fine-tuned from the new base (`train_lab.py`), measured by `eval_lab.py`.
- `eval_model.py` reports easy and hard, for the old and new checkpoint.

## 3. Time to breach (`app/ml/forecast.py`)
- Developed on dev seeds only; final numbers on fresh seeds 9501-9503 (easy) and 29101-29103 (hard).
  The previous set 9101-9103 is also reported.

## 4. Injection to audit
- Profile stages. Provisional offline diagnosis at the earliest safe point (held while a competing signal is
  still developing), no action until the 15 s re-check, which appends a second linked audit record.
- Guard developed on dev seeds 7101+; the 30 held-out incidents are run once.

## 5. Uncertainty
- Interval width per set; gate test with an injected wide interval.

## 6. Reporting
- `run_benchmarks.py` writes easy, hard and lab values per mark; Validation page follows addendum page 5;
  Intelligence Uncertainty and Forecast tabs show all three sets. Audit tab shows linked provisional and
  confirmed rows. Docs, tests, Playwright (`e2e:demo` and the rest), screenshots.
