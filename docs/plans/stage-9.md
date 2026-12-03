# Stage 9 plan: real Open5GS + UERANSIM lab, live data, lab evaluation

## Lab design (WSL2 Ubuntu 26.04, one laptop)
- One network namespace per node of `config/topology.json` (gnb, router, upf, app for 3 slices) plus one per UE; the 5G core (NRF ... AMF, SMF), MongoDB and Prometheus in the root namespace.
- veth links follow the topology: ue - gnb (simulated radio), gnb - router (N3), router - upf, upf - app, router fabric.
- Three Open5GS UPF processes (one per slice, selected by DNN), one UERANSIM gNB and UE per slice, S-NSSAI 1/000001, 2/000002, 3/000003, PLMN 999/70.
- Each node's processes run in their own cgroup (`nexus-<node>.slice`) with a CPU quota and memory limit.
- A stdlib Python lab agent (root namespace) probes every data link with ping, reads interface and qdisc counters and cgroup files, serves them to Prometheus, reports lab status and runs allow-listed faults.

## Files
- `scripts/lab/`: `install.sh`, `up.sh`, `down.sh`, `status.sh`, `net.sh`, `configure.py`, `agent.py`, `traffic.py`, `faults.sh`, `capture.py`, and `up.ps1`, `down.ps1`, `status.ps1`, `check_lab.ps1`, `faults.ps1`.
- `backend/app/lab/`: `plan.py` (stdlib only, shared with the agent: what each fault runs), `control.py` (fixed allow-listed scripts), `client.py` (agent HTTP).
- `backend/app/ingest/open5gs.py`: per-node queries for all 12 nodes and 6 KPIs, recorded replay of the real capture.
- `scripts/eval_lab.py`, `scripts/train_lab.py`, `results/lab_eval.json`, `data/lab/` (sessions + manifest with scenario-level splits).

## Interfaces
- `GET /api/lab/status`, `POST /api/lab/{start|stop|check}` (header `X-Nexus-Lab`), `GET /api/faults/plan`, `GET /api/lab/real-vs-injected`.
- `POST /api/sim/inject` and `/api/sim/clear` act on the active source (simulator or lab) and return the same `GroundTruth`.
- `GET /api/metrics/availability` gains per-node rows; `GET /api/sources/health` (frames per minute, rejected).

## Order
1. Install and bring up the lab; prove registration and PDU sessions.
2. Mapping + agent metrics, then start the long capture in the background.
3. Backend, UI (addendum pages 1, 2, lab column of page 5), tests while capture runs.
4. Lab training and evaluation on the finished sessions; docs.

## Tests
Mapping tests on saved real Prometheus responses; quality flags; live adapter test skipped when the lab is down; disconnected scenario; replay equals expected frames; ground-truth parity; Vitest for new UI states; `e2e:demo` on the simulator and on the recorded real capture (no WSL needed).
