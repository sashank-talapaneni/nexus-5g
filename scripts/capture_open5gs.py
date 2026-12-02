"""Record a real Open5GS lab session from Prometheus into fixtures/open5gs_session.jsonl.

Run from backend/ while the lab is running (docs/LAB_SETUP.md):
  uv run python ../scripts/capture_open5gs.py --minutes 10
Replays use it with DATA_SOURCE=open5gs_recorded. Writes to a temp name first, so a failed capture
never overwrites the existing fixture.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ingest.open5gs import PrometheusClient, SourceUnavailable, capture_session  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--url", default="http://localhost:9090")
ap.add_argument("--minutes", type=float, default=10.0)
ap.add_argument("--interval", type=float, default=5.0)
ap.add_argument(
    "--out", default=str(Path(__file__).resolve().parents[1] / "fixtures" / "open5gs_session.jsonl")
)
a = ap.parse_args()

out = Path(a.out)
tmp = out.with_suffix(".tmp")
try:
    n = capture_session(
        PrometheusClient(a.url), tmp, duration_s=a.minutes * 60, interval_s=a.interval
    )
except SourceUnavailable as e:
    tmp.unlink(missing_ok=True)
    sys.exit(f"Prometheus not reachable at {a.url}: {e}\nStart the lab first (docs/LAB_SETUP.md).")
tmp.replace(out)
print(f"captured {n} samples to {out}")
