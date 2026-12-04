"""System performance (roadmap 17): throughput, latencies, CPU and memory, repeated runs.

Run:   uv run --project backend python scripts/run_performance.py [--runs 7]   -> results/performance.json

It starts its own backend on a spare port with a temporary database, the simulation source and the
background collector off, so every tick is stepped through `/api/sim/step` as fast as the machine allows
(no waiting on the wall clock). It then repeats the same Demo A injection (UPF congestion on upf_1) `runs`
times (at least 5) and records, per run:

  ingestion_fps         frames accepted per wall second while stepping 200 quiet ticks (12 nodes each)
                        through validation, scoring, storage and the WebSocket hub
  fault_to_alert_s      simulated seconds from injection to the first alert on the injected node
  diagnosis_ms          wall time of the one tick during which the diagnosis ran, minus the median
                        wall time of an ordinary tick: diagnosis, safety gate, simulation and audit write
  injection_to_audit_s  simulated seconds from injection to the stored audit record
  end_to_end_ms         wall time from the inject request to the audit record being readable via the API
  cpu_percent, rss_mb   backend process tree sampled every 0.2 s during the run

Medians and p95 are over the runs. The UI update latency is measured by the browser test
(`npm run e2e:latency`), which merges its result into the same file. Nothing here is tuned.
"""

import argparse
import json
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "performance.json"
STEP_S = 5.0  # simulated seconds per tick (config default)
THROUGHPUT_TICKS = 200
MAX_STEPS = 80


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def pct(values: list[float], q: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, int(q * len(s)))]


def summary(values: list[float], digits: int = 2) -> dict:
    return {
        "median": round(statistics.median(values), digits),
        "p95": round(pct(values, 0.95), digits),
        "min": round(min(values), digits),
        "max": round(max(values), digits),
        "runs": len(values),
        "values": [round(v, digits) for v in values],
    }


class Sampler(threading.Thread):
    """Samples CPU (percent of one core, summed over the tree) and RSS of the backend process tree."""

    def __init__(self, pid: int) -> None:
        super().__init__(daemon=True)
        self.root = psutil.Process(pid)
        self.known: dict[int, psutil.Process] = {}
        self.cpu: list[float] = []
        self.rss: list[float] = []
        self._halt = threading.Event()

    def _tree(self) -> list[psutil.Process]:
        # keep one Process object per pid: cpu_percent needs the previous call on the same object
        for p in [self.root, *self.root.children(recursive=True)]:
            self.known.setdefault(p.pid, p)
        return list(self.known.values())

    def run(self) -> None:
        procs = self._tree()
        for p in procs:
            p.cpu_percent(None)
        while not self._halt.wait(0.2):
            cpu = rss = 0.0
            try:
                for p in self._tree():
                    cpu += p.cpu_percent(None)
                    rss += p.memory_info().rss
            except psutil.Error:
                continue
            self.cpu.append(cpu)
            self.rss.append(rss / 1048576)

    def finish(self) -> tuple[float, float]:
        self._halt.set()
        self.join(2)
        return (
            statistics.median(self.cpu) if self.cpu else 0.0,
            max(self.rss) if self.rss else 0.0,
        )


def wait_up(base: str) -> None:
    for _ in range(120):
        try:
            if httpx.get(f"{base}/api/health", timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.5)
    raise SystemExit("backend did not start")


def live(c: httpx.Client) -> list[dict]:
    return [
        i
        for i in c.get("/api/incidents").json()["incidents"]
        if i["status"] not in ("resolved", "closed")
    ]


def settle(c: httpx.Client) -> None:
    c.post("/api/sim/clear")
    for _ in range(MAX_STEPS):
        if not live(c):
            return
        c.post("/api/sim/step", json={"steps": 1})


def one_run(c: httpx.Client, pid: int) -> dict:
    settle(c)
    sampler = Sampler(pid)
    sampler.start()

    # 1. ingestion throughput over quiet ticks
    t0 = time.perf_counter()
    c.post("/api/sim/step", json={"steps": THROUGHPUT_TICKS})
    dt = time.perf_counter() - t0
    n_nodes = len(c.get("/api/topology").json()["nodes"])
    fps = THROUGHPUT_TICKS * n_nodes / dt

    settle(c)
    known = {i["id"] for i in c.get("/api/incidents").json()["incidents"]}
    old_alerts = {a["id"] for a in c.get("/api/alerts", params={"limit": 500}).json()["alerts"]}
    # ordinary tick wall time, for the diagnosis latency baseline
    plain = []
    for _ in range(8):
        t = time.perf_counter()
        c.post("/api/sim/step", json={"steps": 1})
        plain.append(time.perf_counter() - t)
    plain_med = statistics.median(plain)

    # 2-5. one Demo A injection, stepped tick by tick
    t_inject = time.perf_counter()
    r = c.post(
        "/api/sim/inject",
        json={
            "fault_type": "congestion",
            "node_id": "upf_1",
            "severity": 0.8,
            "duration_s": 300.0,
            "downstream_gain": 1.0,
        },
    )
    r.raise_for_status()
    injected_at = r.json()["ground_truth"]["injected_at"]
    from datetime import datetime as dt_

    def parse(ts: str) -> dt_:
        return dt_.fromisoformat(ts.replace("Z", "+00:00"))

    t_inj_sim = parse(injected_at)
    alert_s = None
    diag_ms = audit_s = e2e_ms = first_s = None
    for _ in range(MAX_STEPS):
        ts = time.perf_counter()
        step = c.post("/api/sim/step", json={"steps": 1}).json()
        tick_ms = (time.perf_counter() - ts) * 1000
        now_sim = parse(step["latest_timestamp"])
        if alert_s is None:
            alerts = c.get("/api/alerts", params={"limit": 500}).json()["alerts"]
            # an alert's own timestamp is its interpolated onset, so the detection time is the tick
            # at which the alert first exists
            if any(a["node_id"] == "upf_1" and a["id"] not in old_alerts for a in alerts):
                alert_s = (now_sim - t_inj_sim).total_seconds()
        new = [i for i in c.get("/api/incidents").json()["incidents"] if i["id"] not in known]
        if first_s is None and any(
            c.get(f"/api/audit/decisions?incident={i['id']}").json()["decisions"] for i in new
        ):
            first_s = (now_sim - t_inj_sim).total_seconds()  # provisional record, nothing executed
        fresh = [i for i in new if i.get("safety_result")]
        if fresh:
            inc = fresh[0]
            rec = c.get(f"/api/audit/decisions?incident={inc['id']}").json()["decisions"]
            if rec:
                e2e_ms = (time.perf_counter() - t_inject) * 1000
                diag_ms = max(0.0, tick_ms - plain_med * 1000)
                audit_s = (now_sim - t_inj_sim).total_seconds()
                decision = rec[-1]["decision"]  # the decision after the re-check
                break
    cpu, rss = sampler.finish()
    if None in (alert_s, diag_ms, first_s, audit_s, e2e_ms):
        raise SystemExit("a run did not reach an audit record; nothing recorded")
    return {
        "ingestion_fps": fps,
        "fault_to_alert_s": alert_s,
        "diagnosis_ms": diag_ms,
        "injection_to_first_record_s": first_s,
        "injection_to_audit_s": audit_s,
        "end_to_end_ms": e2e_ms,
        "cpu_percent": cpu,
        "rss_mb": rss,
        "decision": decision,
    }


def environment() -> dict:
    uv = subprocess.run(["uv", "--version"], capture_output=True, text=True).stdout.strip()
    py = subprocess.run(
        [
            "uv",
            "run",
            "--project",
            str(ROOT / "backend"),
            "python",
            "-c",
            "import sys,torch,fastapi;"
            "print(sys.version.split()[0],torch.__version__,fastapi.__version__)",
        ],
        capture_output=True,
        text=True,
    ).stdout.split()
    return {
        "machine": platform.platform(),
        "processor": platform.processor(),
        "cpu_logical": os.cpu_count(),
        "cpu_physical": psutil.cpu_count(logical=False),
        "ram_gb": round(psutil.virtual_memory().total / 1024**3, 1),
        "python": py[0] if py else platform.python_version(),
        "torch": py[1] if len(py) > 1 else None,
        "fastapi": py[2] if len(py) > 2 else None,
        "uv": uv,
        "scorer": "temporal_gru (checkpoint loaded) when valid, as in the app",
        "data": "simulation source, collector off, ticks stepped via /api/sim/step",
        "tick_interval_sim_s": STEP_S,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=7)
    args = ap.parse_args()
    runs_n = max(5, args.runs)
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    tmp = tempfile.mkdtemp(prefix="nexus-perf-")
    env = {
        **os.environ,
        "PORT": str(port),
        "DATABASE_URL": f"sqlite:///{Path(tmp, 'perf.sqlite').as_posix()}",
        "COLLECTOR_ENABLED": "false",
        "DATA_SOURCE": "simulation",
        "LLM_PROVIDER": "offline",
    }
    proc = subprocess.Popen(
        ["uv", "run", "python", "-m", "app.main"],
        cwd=ROOT / "backend",
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_up(base)
        with httpx.Client(base_url=base, timeout=120) as c:
            c.post("/api/sim/step", json={"steps": 45})  # warm-up window, not measured
            runs = []
            for i in range(runs_n):
                r = one_run(c, proc.pid)
                runs.append(r)
                print(
                    f"run {i + 1}: {r['ingestion_fps']:.0f} fps, alert {r['fault_to_alert_s']:.0f} s, "
                    f"diagnosis {r['diagnosis_ms']:.0f} ms, "
                    f"first record {r['injection_to_first_record_s']:.0f} s, "
                    f"decision {r['injection_to_audit_s']:.0f} s, "
                    f"end-to-end {r['end_to_end_ms']:.0f} ms, cpu {r['cpu_percent']:.0f}%, "
                    f"rss {r['rss_mb']:.0f} MB, {r['decision']}",
                    flush=True,
                )
            info = c.get("/api/model").json()
    finally:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True)
        else:
            proc.terminate()

    keys = {
        "ingestion_fps": 1,
        "fault_to_alert_s": 1,
        "diagnosis_ms": 0,
        "injection_to_first_record_s": 1,
        "injection_to_audit_s": 1,
        "end_to_end_ms": 0,
        "cpu_percent": 1,
        "rss_mb": 1,
    }
    prior = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    out = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "runs": runs_n,
        "environment": environment(),
        "mechanism": info.get("mechanism") or info.get("active_mechanism"),
        "metrics": {k: summary([r[k] for r in runs], d) for k, d in keys.items()},
        "decisions": sorted({r["decision"] for r in runs}),
        "notes": [
            "Latencies in simulated seconds follow the 5 s tick and the 15 s diagnosis dwell (T45, T66). "
            "A provisional record (T95) can be written before the dwell ends; the decision that "
            "may be acted on is written after it; "
            "wall times show compute cost with the clock stepped as fast as the machine allows.",
            "Fault-to-alert of 0 s means the alert exists after the first faulty tick, which matches "
            "the offline GRU evaluation (median 0.0 s, p95 5.0 s over 180 scenarios); the "
            "heuristic needs about 5 s.",
            "CPU is the median of 0.2 s samples (percent of one core) over each run, summed over the "
            "backend process tree; memory is the peak resident size in each run.",
        ],
    }
    if "ui_update_latency" in prior:
        out["ui_update_latency"] = prior["ui_update_latency"]
    OUT.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
