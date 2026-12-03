# Stage 10 plan: NOTEARS, GraphRAG, real LLM reasoning

Spec: `docs/prompts/stage-10.md`; slides p.9; addendum pages 3-5; `docs/design/INTEGRATION_MAP.md`.

## Interfaces first
- `schemas/causal.py`: `CausalGraphResponse` (edges with weight, stability, votes, agreement; unconfirmed; per-slice and per-fault-context runs; method and priors; agreement with the correlation graph).
- `schemas/diagnosis.py` additions: `EvidenceItem` (id, kind, text, used), `RetrievedContext` (graph nodes and links), `reasoner_model`, `reasoning`, `schema_valid`, `fallback_reason`, `latency_s`, `cached`.

## Files
| Part | Files |
|---|---|
| NOTEARS | `app/causal/notears.py` (solver, masks, bootstrap, voting), `app/causal/graph.py` (build, load, compare), `scripts/build_causal_graph.py`, `backend/models/causal/*.json`, `GET /api/causal-graph` |
| GraphRAG | `app/diagnosis/graphrag.py`, migration 0006 (`kg_nodes`, `kg_edges`), `config/lab_incidents.json` from `scripts/build_lab_incidents.py` (train, val, calibration sessions only; test sessions stay held out) |
| Reasoner | `app/diagnosis/evidence.py` (E1.. items), `llm.py` (structured output, budget, retry, cache, auto provider), runtime runs hosted diagnosis outside the pipeline lock, `scripts/ollama.ps1` |
| Benchmark | `scripts/run_diag_benchmark.py` -> `results/diagnosis_llm.json`; prompt developed on separate dev seeds only |
| UI | Diagnosis (addendum p.3), Intelligence Causal evidence (p.4) and Provenance, Validation diagnosis table and ablation rows (p.5), Sources reasoner card |

## Rules fixed before measuring
- NOTEARS: lambda1 0.02, threshold 0.3, 200 bootstraps, stability level 0.5, kept in at least 2 of 3 slices, seed 42.
- Benchmark rubric is the existing T67 rubric, applied identically to every reasoner.

## Tests
`test_stage10_notears.py` (recover a known DAG with SHD, acyclic, masks, determinism), `test_stage10_graphrag.py`, `test_stage10_llm.py` (unavailable, malformed, injection, off-catalogue, gate decides, budget, cache, async), vitest `stage10.test.tsx`, `e2e:demo` with the real model and with it stopped.
