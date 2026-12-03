"""Records the labelled lab dataset into data/lab/ (lab must be up).

Usage (from backend/):  uv run python ../scripts/lab/capture.py [--only N] [--fixture]

The session plan (fault, node, severity, split) is fixed by seed before anything is recorded, so
splits are by whole session and nobody picks them after seeing the data. Already recorded sessions
are skipped, so the script can be re-run after an interruption.
`--fixture` records the short real session committed as fixtures/open5gs_session.jsonl instead.
"""

import argparse
import ctypes
import gzip
import json
import random
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_topology  # noqa: E402
from app.ingest.open5gs import (  # noqa: E402
    FORMAT_VERSION,
    QUERIES,
    PrometheusClient,
    compact,
    map_responses,
)
from app.lab.client import LabAgent, LabUnavailable, ground_truth_from  # noqa: E402
from app.schemas.common import utcnow  # noqa: E402
from app.schemas.enums import DataSource  # noqa: E402
from app.schemas.simulation import InjectRequest  # noqa: E402

OUT = ROOT / "data" / "lab"
PROM = "http://localhost:9090"
AGENT = "http://localhost:9200"
INTERVAL_S = 5.0
LEAD, FAULT, TAIL = 30, 12, 6  # samples: healthy lead-in, fault on, recovery
SETTLE_S = 20.0
MIN_TRAFFIC_MBPS = 0.1  # below this a slice is not carrying user data
MAX_GAP_S = 2 * INTERVAL_S  # a longer hole between samples means the machine or lab stalled
PLAN_SEED = 42
SPLITS = ["train"] * 3 + ["val"] + ["calibration"] * 2 + ["test"] * 2  # per fault type
HEALTHY_SPLITS = ["train", "val", "calibration", "test", "test"]
FAULTS = ("congestion", "cpu_overload", "packet_loss", "latency_spike", "vnf_degradation")


def session_plan() -> list[dict]:
    """45 sessions: each fault on 8 different nodes with different severities, plus 5 healthy."""
    rng = random.Random(PLAN_SEED)
    nodes = [f"{k}_{n}" for n in (1, 2, 3) for k in ("gnb", "router", "upf", "app")]
    sessions = []
    for fault in FAULTS:
        picked = rng.sample(nodes, len(SPLITS))
        splits = SPLITS[:]
        rng.shuffle(splits)
        for node, split in zip(picked, splits, strict=True):
            sessions.append(
                {
                    "split": split,
                    "fault": {
                        "fault_type": fault,
                        "node_id": node,
                        "severity": round(rng.uniform(0.45, 1.0), 2),
                        "duration_s": FAULT * INTERVAL_S,
                    },
                }
            )
    sessions += [{"split": s, "fault": None} for s in HEALTHY_SPLITS]
    rng.shuffle(sessions)  # time order is independent of fault and split
    for i, s in enumerate(sessions, 1):
        name = s["fault"]["fault_type"] if s["fault"] else "normal"
        node = s["fault"]["node_id"] if s["fault"] else "all"
        s["id"] = f"LAB-{i:03d}-{name}-{node}"
    return sessions


def lab_healthy(agent: LabAgent) -> bool:
    try:
        slices = agent.status()["slices"]
    except LabUnavailable:
        return False
    return all(
        s["registered"] and s["pdu_session"] and (s["traffic_mbps"] or 0) > MIN_TRAFFIC_MBPS
        for s in slices
    )


def silent_upfs(rows: list[dict]) -> list[str]:
    """UPFs that carried no user traffic in the typical sample of the healthy lead-in."""
    seen: dict[str, list[float]] = {f"upf_{n}": [] for n in (1, 2, 3)}
    for r in rows:
        for frame in map_responses(utcnow(), r["responses"], DataSource.OPEN5GS_LIVE):
            value = frame["metrics"].get("throughput_mbps")
            if frame["node_id"] in seen and value is not None:
                seen[frame["node_id"]].append(value["value"] if isinstance(value, dict) else value)
    return [n for n, v in seen.items() if not v or statistics.median(v) <= MIN_TRAFFIC_MBPS]


def restart_lab() -> None:
    print("lab unhealthy: restarting", flush=True)
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
         str(ROOT / "scripts" / "lab" / "up.ps1")],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )  # fmt: skip
    time.sleep(60)


def sample(prom: PrometheusClient) -> dict:
    return {
        "type": "sample",
        "t": utcnow().isoformat().replace("+00:00", "Z"),
        "responses": compact(prom.collect()),
    }


def record(prom, agent, topology, fault: dict | None, lead: int, on: int, tail: int):
    """Returns (rows, ground truth or None), sampling every INTERVAL_S of wall-clock time."""
    rows, truth = [], None
    total = lead + on + tail
    next_at = time.monotonic()
    for i in range(total):
        time.sleep(max(0.0, next_at - time.monotonic()))
        next_at += INTERVAL_S
        if fault and i == lead:
            at = utcnow()
            rec = agent.inject(InjectRequest(**fault))
            truth = ground_truth_from(rec, topology, injected_at=at)
        rows.append(sample(prom))
    return rows, truth


def longest_gap(rows: list[dict]) -> float:
    """Seconds between consecutive samples, wall clock: shows a sleep the monotonic timer misses."""
    t = [datetime.fromisoformat(r["t"].replace("Z", "+00:00")) for r in rows]
    return max((b - a).total_seconds() for a, b in zip(t, t[1:], strict=False))


def write(path: Path, header: dict, rows: list[dict]) -> None:
    text = "".join(json.dumps(r, separators=(",", ":")) + "\n" for r in [header, *rows])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    if path.suffix == ".gz":
        tmp.write_bytes(gzip.compress(text.encode(), mtime=0))
    else:
        tmp.write_text(text, encoding="utf-8", newline="\n")
    tmp.replace(path)


def header(note: str, extra: dict) -> dict:
    return {
        "type": "header",
        "format": FORMAT_VERSION,
        "placeholder": False,
        "interval_s": INTERVAL_S,
        "note": note,
        "captured_at": utcnow().isoformat(timespec="seconds").replace("+00:00", "Z"),
        "prometheus_url": PROM,
        "queries": QUERIES,
        **extra,
    }


def keep_awake() -> None:
    if sys.platform == "win32":  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", type=int, help="record at most N new sessions")
    ap.add_argument("--fixture", action="store_true")
    args = ap.parse_args()
    keep_awake()
    prom, agent, topology = PrometheusClient(PROM), LabAgent(AGENT), load_topology()

    if args.fixture:
        if not lab_healthy(agent):
            print("lab is not healthy; run scripts/lab/up.ps1")
            return 1
        fault = {"fault_type": "congestion", "node_id": "upf_1", "severity": 0.8, "duration_s": 90}
        rows, truth = record(prom, agent, topology, fault, 32, 18, 6)
        note = "Real capture from the Open5GS + UERANSIM lab: healthy, UPF congestion, recovery"
        extra = {"ground_truth": truth.model_dump(mode="json")}
        out = ROOT / "fixtures" / "open5gs_session.jsonl"
        write(out, header(note, extra), rows)
        print(f"wrote {out} ({out.stat().st_size // 1024} KB, {len(rows)} samples)")
        return 0

    plan = session_plan()
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = {
        "plan_seed": PLAN_SEED,
        "interval_s": INTERVAL_S,
        "samples_per_session": {"lead": LEAD, "fault": FAULT, "tail": TAIL},
        "sessions": [{**s, "file": f"{s['id']}.jsonl.gz"} for s in plan],
    }
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    done = 0
    for s in manifest["sessions"]:
        path = OUT / s["file"]
        if path.exists():
            continue
        if args.only is not None and done >= args.only:
            break
        for attempt in range(3):
            if not lab_healthy(agent):
                restart_lab()
                continue
            try:
                agent.clear()
                time.sleep(SETTLE_S)
                t0 = time.monotonic()
                rows, truth = record(prom, agent, topology, s["fault"], LEAD, FAULT, TAIL)
                agent.clear()
                took = time.monotonic() - t0
                # a sleeping machine or a stalled lab shows up as a session that took too long
                gap = longest_gap(rows)
                slow = took > (LEAD + FAULT + TAIL) * INTERVAL_S * 1.15
                # a fault may leave a UE off the radio (a real effect, kept); with no fault the
                # lab must still be working at the end. The next session restarts it either way.
                broken = s["fault"] is None and not lab_healthy(agent)
                if slow or gap > MAX_GAP_S or broken:
                    raise RuntimeError(f"session disturbed ({took:.0f} s, longest gap {gap:.0f} s)")
                silent = silent_upfs(rows[:LEAD])
                if silent:
                    raise RuntimeError(f"no user traffic through {', '.join(silent)}")
            except Exception as e:  # noqa: BLE001  record it again rather than keep bad data
                print(f"{s['id']} attempt {attempt + 1} failed: {e}", flush=True)
                if not lab_healthy(agent) or "no user traffic" in str(e):
                    restart_lab()
                continue
            extra = {
                "session_id": s["id"],
                "split": s["split"],
                "ground_truth": truth.model_dump(mode="json") if truth else None,
            }
            write(path, header("Labelled lab session", extra), rows)
            done += 1
            count = sum((OUT / x["file"]).exists() for x in manifest["sessions"])
            done_at = f"{utcnow():%H:%M:%S}"
            print(f"{done_at} recorded {s['id']} [{s['split']}] {count}/{len(plan)}", flush=True)
            break
    print("capture finished", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
