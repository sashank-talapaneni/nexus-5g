# NEXUS-5G demo guide: read, practise, present

A personal plan for learning the project and rehearsing the demo once before presenting. The presenter script with
timings is [DEMO.md](DEMO.md); this guide wraps it with a reading plan, a laptop check, a step-by-step practice run
with what you should see, and fixes for things that go wrong.

Screenshot walkthrough of the whole demo, one step per page with what to click and what to say:
[demo_steps/NEXUS5G_demo_walkthrough.pdf](demo_steps/NEXUS5G_demo_walkthrough.pdf), with the same steps as text in
[demo_steps/steps.md](demo_steps/steps.md).

---

## Part 1. Read up first (about 60 to 90 minutes)

Read in this order. After each step you should be able to say the line under "you can now say" without notes.

| # | Read | Focus on | You can now say |
|---|---|---|---|
| 1 | [PROJECT_SOURCE.md](PROJECT_SOURCE.md) sections 1-3 | The problem, the 12 nodes and 6 KPIs, the 16-step pipeline | "It watches a simulated 5G network, finds the source of a fault, explains it, and only simulates safe fixes." |
| 2 | PROJECT_SOURCE sections 4-8 | Data sources; GRU and fallback; conformal interval; SHAP, NOTEARS, GraphRAG; rules vs local LLM | "Every score shows its mechanism, and every diagnosis says LLM or Offline rules." |
| 3 | PROJECT_SOURCE section 9 | The five actions and the six checks with their limits | "Confidence ≥ 0.70, risk low, blast radius ≤ 4, downtime ≤ 10 s, interval width ≤ 0.30, action valid." |
| 4 | PROJECT_SOURCE sections 11-12 | The six pages; Demos A, B, C and their exact outputs | "Demo A is permitted with radius 2; Demo B escalates with 'Blast radius 9 exceeds 4'." |
| 5 | PROJECT_SOURCE section 13 and [FINAL_RESULTS.md](FINAL_RESULTS.md) | Which pass marks were met and which were missed | "We missed coverage, hard localisation, the +5 min forecast and the 15 s audit time, and we show them as missed." |
| 6 | [DEMO.md](DEMO.md) in full | The 8-minute table and the "If asked" answers | The opening and closing lines, word for word |
| 7 | PROJECT_SOURCE section 17 | The 15 likely questions | Short, honest answers, especially "Is this real 5G?" and "Why rules over the LLM?" |

Tip: read the six "If asked" answers in DEMO.md aloud once. They are the questions most likely to come up.

---

## Part 2. Can this laptop run it? (checked 2026-12-08)

| Item | Your laptop | What the project needs | Verdict |
|---|---|---|---|
| CPU | Intel Core Ultra 7 155H, 16 cores / 22 threads | Any modern CPU; this is the machine all results were measured on | Fine |
| RAM | 15.4 GB total, **only 1.8 GB free** at check time (Brave tabs about 2.5 GB, WhatsApp, Edge WebView) | Backend peaks at about 408 MB; the local model needs about 2 GB more; the real lab about 8 GB free | Fine for the main demo after closing apps; tight for the LLM; lab only with almost everything closed |
| GPU | Intel Arc (integrated) | WebGL for the 3D twin; falls back to 2D automatically | Fine |
| Disk | 102.9 GB free on C: | A few GB | Fine |
| Power | **Battery 23%, not plugged in** | Mains power; a sleeping laptop breaks a run | **Plug in before practising** |
| Python / uv / Node / Git | 3.11.18 / 0.13.10 / 25.6.0 / 2.52.0 | Python 3.11, uv, Node 20 or newer, Git | Fine |
| Dependencies | Backend `.venv`, `frontend/node_modules` and Playwright Chromium already installed | | Nothing to install |
| Ollama | Installed and running, `qwen2.5:3b` pulled | Optional | Ready, but you don't need it for the demo |
| WSL Ubuntu (lab) | Installed, stopped | Optional | Leave it off for the demo |
| Ports 8000 / 5173 | Free | Must be free | Fine |

The app was started once during this check and answered its health check in about 12 seconds (simulation, offline
rules), then stopped. No demo was run.

**Verdict:** safe to run the main demo (simulation + offline rules). Before you start: plug in the charger, close Brave
tabs and WhatsApp you don't need, and stop Ollama if you're not using it (it holds memory once a model is loaded).

| Mode | Safe on this laptop? | Notes |
|---|---|---|
| Simulation + offline rules (the demo) | Yes | Same answers every run |
| Simulation + local LLM | Yes, if you close apps first | About 30 s per answer on this CPU; answers vary run to run |
| Real Open5GS lab | Possible but risky | Needs about 8 GB free and mains power; use the recorded session instead |

---

## Part 3. Before the practice run (5 minutes)

1. Plug in the charger. In Windows power settings, set sleep to "Never" while plugged in, for today.
2. Close apps you don't need (Brave tabs, WhatsApp). To free Ollama's memory, quit it from the system tray.
3. Open PowerShell (not Git Bash) and start the app with offline rules:

```powershell
cd C:\Users\sasha\nexus-5g
$env:LLM_PROVIDER = "offline"
python scripts/dev.py
```

4. Wait until it prints the URL, then open http://127.0.0.1:5173 in the browser, window at least 1280 px wide
   (1440 is best). Below 1024 px the app shows a "best on a laptop or larger" notice instead.
5. Check the header: the pill says **Simulation data**, "12 of 12 nodes reporting", and the link says **Live**.
6. Tick **Reduce motion** in the header if the 3D twin feels slow or the screen stutters.
7. Recorded real session (optional): after you select **Open5GS recorded session** on Data sources it takes about
   5 minutes before its incident appears. Select it now, before presenting, and switch back to **Simulation** once
   its incident is listed (incident numbers then shift by one: Demo A becomes INC-002). Or open that incident
   directly later with `?incident=<id>`, for example http://127.0.0.1:5173/diagnosis?incident=INC-003.

Keep that PowerShell window open. Closing it stops the app.

---

## Part 4. The practice run, step by step (about 8 minutes)

Time yourself. After each step, check "you should see". If you don't see it, look up the problem in Part 6.

### Step 1. Dashboard tour (0:00)
- **Do:** point at the hero tiles, the three slice cards, the twin and the `temporal_gru` badge.
- **You should see:** live numbers updating every 5 s, mechanism badge `temporal_gru`.
- **Say:** "This is a simulated 5G core: 3 slices, 12 nodes, 6 measurements each, every 5 s. A GRU scores each node's
  last 12 readings, and the badge always says which mechanism produced the score."

### Step 2. Demo A: inject (0:45)
- **Do:** in the fault-injection panel choose Fault type **Congestion**, Node **upf_1**, severity **0.8**, press
  **Inject fault**.
- **You should see:** within about 20 s an alert and the incident bar showing **INC-001**; the hero tiles switch to
  `upf_1`'s values.
- **Say:** "I inject congestion on a user-plane function. Watch the alert and the incident bar."

### Step 3. Topology (1:30)
- **Do:** open **Topology and twin**, click `upf_1`.
- **You should see:** `upf_1` as the ranked source, its neighbours highlighted, node detail on the right.
- **Say:** "The system ranks where the fault started, not just where it shows."

### Step 4. Diagnosis for Demo A (2:00)
- **Do:** open **Diagnosis**. Read the root cause, the evidence rows and the six gate checks.
- **You should see:** "UPF congestion at upf_1", label **Offline rules**, action `scale_capacity`, all six checks
  passed (blast radius 2), chip **Permitted for simulation**, and a **Simulated** before/after card.
- **Say:** "The rules name UPF congestion at upf_1 from the evidence listed here. All six safety checks pass, so the
  fix is simulated. Nothing real is changed."
- **Optional:** click the (i) beside "Diagnosis" to show the plain-language explanation.
- **If asked about the graph:** the "How to read this graph" key under "Most similar past incidents" in the GraphRAG
  card explains every box, line and colour.

### Step 5. Demo B: the safe rejection (3:15)
- **Do:** on the Dashboard press **Clear faults** in the Fault injection box, then wait until INC-001 resolves and
  the incident bar disappears. Then inject **Congestion** on **router_1**. (**Clear** in the incident bar only hides
  the incident; the upf_1 fault keeps running and no new incident opens.)
- **You should see:** a new incident **INC-002**.
- **Say:** "Now a fault on a shared router."

### Step 6. Diagnosis for Demo B (3:45)
- **Do:** open **Diagnosis**. Click the (i) on the Blast radius row.
- **You should see:** action `alternate_path`, the Blast radius check failed with "**Blast radius 9 exceeds 4**", the
  amber chip **Escalated to human review**, and no simulated outcome card.
- **Say:** "The fix would touch 9 components, more than the limit of 4: three routers, three UPFs and three apps.
  The gate refuses it and sends it to a person. This is the safe rejection."

### Step 7. Intelligence (4:30)
- **Do:** open **Intelligence**, show the Uncertainty tab, then the Forecast tab.
- **You should see:** the score, its interval and the calibration windows (measured coverage per set is on Validation >
  Offline benchmarks); a dashed projection against the SLA line, labelled Estimate.
- **Say:** "Each score has a 90% conformal interval. The forecast extends the recent trend. It is an estimate, not a
  prediction that a fault will happen."

### Step 8. Demo C: honest fallback (5:15)
- **Do:** open **Data sources**, click the **Open5GS live** card (the lab is not running).
- **You should see:** after three failed polls, "**Open5GS live: disconnected**" in amber and a button
  **Switch to simulation (not live)**. Press it.
- **Say:** "If the real lab isn't there, the system says so. It stores nothing, turns amber and offers simulation,
  labelled as not live 5G telemetry."

### Step 9. Validation and audit (6:30)
- **Do:** open **Validation and audit**, then the Incident audit tab, then Offline benchmarks.
- **You should see:** INC-001 with a Provisional and then a Permitted record; INC-002 Escalated; the pass-mark table
  with easy, hard and lab columns, misses shown as missed.
- **Say:** "Every decision is recorded with each check. The pass-mark table shows easy, hard and lab results, including
  the ones we missed."

### Step 10. Close (7:30)
- **Say:** "It detects, explains and only simulates safe fixes. The limits are simulated data and simulated
  remediation."

**When you're done:** press Ctrl+C in the PowerShell window to stop the app.

---

## Part 5. Resetting and rehearsing without the browser

- Between demos: press **Clear faults** in the Fault injection box and wait for the previous incident to resolve, or
  stop `dev.py` and start it again for a clean slate. **Clear** in the incident bar only hides the incident.
- A quick check that the backend gives the right answers, with no clicking (the app must be running, second
  PowerShell window):

```powershell
cd C:\Users\sasha\nexus-5g
uv run --project backend python scripts/demo.py demo_a    # expects: scale_capacity, PERMITTED, simulated
uv run --project backend python scripts/demo.py demo_b    # expects: alternate_path, ESCALATED, "Blast radius 9 exceeds 4"
```

Each ends with "PASS: matches the expected output" when everything is right.

---

## Part 6. If something goes wrong

| Problem | Fix |
|---|---|
| `npm` says running scripts is disabled | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once |
| "Address already in use" / port 8000 or 5173 busy | An old run is still open. Close its window, or restart the laptop |
| Header doesn't say **Live** | Wait a few seconds; it reconnects by itself. Otherwise refresh the page |
| Diagnosis label says **LLM** instead of Offline rules | You started without `$env:LLM_PROVIDER = "offline"`. Stop and restart with it, or pick Offline rules in Data sources |
| Demo B doesn't show in the bar | Press **Clear faults** in the Fault injection box (not **Clear** in the bar, which only hides the incident), wait for INC-001 to resolve, then inject again; or open the newest incident from the Validation page |
| 3D twin is blank or slow | Tick **Reduce motion** in the header. If it is blank it switches to 2D by itself ("3D unavailable, showing 2D view"); that's expected behaviour, and you can say so |
| Recorded session shows no incident | It needs about 5 minutes after selection; select it before presenting, or open its incident with `?incident=<id>` |
| Screen narrower than 1024 px | Maximise the window or zoom the browser out |
| Laptop slowed down | Close Brave tabs; quit Ollama from the tray |

---

## Part 7. Self-check after practice

- [ ] I can explain the project in two sentences without notes.
- [ ] Demo A showed INC-001, `scale_capacity`, all six checks passed, Simulated card.
- [ ] Demo B showed `alternate_path` and "Blast radius 9 exceeds 4", Escalated to human review.
- [ ] Demo C showed "Open5GS live: disconnected" and the switch to simulation.
- [ ] The audit tab showed the records for both incidents.
- [ ] I finished in about 8 minutes.
- [ ] I can answer "Did you meet every pass mark?" honestly (no; the misses are on the Offline benchmarks tab).
- [ ] I can answer "Is this real 5G?" (simulated demo; a real Open5GS lab was run and recorded on this laptop).
