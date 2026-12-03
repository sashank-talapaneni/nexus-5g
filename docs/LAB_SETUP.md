# The 5G lab: Open5GS + UERANSIM on WSL2

Simulation stays the default and the recorded real capture replays without any lab (T20). This page is for running the real lab. Everything is scripted; nothing is typed by hand inside Linux.

## What you need
- Windows 11 with WSL2 and an Ubuntu distribution named `Ubuntu` (built on Ubuntu 26.04, systemd on). If WSL is missing: `powershell -ExecutionPolicy Bypass -File scripts\lab\install_wsl.ps1`, then reboot.
- About 8 GB of free memory and a laptop on mains power (a sleeping laptop stops the lab and spoils a recording).

## One command
```powershell
powershell -ExecutionPolicy Bypass -File scripts\lab\up.ps1
```
The first run installs MongoDB 8.0 (the Ubuntu 24.04 packages), Open5GS from the `open5gs/latest` PPA, UERANSIM v3.2.7 built in `/opt/UERANSIM`, Prometheus, node_exporter, process-exporter, iperf3 and stress-ng (`scripts/lab/install.sh`, about 10 minutes). Every run then builds the network, writes the configs and starts everything (`scripts/lab/up.sh`). It is safe to run again.

| Script | What it does |
|---|---|
| `scripts\lab\up.ps1` | install if needed, start the whole lab, print its status |
| `scripts\lab\status.ps1` | services, UE registration, PDU sessions and core counters per slice |
| `scripts\lab\check_lab.ps1` | pass/fail checks from Windows: WSL, Prometheus, agent, sessions, traffic, 12 probes |
| `scripts\lab\faults.ps1` | `-Type congestion -Node upf_1 -Severity 0.7 -Duration 60`, or `-Clear` |
| `scripts\lab\capture.ps1` | record the labelled sessions (about 3.5 hours, resumable); `-Fixture` records the short demo capture |
| `scripts\lab\down.ps1` | stop the lab and let WSL shut down |

The Data sources page has Start lab, Stop lab and Check lab buttons that run `up.ps1`, `down.ps1` and `check_lab.ps1`: a fixed table, no arguments from the browser (T75).

## What is built
One network namespace per topology node and per UE; veth links follow `config/topology.json`.

```
ue_n -- radio0 -- gnb_n -- acc0 -- router_n -- core0 -- upf_n -- svc0 -- app_n      (n = 1, 2, 3)
router_1, router_2, router_3 are joined pairwise (the router fabric)
br-mgmt 10.200.0.1/24 carries N2, N4 and metric scrapes, never user data
```

| Slice | S-NSSAI (SST / SD) | DNN | UE subnet | Link capacity |
|---|---|---|---|---|
| 1 eMBB | 1 / 000001 | embb | 10.45.0.0/16 | 100 Mbit/s |
| 2 URLLC | 2 / 000002 | urllc | 10.46.0.0/16 | 40 Mbit/s |
| 3 mMTC | 3 / 000003 | mmtc | 10.47.0.0/16 | 12 Mbit/s |

PLMN 999/70. Each slice has its own UPF, gNB and UE (tunnel `uesimtun0` inside `ue_n`). The AMF, SMF, NRF and the other control functions are shared. Subscribers use the public Open5GS test keys, written by `scripts/lab/configure.py`; never use them on a real SIM.

Each node has a cgroup with a CPU quota (gNB 1.0, router 0.25, UPF 0.5, app 0.5 cores) and a memory limit. Netem on the links gives each slice a base delay and a rate limit.

**Traffic** (`scripts/lab/lab_node.py`): each UE exchanges real traffic with its app node through the tunnel (down/up target eMBB 30/10, URLLC 8/3, mMTC 2/1 Mbit/s).

**Lab agent** (`scripts/lab/agent.py`, `127.0.0.1:9200`): UDP echo latency probes, interface and queue counters, cgroup usage, `/metrics` for Prometheus (`127.0.0.1:9090`), `/status`, `/faults`, `/ground-truth`. Requests that change anything need the header `X-Nexus-Lab`.

## Is it working?
`docs/evidence/lab_registration.txt` is the output of `status.ps1` from this lab: three UEs `RM-REGISTERED`, three PDU sessions `PS-ACTIVE`, and the AMF, SMF and UPF counters at 1 per slice.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\lab\check_lab.ps1
```

## Use it in NEXUS-5G
```powershell
python scripts\dev.py
```
On Data sources click the **Open5GS live** card. On the Dashboard the injection panel then says "Acting on: Open5GS live lab", lists what will run, and injects a real fault. To start directly on the lab: `$env:DATA_SOURCE = "open5gs_live"; python scripts\dev.py`. Without a lab, click the **Open5GS recorded session** card (or `powershell -File scripts\lab\run_recorded.ps1`).

## Real faults
All are applied by the lab agent inside the lab and clear themselves after the duration. `backend/app/lab/plan.py` holds the numbers; the Dashboard shows the same text before you inject.

| Fault | What runs |
|---|---|
| congestion | iperf3 TCP flood from the slice's UE plus a netem rate limit of 45% to 20% of capacity |
| packet_loss | netem loss 3% to 20% on the node's data interfaces |
| latency_spike | netem delay 15 to 100 ms |
| cpu_overload | stress-ng inside the node's cgroup, so it competes for the node's CPU quota |
| vnf_degradation | the node's processes frozen for part of every 200 ms (routers: link throttled for part of every second) |

Each injection writes a ground-truth record in the simulator's format (`/var/log/nexus-lab/ground_truth.jsonl`, and the app's database when injected from the Dashboard).

The system never acts on the lab: remediation stays simulated.

## Troubleshooting
- **Card says the lab is down**: run `up.ps1`, then `check_lab.ps1`.
- **A UE does not register**: `wsl -d Ubuntu -u root -- tail -40 /var/log/nexus-lab/nexus-ue1.log` (and `nexus-amf.log`). `up.ps1` restarts everything cleanly.
- **WSL stops by itself**: `up.ps1` leaves a hidden `wsl ... sleep` process to keep the distribution running; `down.ps1` ends it.
- **After the laptop slept**: run `up.ps1`. A sleep can leave the UEs registered with a dead radio link; `check_lab.ps1` reports it as no user data arriving.
