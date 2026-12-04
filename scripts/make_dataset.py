"""Generate the labelled Stage 4 dataset (T23, T51): one npz per split in results/dataset/.

Run:  cd backend; uv run python ../scripts/make_dataset.py
Splits are sets of seeds; a scenario never appears in two splits. Output is reproducible.
"""

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.ml import dataset as ds  # noqa: E402


def main() -> None:
    out = ROOT / "results" / "dataset"
    out.mkdir(parents=True, exist_ok=True)
    manifest: dict = {"positive_intensity": ds.POSITIVE_S, "negative_intensity": ds.NEGATIVE_S}
    for split in [*ds.SPLIT_SEEDS, *(f"hard_{s}" for s in ds.HARD_SPLIT_SEEDS)]:
        t0 = time.time()
        arrays, scenarios = ds.generate_split(split, stride=1)
        arrays.save(out / f"{split}.npz")
        manifest[split] = {
            "seeds": ds.HARD_SPLIT_SEEDS[split.removeprefix("hard_")]
            if split.startswith("hard_")
            else ds.SPLIT_SEEDS[split],
            "scenarios": len(scenarios),
            "faulted_scenarios": sum(1 for s in scenarios if s.fault),
            "healthy_scenarios": sum(1 for s in scenarios if not s.fault),
            "windows_total": int(len(arrays.y)),
            "windows_positive": int((arrays.y == 1).sum()),
            "windows_negative": int((arrays.y == 0).sum()),
            "windows_ambiguous_excluded": int((arrays.y == -1).sum()),
        }
        print(split, manifest[split], f"{time.time() - t0:.0f}s", flush=True)
    (ROOT / "results" / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
