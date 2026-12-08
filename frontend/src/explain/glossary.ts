/**
 * Plain-word explainers behind every (i) icon (Stage 11, T101). Single source of truth: the InfoTip
 * component, the tests and the e2e suite all read this file. Each entry has a one-line definition,
 * why it matters on this screen, and what it is in this project (honest about simulated vs real).
 */
export interface Term {
  title: string;
  def: string;
  why: string;
  here: string;
}

const G = {
  // ---- KPIs ----
  latency_ms: {
    title: "Latency",
    def: "How long a packet takes to cross the network, in milliseconds.",
    why: "Rising latency is usually the first thing a user notices; most faults push it up.",
    here: "Measured per node every tick. In Simulation it is generated; on Open5GS live it comes from the lab's probes.",
  },
  packet_loss: {
    title: "Packet loss",
    def: "The share of packets that never arrive, shown as a percentage.",
    why: "Even 1 to 2 percent loss hurts calls and video; it points at a bad link or an overloaded node.",
    here: "Stored as a fraction 0 to 1 and shown as a percent. Missing values stay empty, never invented.",
  },
  throughput_mbps: {
    title: "Throughput",
    def: "How much data a node actually moves per second, in megabits per second.",
    why: "A drop in throughput while demand stays the same means traffic is being held back.",
    here: "Per-node value; the Dashboard shows the mean of nodes, or the ranked source node during an incident.",
  },
  cpu: {
    title: "CPU",
    def: "How busy the node's processor is, from 0 to 100 percent.",
    why: "A CPU near 100 percent with normal traffic is the signature of a CPU overload fault.",
    here: "Simulated nodes report it directly; in the lab it comes from container statistics.",
  },
  memory: {
    title: "Memory",
    def: "How much of the node's memory is in use.",
    why: "Memory that keeps growing is the typical sign of a degrading network function (VNF degradation).",
    here: "Shown as a percent. A quality chip says whether it was measured, derived or unavailable.",
  },
  prb_utilization: {
    title: "PRB utilisation",
    def: "How much of the radio (or transport) capacity is in use. PRB = physical resource block.",
    why: "When this is near full, new traffic queues up: that is congestion.",
    here: "Simulated for gNB and transport nodes. The real lab does not expose it, so it is marked unavailable there.",
  },
  // ---- faults ----
  fault_type: {
    title: "Fault type",
    def: "The kind of problem: congestion, CPU overload, VNF degradation, packet loss or latency spike.",
    why: "The fault type decides which actions are allowed; a wrong type means a wrong fix.",
    here: "Five types, each with its own simulator generator and a matching lab fault.",
  },
  fault_congestion: {
    title: "Congestion",
    def: "More traffic arrives than the node can carry.",
    why: "Latency and loss rise and throughput falls together, across everything behind that node.",
    here: "Injected by raising offered load; PRB utilisation is the deciding symptom.",
  },
  fault_cpu_overload: {
    title: "CPU overload",
    def: "The node's processor is saturated while traffic and memory look normal.",
    why: "Adding capacity fixes it; rerouting traffic does not.",
    here: "Injected by driving CPU up on one node.",
  },
  fault_vnf_degradation: {
    title: "VNF degradation",
    def: "The network function software itself slowly breaks down, often with memory growing.",
    why: "It needs the workload moved to a healthy host, which is a high-risk action.",
    here: "VNF = virtual network function. Injected as rising memory, CPU and latency.",
  },
  fault_packet_loss: {
    title: "Packet loss fault",
    def: "A lossy link or interface drops packets while load and CPU stay normal.",
    why: "Switching to another path is the usual fix.",
    here: "Injected as loss on one node's link; in the lab it is applied with traffic control.",
  },
  fault_latency_spike: {
    title: "Latency spike",
    def: "Delay jumps with no resource or loss symptom.",
    why: "Pinning traffic to a low-latency route usually helps.",
    here: "Injected as added delay on one node.",
  },
  severity: {
    title: "Severity",
    def: "How strong an injected fault is (0 to 1), or for an alert, warning versus fault.",
    why: "A mild fault may only raise a warning; a strong one opens an incident.",
    here: "You choose injection severity on the Dashboard. Alert severity comes from the risk score crossing thresholds.",
  },
  // ---- scoring ----
  risk: {
    title: "Risk score",
    def: "A number from 0 to 1: how much the latest window looks like a fault.",
    why: "It decides alerts and incidents. It describes now, not the future.",
    here: "A fault-classification score, not a forecast. Higher than about 0.6 is shown in rose.",
  },
  risk_class: {
    title: "Risk class",
    def: "How risky an action is to carry out: low, medium or high.",
    why: "Only low-risk actions may pass the safety gate automatically.",
    here: "Fixed per action in the approved catalogue; a model can never lower it.",
  },
  mechanism: {
    title: "Mechanism",
    def: "Which method produced the risk score.",
    why: "You should always know whether a number came from a trained model or from simple rules.",
    here: "temporal_gru or heuristic_fallback, shown beside every score. A third name, mlp_checkpoint, is reserved and never produced.",
  },
  temporal_gru: {
    title: "temporal_gru",
    def: "A small recurrent neural network that reads the last 12 time steps of a node's metrics.",
    why: "It sees how values change over time, not just the latest reading.",
    here: "Trained offline on simulated and lab windows; the checkpoint and its hash are listed on Intelligence, Provenance.",
  },
  mlp_checkpoint: {
    title: "mlp_checkpoint",
    def: "A reserved mechanism name from the roadmap for a snapshot (non-sequence) neural network.",
    why: "It is in the API's list of names, so it is explained here; it never labels a real score.",
    here: "Not implemented and never produced: no such model exists. Only temporal_gru and heuristic_fallback actually run.",
  },
  heuristic_fallback: {
    title: "heuristic_fallback",
    def: "Hand-written rules that turn metric deviations into a score.",
    why: "It keeps scoring alive when no model can run, and says so.",
    here: "Used while the model warms up or if no checkpoint loads. Set SCORER=heuristic to force it.",
  },
  calibration: {
    title: "Calibration",
    def: "Whether the score's interval has been checked against held-out data.",
    why: "Without calibration, an interval is just a guess.",
    here: "Calibrated, stale (labels went missing) or unavailable; shown beside every score.",
  },
  confidence: {
    title: "Confidence",
    def: "How sure the reasoner says it is about its diagnosis, from 0 to 1.",
    why: "The safety gate needs at least 0.70 before anything is simulated.",
    here: "Reported by the offline rules or the model. It is not calibrated, and the UI says so.",
  },
  conformal_interval: {
    title: "Conformal interval",
    def: "A range around the risk score that should contain the true label about 90 percent of the time.",
    why: "A wide range means the model is unsure; the gate escalates if it is wider than 0.30.",
    here: "Split conformal method, calibrated on held-out windows. Coverage is an average, not a guarantee.",
  },
  coverage: {
    title: "Coverage",
    def: "How often the interval actually contained the true answer on test data.",
    why: "It shows whether the 90 percent target holds in practice.",
    here: "Measured offline for Simulation (easy), Simulation (hard) and Lab data.",
  },
  // ---- forecast ----
  forecast: {
    title: "Forecast",
    def: "Where each metric is heading in the next 1, 3 and 5 minutes if the recent trend continues.",
    why: "It gives an early hint before a limit is crossed.",
    here: "A trend extrapolation, labelled Estimate. It is not a prediction of faults.",
  },
  sla: {
    title: "SLA",
    def: "Service level agreement: the limits a slice promises, such as maximum latency.",
    why: "Crossing an SLA limit means users of that slice get worse service than promised.",
    here: "Limits per slice are in config/sla.yaml (for example URLLC latency 10 ms).",
  },
  time_to_breach: {
    title: "Time to breach",
    def: "How long until the trend line crosses the SLA limit.",
    why: "It tells the operator how much time is left to act.",
    here: "From the forecast trend; empty when no breach is projected, 'already beyond' when it has happened.",
  },
  // ---- safety gate ----
  safety_gate: {
    title: "Safety gate",
    def: "A fixed checklist that every proposed action must pass before it is simulated.",
    why: "It stops unsafe or unsupported actions, whatever the reasoner said.",
    here: "Six checks with limits from config/safety.yaml. Any failure escalates to a human. Nothing real is changed.",
  },
  check_confidence: {
    title: "Confidence check",
    def: "Is the diagnosis confidence at least 0.70?",
    why: "A shaky diagnosis should not drive an action.",
    here: "Compares the reasoner's confidence with min_confidence in config/safety.yaml.",
  },
  check_risk_class: {
    title: "Risk class check",
    def: "Is the action low risk?",
    why: "Medium and high risk actions always need a person.",
    here: "Uses the worse of the catalogue risk and the reasoner's claim.",
  },
  check_blast_radius: {
    title: "Blast radius check",
    def: "How many components would the action touch? It must be 4 or fewer.",
    why: "An action on a shared node can disturb many slices at once.",
    here: "Counted from the topology graph. A shared router usually exceeds 4, which is Demo B.",
  },
  check_downtime: {
    title: "Downtime check",
    def: "How long would the action interrupt service? It must be 10 s or less.",
    why: "Long interruptions are worse than many faults.",
    here: "Estimated downtime per action comes from the catalogue (config/effects.yaml).",
  },
  check_uncertainty: {
    title: "Uncertainty check",
    def: "Is the risk interval narrow enough? Its width must be 0.30 or less.",
    why: "If the model is unsure, a person should decide.",
    here: "Uses the conformal interval width. If calibration is unavailable the check is reported as not evaluated.",
  },
  check_action_valid: {
    title: "Action valid check",
    def: "Is this action an approved response to this fault type, and did the output validate?",
    why: "It blocks a fix that does not match the problem, or a reply that broke the rules.",
    here: "Checked against the catalogue's valid_for list.",
  },
  blast_radius: {
    title: "Blast radius",
    def: "The number of network components an action would affect.",
    why: "Bigger means more can go wrong; the limit here is 4.",
    here: "Counted on the 12-node topology.",
  },
  downtime: {
    title: "Downtime",
    def: "The estimated seconds of interruption while an action is applied.",
    why: "The gate allows at most 10 s.",
    here: "A catalogue estimate per action, not a measurement.",
  },
  permitted: {
    title: "Permitted",
    def: "Every safety check passed, so the action may be simulated.",
    why: "It is the only state in which an outcome is estimated.",
    here: "Permitted means simulated, never applied to a real network.",
  },
  escalated: {
    title: "Escalated",
    def: "At least one check failed, so the decision goes to a human.",
    why: "This is the safe rejection: the failing check is named and nothing runs.",
    here: "No simulation happens for an escalated incident.",
  },
  simulated: {
    title: "Simulated",
    def: "The effect of an action is estimated by a model of the network, not carried out.",
    why: "The system never touches real configuration, routes or resources.",
    here: "Even on the Open5GS lab, remediation is simulated only.",
  },
  action_catalogue: {
    title: "Approved action catalogue",
    def: "The fixed list of five actions the system may ever propose.",
    why: "A model cannot invent an action outside this list.",
    here: "Defined in config/effects.yaml with risk, downtime and the faults each one fits.",
  },
  action_scale_capacity: {
    title: "scale_capacity",
    def: "Add compute and radio or transport capacity to the faulted node.",
    why: "Fits congestion and CPU overload.",
    here: "Low risk, about 4 s downtime. Simulated only.",
  },
  action_reroute_slice: {
    title: "reroute_slice",
    def: "Move the slice's traffic to a different path through the transport network.",
    why: "Fits packet loss, latency spikes and congestion.",
    here: "Medium risk, about 6 s downtime, so it always escalates. Simulated only.",
  },
  action_alternate_path: {
    title: "alternate_path",
    def: "Switch the affected link to a pre-provisioned backup path.",
    why: "Fits packet loss, congestion and latency spikes.",
    here: "Low risk, about 2 s downtime. Simulated only.",
  },
  action_migrate_workload: {
    title: "migrate_workload",
    def: "Move the faulted network function to a healthy host.",
    why: "Fits VNF degradation and CPU overload.",
    here: "High risk, about 25 s downtime, so it always escalates. Simulated only.",
  },
  action_low_latency_route: {
    title: "low_latency_route",
    def: "Pin the affected flows to a low-latency forwarding class.",
    why: "Fits latency spikes and congestion.",
    here: "Low risk, about 1 s downtime. Simulated only.",
  },
  // ---- diagnosis and XAI ----
  diagnosis: {
    title: "Diagnosis",
    def: "The system's best explanation of which component is at fault and why.",
    why: "It decides which action is proposed.",
    here: "Made by the offline rules or a local model from numbered evidence. A model only proposes; it never executes.",
  },
  offline_rules: {
    title: "Offline rules",
    def: "A deterministic, hand-written reasoner that needs no model or network.",
    why: "It is the fallback whenever a model is missing, slow or gives an invalid answer.",
    here: "Reads metrics, topology and the knowledge base.",
  },
  llm_reasoner: {
    title: "LLM reasoner",
    def: "A language model that reads the evidence and proposes a diagnosis as JSON.",
    why: "It can weigh mixed evidence, but its output is checked before use.",
    here: "A local Ollama model by default, with a 90 s budget. Invalid output falls back to the offline rules.",
  },
  schema_valid: {
    title: "Schema valid",
    def: "The reply has every required field in the right format.",
    why: "A malformed reply is never trusted.",
    here: "Checked with strict Pydantic validation.",
  },
  output_validation: {
    title: "Output validation",
    def: "The checks run on the reasoner's answer before anyone sees it.",
    why: "It catches wrong formats, unknown actions and unsupported evidence.",
    here: "If a check fails, the offline diagnosis is used and human review is requested.",
  },
  provisional: {
    title: "Provisional diagnosis",
    def: "An early diagnosis made quickly, on which nothing is done.",
    why: "It shows a first answer fast while the full check runs.",
    here: "Stored as its own audit row; a later confirmed row links back to it.",
  },
  confirmed: {
    title: "Confirmed diagnosis",
    def: "The re-check that follows a provisional diagnosis; this one goes to the safety gate.",
    why: "Only the confirmed answer can lead to a simulated action.",
    here: "The audit shows what changed between the two.",
  },
  evidence: {
    title: "Evidence",
    def: "Numbered facts given to the reasoner: abnormal metrics, learned edges, neighbours and past incidents.",
    why: "A diagnosis can only cite evidence it was given, so you can trace every claim.",
    here: "Passed as delimited data; the reasoner cites IDs such as E1, E2.",
  },
  graphrag: {
    title: "GraphRAG",
    def: "Looking up similar past incidents by walking a graph of incidents, symptoms, actions and nodes.",
    why: "Past cases with the same symptoms suggest the likely cause and fix.",
    here: "Searches the written knowledge base and real lab sessions. Supporting evidence, not proof.",
  },
  causal_graph: {
    title: "Causal graph",
    def: "A learned map of which metric tends to drive which, for example load pushing latency up.",
    why: "It helps separate the source of a fault from its side effects.",
    here: "Learned with NOTEARS from normal data. Plausible, not proven causal.",
  },
  shap: {
    title: "SHAP",
    def: "A method that shows how much each input pushed a model's score up or down.",
    why: "It names the metrics behind a score.",
    here: "Applied to an auxiliary random forest, not to the GRU itself, and labelled that way.",
  },
  attention: {
    title: "Attention",
    def: "Weights showing which of the last 12 time steps the GRU leaned on most.",
    why: "It hints when the change started.",
    here: "Not a full explanation of the model; shown with that disclaimer.",
  },
  localisation: {
    title: "Localisation",
    def: "Ranking which node is most likely the source, not just where the alarm went off.",
    why: "Faults spread downstream; fixing the wrong node does nothing.",
    here: "Uses scores, topology and which node changed first (onset lag).",
  },
  digital_twin: {
    title: "Digital twin",
    def: "A live picture of the 12-node network coloured by risk.",
    why: "It shows at a glance where the trouble is and what depends on it.",
    here: "A visual state, not a protocol simulator. Falls back to 2D if 3D cannot run.",
  },
  slice: {
    title: "Network slice",
    def: "A virtual network for one kind of service: eMBB (broadband), URLLC (low latency) or mMTC (many devices).",
    why: "Each slice has different limits, so the same delay can be fine on one and a breach on another.",
    here: "Three slices, four nodes each, sharing transport.",
  },
  // ---- data ----
  data_source: {
    title: "Data source",
    def: "Where the telemetry on screen comes from right now.",
    why: "Simulated data must never be mistaken for a real network.",
    here: "Always shown in the header and the incident bar.",
  },
  source_simulation: {
    title: "Simulation",
    def: "Synthetic telemetry from the built-in simulator (12 nodes, 3 slices, seed 42).",
    why: "It is reproducible and has ground truth, so results can be checked.",
    here: "The default and the primary demo. Never labelled as live 5G.",
  },
  source_open5gs_live: {
    title: "Open5GS live",
    def: "Telemetry from the real Open5GS core and UERANSIM radio running in the lab.",
    why: "It shows the system on a real, if small, 5G setup.",
    here: "Only shown as live when the lab is actually answering.",
  },
  source_open5gs_recorded: {
    title: "Open5GS recorded",
    def: "A replay of a capture taken earlier from the real lab.",
    why: "A reliable fallback for the demo when the lab is not running.",
    here: "Real data, replayed; labelled recorded, never live.",
  },
  source_upload: {
    title: "Upload",
    def: "Telemetry or topology from a file you uploaded.",
    why: "Lets you test the pipeline on your own data.",
    here: "Validated on upload; a bad file stores nothing.",
  },
  metric_quality: {
    title: "Metric quality",
    def: "How a value was obtained: measured, derived, substituted or unavailable.",
    why: "A derived or missing value should not be trusted like a measured one.",
    here: "Missing metrics stay empty with a flag; nothing is invented.",
  },
  observatory: {
    title: "Observatory",
    def: "A side-by-side check of the active source against a shadow source.",
    why: "It shows how real data differs from simulated data.",
    here: "Compares metric distributions; read only.",
  },
  audit_entry: {
    title: "Audit entry",
    def: "A stored record of one decision: diagnosis, gate result, action and who answered.",
    why: "It is the evidence trail; anyone can check later what the system did and why.",
    here: "Saved in the database with source and reasoner; Export JSON downloads it.",
  },
  provenance: {
    title: "Provenance",
    def: "The chain of steps that produced a result, from raw data to decision.",
    why: "Every number can be traced back to where it came from.",
    here: "Lists the data, model checkpoint, graph and reasoner used.",
  },
  // ---- validation ----
  precision: {
    title: "Precision",
    def: "Of all the alarms raised, the share that were real faults.",
    why: "Low precision means many false alarms.",
    here: "Measured on held-out simulated sets and lab sessions with known ground truth.",
  },
  recall: {
    title: "Recall",
    def: "Of all the real faults, the share that raised an alarm.",
    why: "Low recall means faults are missed.",
    here: "Measured on the same held-out sets as precision.",
  },
  f1: {
    title: "F1",
    def: "One number that balances precision and recall.",
    why: "Useful to compare detectors fairly.",
    here: "Reported per evaluation set.",
  },
  threshold_baseline: {
    title: "Threshold baseline",
    def: "The simplest detector: raise an alarm when a metric crosses a fixed limit.",
    why: "A learned model is only worth it if it beats this.",
    here: "Run on the same data as the GRU and the heuristic scorer.",
  },
  benchmark: {
    title: "Offline benchmark",
    def: "Scores measured once on held-out data, not live.",
    why: "They back the claims with evidence.",
    here: "Read from the results/ files; never edited by hand.",
  },
} as const satisfies Record<string, Term>;

export type TermKey = keyof typeof G;
export const GLOSSARY: Record<TermKey, Term> = G;
export const TERM_KEYS = Object.keys(G) as TermKey[];

/** Glossary key for values the backend returns (mechanism, source, fault, action, check name). */
export const KEY_FOR: Record<string, TermKey> = {
  temporal_gru: "temporal_gru",
  mlp_checkpoint: "mlp_checkpoint",
  heuristic_fallback: "heuristic_fallback",
  simulation: "source_simulation",
  open5gs_live: "source_open5gs_live",
  open5gs_recorded: "source_open5gs_recorded",
  upload: "source_upload",
  congestion: "fault_congestion",
  cpu_overload: "fault_cpu_overload",
  vnf_degradation: "fault_vnf_degradation",
  latency_spike: "fault_latency_spike",
  scale_capacity: "action_scale_capacity",
  reroute_slice: "action_reroute_slice",
  alternate_path: "action_alternate_path",
  migrate_workload: "action_migrate_workload",
  low_latency_route: "action_low_latency_route",
  Confidence: "check_confidence",
  "Risk class": "check_risk_class",
  "Blast radius": "check_blast_radius",
  Downtime: "check_downtime",
  Uncertainty: "check_uncertainty",
  "Action valid": "check_action_valid",
  permitted: "permitted",
  escalated: "escalated",
};

export const termFor = (value: string | null | undefined, fallback: TermKey): TermKey =>
  (value != null && KEY_FOR[value]) || fallback;
