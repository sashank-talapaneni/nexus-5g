# Prompt pack (final order)

Everything in the roadmap PDF and the EL slides is in scope. Run each step in a NEW chat in Claude Code:

| Order | Command | What it builds |
|---|---|---|
| 1 | `/stage 7b` | Ablations, performance, coverage, UI latency, clean-clone test |
| 2 | `/audit` | Quick independent check of 7b |
| 3 | `/stage 9` | Real Open5GS + UERANSIM lab in WSL2, live data, lab dataset and evaluation |
| 4 | `/stage 10` | NOTEARS, GraphRAG incident graph, real LLM reasoning (Ollama), diagnosis benchmark |
| 5 | `/stage 8` | Hardening: harder data, lab data in training, fix the three missed targets |
| 6 | `/conform` | Claim-by-claim audit against the roadmap and the EL slides plus integration check; fixes every gap |

Design: docs/design/NEXUS-5G-screens-addendum.pdf and docs/design/INTEGRATION_MAP.md. Also `/resume` after a limit or break. Save points: `save-before-<stage>` and `save-after-<stage>`; undo a bad run with `git reset --hard save-before-<stage>`.
