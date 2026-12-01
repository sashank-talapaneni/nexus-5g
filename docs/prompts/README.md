# Prompt pack

In Claude Code type the command. Each prompt is complete and self-contained; Claude does not need anything else from you.

| Order | Command | What it builds |
|---|---|---|
| 1 | `/stage 0a` | Backend skeleton, contracts, CI |
| 2 | `/stage 0b` | Frontend shell, all six pages (design match) |
| 3 | `/stage 1` | Simulator, storage, streaming, live Dashboard |
| 4 | `/stage 2` | Scoring, alerts, localisation, Topology page |
| 5 | `/stage 3` | Diagnosis, safety gate, simulation, audit (Demos A and B work) |
| 6 | `/stage 4` | GRU, conformal, causal evidence, forecasting |
| 7 | `/stage 5` | 3D twin, provenance, uploads, Observatory, optional LLM |
| 8 | `/stage 6` | Open5GS adapter, recorded session, lab guide |
| 9 | `/stage 7` | Tests, benchmarks, docs, final proof |

Also:
- `/audit` after each stage: independent check of everything claimed so far.
- `/resume` after a usage limit, a break, or a new chat.

If `/stage` does not appear, run `scripts\prompt.ps1 <name>` (for example `scripts\prompt.ps1 stage-1`), which copies the prompt to your clipboard; paste it into Claude Code.
