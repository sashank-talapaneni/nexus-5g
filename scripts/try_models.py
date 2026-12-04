"""Measure local models on DEVELOPMENT incidents only, to choose one and to develop the prompt.

Uses simulator seeds from 7101 (20 cases), never the benchmark's held-out seeds (9101+) or lab test sessions.

Run:  cd backend; uv run python ../scripts/try_models.py qwen2.5:3b llama3.2:3b
"""

import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.bench import diagnosis as bench  # noqa: E402
from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.diagnosis.kb import KnowledgeBase  # noqa: E402
from app.diagnosis.llm import OllamaProvider  # noqa: E402
from app.schemas.enums import FaultType  # noqa: E402

DEV_SEED = 7101
N = 20


def dev_cases(node_ids: list[str]) -> list[bench.BenchCase]:
    rng = random.Random("dev-incidents")
    faults = list(FaultType)
    return [
        bench.BenchCase(
            id=f"DEV-{i + 1:02d}",
            seed=DEV_SEED + i,
            fault=faults[i % len(faults)],
            node=rng.choice(node_ids),
            severity=round(rng.uniform(0.45, 1.0), 3),
            gain=rng.choice(bench.GAINS),
        )
        for i in range(N)
    ]


def main() -> None:
    models = sys.argv[1:] or ["qwen2.5:3b"]
    topology, scoring, kb = load_topology(), load_scoring(), KnowledgeBase()
    cases = dev_cases([n.id for n in topology.nodes])
    for model in models:
        provider = OllamaProvider("http://127.0.0.1:11434", model, budget_s=240)
        provider.warm_up()
        print(f"\n== {model}")
        rows, times = [], []
        for case in cases:
            started = time.perf_counter()
            row = bench.run_case(case, topology, scoring, kb, provider=provider)
            times.append(time.perf_counter() - started)
            rows.append(row)
            print(
                f"{case.fault.value:16} {case.node:9} -> {row.get('diagnosed_fault')!s:16} "
                f"{row.get('diagnosed_node')!s:9} {row.get('action_taken')!s:18} "
                f"cause={row['cause']!s:5} ev={row['evidence']!s:5} valid={row.get('schema_valid')!s:5} "
                f"{times[-1]:5.1f}s {row.get('provider_label')}"
            )
        times.sort()
        print(
            f"cause {sum(r['cause'] for r in rows)}/{N}, evidence {sum(r['evidence'] for r in rows)}/{N},"
            f" action {sum(r['action'] for r in rows)}/{N}; median {times[N // 2]:.1f}s, max {times[-1]:.1f}s"
        )


if __name__ == "__main__":
    main()
