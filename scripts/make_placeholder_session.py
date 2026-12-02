"""Write the placeholder Open5GS session (real file format, synthetic values, clearly marked).

Run from backend/: uv run python ../scripts/make_placeholder_session.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.ingest.open5gs import write_placeholder_session  # noqa: E402

out = Path(__file__).resolve().parents[1] / "fixtures" / "open5gs_session.jsonl"
n = write_placeholder_session(out)
print(f"wrote {n} placeholder samples to {out} (NOT a real capture)")
