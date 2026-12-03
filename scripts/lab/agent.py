"""Lab agent: runs inside WSL as root, in the root namespace. Standard library only.

It reads the real counters of every node, probes every data link, serves them to Prometheus,
reports the lab status and runs the allow-listed faults of backend/app/lab/plan.py. It listens on
127.0.0.1 only. A POST needs the header `X-Nexus-Lab`, so a web page cannot trigger a fault.

  GET  /metrics        Prometheus text format
  GET  /status         services, per-slice registration and PDU session, active faults
  GET  /ground-truth   recent fault records
  POST /faults         {"fault_type", "node_id", "severity", "duration_s"}
  POST /faults/clear
"""

import importlib.util
import json
import os
import socket
import struct
import subprocess
import threading
import time
from collections import deque
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location(
    "plan", HERE.parents[1] / "backend" / "app" / "lab" / "plan.py"
)
plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(plan)

PORT = 9200
LOG_DIR = Path("/var/log/nexus-lab")
TRUTH_FILE = LOG_DIR / "ground_truth.jsonl"
CGROUP = Path("/sys/fs/cgroup/nexus.slice")
ECHO_PORT = 7007
PROBE_EVERY_S = 0.17  # deliberately not a divisor of the 200 ms throttling cycle
PROBE_TIMEOUT_S = 1.0
RTT_WINDOW_S = 5.0
SAMPLE_EVERY_S = 1.0

# base one-way delay per data link (ms) for eMBB; other slices are scaled like the simulator
BASE_DELAY_MS = {"radio0": 3.0, "acc0": 1.5, "core0": 1.5, "svc0": 2.0, "fab": 0.8}
DELAY_SCALE = {1: 1.0, 2: 0.4, 3: 2.0}
BASE_LIMIT, CONGESTED_LIMIT = 1000, 100

# node -> data interfaces whose egress it owns
EGRESS = {
    "gnb": ("radio0", "acc0"),
    "router": ("acc0", "core0"),
    "upf": ("core0", "svc0"),
    "app": ("svc0",),
}
FABRIC = {1: ("fab2", "fab3"), 2: ("fab1", "fab3"), 3: ("fab1", "fab2")}
THROUGHPUT_DEV = {"gnb": "acc0", "router": "core0", "upf": "ogstun", "app": "svc0"}


def data_devices(node: str) -> tuple[str, ...]:
    kind, n = plan.node_kind(node), plan.slice_no(node)
    return EGRESS[kind] + (FABRIC[n] if kind == "router" else ())


def probes_for(node: str) -> list[tuple[str, str]]:
    """(namespace the probe is sent from, address of the node's echo responder or neighbour)."""
    n, kind = plan.slice_no(node), plan.node_kind(node)
    if kind == "gnb":
        return [(f"ue_{n}", f"10.1{n}.1.2"), (node, f"10.1{n}.2.2")]
    if kind == "router":
        fabric = {
            1: ["10.100.12.2", "10.100.13.2"],
            2: ["10.100.12.1", "10.100.23.2"],
            3: ["10.100.23.1", "10.100.13.1"],
        }[n]
        return [(node, f"10.1{n}.2.1"), (node, f"10.1{n}.3.2")] + [(node, ip) for ip in fabric]
    if kind == "upf":
        return [(node, f"10.1{n}.3.1"), (node, f"10.1{n}.4.2")]
    return [(node, f"10.1{n}.4.1"), (node, "127.0.0.1")]


def run(*cmd: str, timeout: float = 5.0) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def run_json(*cmd: str) -> list:
    try:
        return json.loads(run(*cmd) or "[]")
    except ValueError:
        return []


def read_int(path: Path) -> int | None:
    try:
        return int(path.read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return None


def utc(ts: datetime | None = None) -> str:
    return (ts or datetime.now(UTC)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


# ---- probes -------------------------------------------------------------------------------------
class Probe(threading.Thread):
    """UDP echo round trips from inside one namespace to one address."""

    def __init__(self, namespace: str, address: str) -> None:
        super().__init__(daemon=True)
        self.namespace, self.address = namespace, address
        self.rtts: deque[tuple[float, float]] = deque(maxlen=200)  # (when, ms)

    def run(self) -> None:
        fd = os.open(f"/var/run/netns/{self.namespace}", os.O_RDONLY)
        os.setns(fd, os.CLONE_NEWNET)  # this thread only; the socket stays in that namespace
        os.close(fd)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        seq = 0
        while True:
            seq += 1
            sent = time.monotonic()
            try:
                s.sendto(struct.pack("!I", seq), (self.address, ECHO_PORT))
                while True:  # skip late answers to earlier probes
                    s.settimeout(max(0.01, sent + PROBE_TIMEOUT_S - time.monotonic()))
                    data = s.recv(64)
                    if struct.unpack("!I", data[:4])[0] == seq:
                        self.rtts.append((time.monotonic(), (time.monotonic() - sent) * 1000))
                        break
                    if time.monotonic() - sent > PROBE_TIMEOUT_S:
                        break
            except OSError:
                pass  # lost or unreachable: no sample
            time.sleep(max(0.0, PROBE_EVERY_S - (time.monotonic() - sent)))

    def mean_ms(self) -> float | None:
        cutoff = time.monotonic() - RTT_WINDOW_S
        values = [ms for t, ms in list(self.rtts) if t >= cutoff]
        return sum(values) / len(values) if values else None


# ---- counters -----------------------------------------------------------------------------------
class Sampler(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.probes = {node: [Probe(*p) for p in probes_for(node)] for node in plan.NODES}
        self.snapshot: dict = {}
        self.history: dict[str, deque] = {}

    def run(self) -> None:
        for group in self.probes.values():
            for p in group:
                p.start()
        while True:
            t0 = time.monotonic()
            try:
                self.snapshot = self.sample()
            except Exception as e:  # noqa: BLE001  keep sampling
                print("sample failed:", e, flush=True)
            time.sleep(max(0.1, SAMPLE_EVERY_S - (time.monotonic() - t0)))

    def sample(self) -> dict:
        out = {}
        for node in plan.NODES:
            kind = plan.node_kind(node)
            links = {d["ifname"]: d for d in run_json("ip", "-n", node, "-s", "-j", "link", "show")}
            qdiscs = {
                q.get("dev"): q
                for q in run_json("tc", "-n", node, "-s", "-j", "qdisc", "show")
                if q.get("kind") == "netem"
            }
            group = CGROUP / f"nexus-{node}.slice"
            cpu_us = None
            try:
                for line in (group / "cpu.stat").read_text().splitlines():
                    if line.startswith("usage_usec"):
                        cpu_us = int(line.split()[1])
            except OSError:
                pass
            packets = drops = 0
            devices = {}
            for dev in data_devices(node):
                q, link = qdiscs.get(dev), links.get(dev)
                if link is None:
                    continue
                if q:
                    packets += q.get("packets", 0)
                    drops += q.get("drops", 0)
                rate = ((q or {}).get("options", {}).get("rate") or {}).get("rate")
                devices[dev] = {
                    "tx_bytes": link["stats64"]["tx"]["bytes"],
                    "rate_bps": rate * 8 if rate else None,  # tc reports bytes per second
                }
            thr = links.get(THROUGHPUT_DEV[kind], {}).get("stats64")
            if kind == "upf" and "ogstun" in links:
                st = links["ogstun"]["stats64"]
                drops += st["rx"]["dropped"] + st["tx"]["dropped"]
            probes = [p.mean_ms() for p in self.probes[node]]
            rtts = [v for v in probes if v is not None]
            out[node] = {
                "cpu_seconds": None if cpu_us is None else cpu_us / 1e6,
                "cpu_quota": plan.CPU_QUOTA_CORES[kind],
                "memory_bytes": read_int(group / "memory.current"),
                "memory_limit": read_int(group / "memory.max"),
                "rtt_ms": sum(rtts) / len(rtts) if rtts else None,
                "egress_packets": packets,
                "egress_drops": drops,
                "data_bytes": None if thr is None else thr["rx"]["bytes"] + thr["tx"]["bytes"],
                "devices": devices,
            }
        return out

    def metrics_text(self) -> str:
        families = {
            "nexus_node_cpu_seconds_total": "cpu_seconds",
            "nexus_node_cpu_quota_cores": "cpu_quota",
            "nexus_node_memory_bytes": "memory_bytes",
            "nexus_node_memory_limit_bytes": "memory_limit",
            "nexus_node_probe_rtt_ms": "rtt_ms",
            "nexus_node_egress_packets_total": "egress_packets",
            "nexus_node_egress_drops_total": "egress_drops",
            "nexus_node_data_bytes_total": "data_bytes",
        }
        snap = self.snapshot
        lines = []
        for family, key in families.items():
            kind = "counter" if family.endswith("_total") else "gauge"
            lines.append(f"# TYPE {family} {kind}")
            for node, row in snap.items():
                if row[key] is not None:
                    lines.append(f'{family}{{node="{node}"}} {row[key]}')
        for family, key, kind in (
            ("nexus_link_tx_bytes_total", "tx_bytes", "counter"),
            ("nexus_link_rate_bits", "rate_bps", "gauge"),
        ):
            lines.append(f"# TYPE {family} {kind}")
            for node, row in snap.items():
                for dev, d in row["devices"].items():
                    if d[key] is not None:
                        lines.append(f'{family}{{node="{node}",dev="{dev}"}} {d[key]}')
        return "\n".join(lines) + "\n"


# ---- faults -------------------------------------------------------------------------------------
def netem(node: str, dev: str, *, delay_ms=0.0, loss_pct=0.0, rate_mbit=None, limit=None) -> None:
    """Set one interface's netem qdisc to base behaviour plus the given fault."""
    n = plan.slice_no(node)
    base = BASE_DELAY_MS["fab" if dev.startswith("fab") else dev] * DELAY_SCALE[n]
    rate = min(plan.CAPACITY_MBIT[n], rate_mbit or plan.CAPACITY_MBIT[n])
    cmd = ["tc", "-n", node, "qdisc", "replace", "dev", dev, "root", "netem"]
    cmd += ["delay", f"{base + delay_ms:.3f}ms", "rate", f"{rate:g}mbit"]
    cmd += ["loss", f"{loss_pct:g}%"] if loss_pct else []
    cmd += ["limit", str(limit or BASE_LIMIT)]
    run(*cmd)


def reset_links(node: str) -> None:
    for dev in data_devices(node):
        netem(node, dev)
    n = plan.slice_no(node)
    if plan.node_kind(node) == "gnb":  # the UE's uplink side of the radio
        netem(node.replace("gnb", "ue"), "radio0")
    del n


def freeze(node: str, frozen: bool) -> None:
    try:
        (CGROUP / f"nexus-{node}.slice" / "cgroup.freeze").write_text("1" if frozen else "0")
    except OSError:
        pass


def tunnel_ip(slice_no: int) -> tuple[str, str] | tuple[None, None]:
    for d in run_json("ip", "-n", f"ue_{slice_no}", "-j", "addr", "show"):
        if d["ifname"].startswith("uesimtun"):
            for a in d.get("addr_info", []):
                if a.get("family") == "inet":
                    return d["ifname"], a["local"]
    return None, None


class Fault:
    def __init__(self, record: dict) -> None:
        self.record = record
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        r = self.record
        node, kind, ftype = r["node_id"], plan.node_kind(r["node_id"]), r["fault_type"]
        n, p = plan.slice_no(node), plan.parameters(ftype, node, r["severity"])
        duration = r["duration_s"]
        procs: list[subprocess.Popen] = []
        end = time.monotonic() + duration
        try:
            if ftype == "congestion":
                for dev in data_devices(node):
                    netem(node, dev, rate_mbit=p["rate_mbit"], limit=CONGESTED_LIMIT)
                _, ip = tunnel_ip(n)
                if ip:
                    procs.append(
                        subprocess.Popen(
                            ["ip", "netns", "exec", f"ue_{n}", "iperf3", "-c", f"10.1{n}.4.2",
                             "-B", ip, "-t", str(int(duration)), "--bidir",
                             "-P", str(p["flood_streams"])],
                            stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL,
                        )
                    )  # fmt: skip
                self.stop.wait(duration)
            elif ftype == "packet_loss":
                for dev in data_devices(node):
                    netem(node, dev, loss_pct=p["loss_pct"])
                self.stop.wait(duration)
            elif ftype == "latency_spike":
                for dev in data_devices(node):
                    netem(node, dev, delay_ms=p["delay_ms"])
                self.stop.wait(duration)
            elif ftype == "cpu_overload":
                run(
                    "systemd-run", "--quiet", "--collect", f"--unit=nexus-stress-{node}",
                    f"--slice=nexus-{node}.slice", "stress-ng",
                    "--cpu", str(p["stress_workers"]), "--cpu-load", str(p["stress_load_pct"]),
                    "--timeout", f"{int(duration)}s",
                )  # fmt: skip
                self.stop.wait(duration)
            elif kind == "router":  # vnf_degradation of a router: its forwarding is throttled
                down = p["frozen_pct"] / 100
                while time.monotonic() < end and not self.stop.is_set():
                    for dev in data_devices(node):
                        netem(node, dev, rate_mbit=2.0, limit=CONGESTED_LIMIT)
                    self.stop.wait(down)
                    reset_links(node)
                    self.stop.wait(1 - down)
            else:  # vnf_degradation: the network function runs only part of every cycle
                cycle = p["cycle_ms"] / 1000
                down = cycle * p["frozen_pct"] / 100
                while time.monotonic() < end and not self.stop.is_set():
                    freeze(node, True)
                    time.sleep(down)
                    freeze(node, False)
                    time.sleep(cycle - down)
        finally:
            freeze(node, False)
            reset_links(node)
            run("systemctl", "stop", f"nexus-stress-{node}.service")
            for proc in procs:
                proc.kill()
                proc.wait()


class Faults:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.active: dict[str, Fault] = {}
        self.records: list[dict] = []
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        if TRUTH_FILE.is_file():
            rows = {}
            for line in TRUTH_FILE.read_text().splitlines():
                try:
                    row = json.loads(line)
                    rows[row["number"]] = row
                except (ValueError, KeyError):
                    continue
            self.records = [rows[k] for k in sorted(rows)]

    def _save(self, record: dict) -> None:
        with TRUTH_FILE.open("a") as fh:
            fh.write(json.dumps(record) + "\n")

    def inject(self, fault_type: str, node_id: str, severity: float, duration_s: float) -> dict:
        plan.validate(fault_type, node_id, severity, duration_s)
        with self.lock:
            old = self.active.get(node_id)
            if old and old.thread.is_alive():
                raise ValueError(f"a fault is already running on {node_id}; clear it first")
            number = 1 + max((r["number"] for r in self.records), default=0)
            now = datetime.now(UTC)
            record = {
                "number": number,
                "scenario_id": plan.scenario_id(fault_type, node_id, number),
                "fault_type": fault_type,
                "node_id": node_id,
                "slice_id": plan.SLICES[plan.slice_no(node_id)],
                "severity": float(severity),
                "duration_s": float(duration_s),
                "injected_at": utc(now),
                "ends_at": utc(now + timedelta(seconds=float(duration_s))),
                "cleared_at": None,
                "command": plan.describe(fault_type, node_id, severity),
            }
            self.records.append(record)
            self._save(record)
            fault = Fault(record)
            self.active[node_id] = fault
            fault.thread.start()
        return record

    def clear(self) -> list[dict]:
        cleared = []
        with self.lock:
            running = [f for f in self.active.values() if f.thread.is_alive()]
            for f in running:
                f.stop.set()
            for f in running:
                f.thread.join(timeout=10)
                f.record["cleared_at"] = utc()
                self._save(f.record)
                cleared.append(f.record)
            self.active.clear()
        return cleared

    def running(self) -> list[dict]:
        return [f.record for f in list(self.active.values()) if f.thread.is_alive()]


# ---- status -------------------------------------------------------------------------------------
def unit_active(name: str) -> bool:
    return run("systemctl", "is-active", name).strip() == "active"


def ue_state(n: int) -> dict:
    imsi = f"imsi-99970000000000{n}"
    cli = "/opt/UERANSIM/build/nr-cli"
    status = run("ip", "netns", "exec", f"ue_{n}", cli, imsi, "-e", "status")
    sessions = run("ip", "netns", "exec", f"ue_{n}", cli, imsi, "-e", "ps-list")
    device, address = tunnel_ip(n)
    return {
        "registered": "RM-REGISTERED" in status,
        "pdu_session": "PS-ACTIVE" in sessions and address is not None,
        "tunnel": device,
        "ue_address": address,
    }


class Status:
    def __init__(self, sampler: Sampler, faults: Faults) -> None:
        self.sampler, self.faults = sampler, faults
        self.rx: dict[int, tuple[float, int]] = {}
        self.lock = threading.Lock()

    def traffic_mbps(self, n: int, device: str | None) -> float | None:
        if device is None:
            return None
        links = run_json("ip", "-n", f"ue_{n}", "-s", "-j", "link", "show", "dev", device)
        if not links:
            return None
        # received only: bytes the UE sends are counted by the tunnel even when the radio link is
        # dead, so only data coming back proves the whole path (UE, gNB, router, UPF, app) works
        total, now = links[0]["stats64"]["rx"]["bytes"], time.monotonic()
        prev = self.rx.get(n)
        # measured over 1 to 10 s: averaging over a long gap would hide a link that has just died
        if prev is None or not 1 <= now - prev[0] <= 10:
            time.sleep(1)
            self.rx[n] = (now, total)
            return self.traffic_mbps(n, device)
        self.rx[n] = (now, total)
        return round(max(0, total - prev[1]) * 8 / 1e6 / (now - prev[0]), 2)

    def report(self) -> dict:
        slices = []
        with self.lock:
            for n in (1, 2, 3):
                state = ue_state(n)
                slices.append(
                    {
                        "slice": n,
                        "name": plan.SLICES[n],
                        "snssai": f"{n} / {n:06d}",
                        "gnb_up": unit_active(f"nexus-gnb{n}"),
                        "traffic_mbps": self.traffic_mbps(n, state["tunnel"]),
                        **state,
                    }
                )
        services = [
            ("MongoDB", unit_active("mongod")),
            ("Open5GS AMF", unit_active("nexus-amf")),
            ("Open5GS SMF", unit_active("nexus-smf")),
            ("Open5GS UPF x3", all(unit_active(f"nexus-upf{n}") for n in (1, 2, 3))),
            ("UERANSIM gNB x3", all(s["gnb_up"] for s in slices)),
            ("UERANSIM UE x3", all(unit_active(f"nexus-ue{n}") for n in (1, 2, 3))),
            ("Prometheus", unit_active("nexus-prometheus")),
            ("node_exporter", unit_active("prometheus-node-exporter")),
            ("process-exporter", unit_active("prometheus-process-exporter")),
        ]
        release = run("lsb_release", "-ds").strip() or "WSL2 Ubuntu"
        return {
            "generated_at": utc(),
            "host": f"WSL2 {release}",
            "services": [{"name": name, "up": up} for name, up in services],
            "slices": slices,
            "faults": self.faults.running(),
        }


# ---- HTTP ---------------------------------------------------------------------------------------
def make_handler(sampler: Sampler, faults: Faults, status: Status):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args) -> None:
            pass

        def send(self, code: int, body, content_type: str = "application/json") -> None:
            data = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            if self.path == "/metrics":
                self.send(200, sampler.metrics_text(), "text/plain; version=0.0.4")
            elif self.path == "/status":
                self.send(200, status.report())
            elif self.path == "/ground-truth":
                self.send(200, {"records": faults.records[-200:]})
            else:
                self.send(404, {"error": "not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self.headers.get("X-Nexus-Lab"):
                return self.send(403, {"error": "missing X-Nexus-Lab header"})
            if self.path == "/faults/clear":
                return self.send(200, {"cleared": faults.clear()})
            if self.path != "/faults":
                return self.send(404, {"error": "not found"})
            try:
                length = min(int(self.headers.get("Content-Length", 0)), 4096)
                body = json.loads(self.rfile.read(length) or b"{}")
                record = faults.inject(
                    str(body["fault_type"]),
                    str(body["node_id"]),
                    float(body.get("severity", 0.7)),
                    float(body.get("duration_s", 60)),
                )
            except (ValueError, KeyError, TypeError) as e:
                return self.send(422, {"error": str(e)})
            return self.send(200, {"record": record})

    return Handler


def main() -> None:
    for node in plan.NODES:
        reset_links(node)
    sampler, faults = Sampler(), Faults()
    sampler.start()
    status = Status(sampler, faults)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(sampler, faults, status))
    print(f"lab agent on 127.0.0.1:{PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
