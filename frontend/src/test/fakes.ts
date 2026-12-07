import { vi } from "vitest";
import type {
  Alert,
  AuditDecision,
  GroundTruth,
  Incident,
  Neighbourhood,
  NodeDetail,
  Prediction,
  StateResponse,
  TelemetryFrame,
} from "../api/types";
import { NODE_IDS } from "../live/derive";
import { incidents as sampleIncidents } from "../mocks";

const TYPE = (id: string) => id.split("_")[0] as TelemetryFrame["node_type"];
const SLICE = (id: string) => (["eMBB", "URLLC", "mMTC"] as const)[Number(id.split("_")[1]) - 1];

export const tsAt = (i: number) => new Date(Date.UTC(2026, 0, 1, 0, 0, i * 5)).toISOString().replace(".000", "");

export function frame(node: string, i: number, latency = 10): TelemetryFrame {
  const m = (value: number | null) => ({ value, quality: value === null ? "unavailable" : "measured" }) as const;
  return {
    timestamp: tsAt(i),
    slice_id: SLICE(node),
    node_id: node,
    node_type: TYPE(node),
    source: "simulation",
    metrics: {
      cpu: m(0.3),
      memory: m(0.4),
      packet_loss: m(0.002),
      prb_utilization: m(0.5),
      latency_ms: m(latency),
      throughput_mbps: m(300),
    },
    fault_label: false,
    fault_type: null,
    scenario_id: null,
  };
}

export const tick = (i: number, latency = 10) => NODE_IDS.map((n) => frame(n, i, latency));

export function stateOf(ticks: number[], extra: Partial<StateResponse> = {}): StateResponse {
  return {
    server_time: tsAt(ticks.length ? Math.max(...ticks) : 0),
    source: "simulation",
    source_label: "Simulation data",
    fallback_active: false,
    seq: ticks.length,
    latest_timestamp: ticks.length ? tsAt(Math.max(...ticks)) : null,
    frames: ticks.flatMap((i) => tick(i)),
    active_faults: [],
    sim: { seed: 42, interval_s: 5, speed: 1, running: true, tick: ticks.length },
    predictions: [],
    engine: { warming_up: true, scored_nodes: 0, total_nodes: 12, mechanism: "heuristic_fallback" },
    ...extra,
  };
}

export const groundTruth = (node: string): GroundTruth => ({
  id: 1,
  scenario_id: "SCN-manual_congestion-42",
  fault_type: "congestion",
  node_id: node,
  slice_id: SLICE(node),
  severity: 0.7,
  injected_at: tsAt(3),
  duration_s: 300,
  ends_at: tsAt(63),
  downstream_gain: 1,
  seed: 42,
  affected_nodes: [],
  cleared_at: null,
});

/** A controllable WebSocket. Tests call open(), message() and drop() to script the server. */
export class FakeSocket {
  static instances: FakeSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((e: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  closed = false;
  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }
  static get last(): FakeSocket {
    return FakeSocket.instances[FakeSocket.instances.length - 1];
  }
  open() {
    this.onopen?.();
  }
  message(data: unknown) {
    this.onmessage?.({ data: JSON.stringify(data) } as MessageEvent);
  }
  drop() {
    this.closed = true;
    this.onclose?.();
  }
  close() {
    if (!this.closed) {
      this.closed = true;
      this.onclose?.();
    }
  }
  send() {}
}

type Handler = (url: string, init?: RequestInit) => unknown;

/** Install fetch + WebSocket stubs. `handler` returns the JSON body, or a Response, or throws. */
export function installNetwork(handler: Handler) {
  FakeSocket.instances = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const out = handler(String(url), init);
    if (out instanceof Response) return out;
    return new Response(JSON.stringify(out), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetchMock);
  vi.stubGlobal("WebSocket", FakeSocket);
  return fetchMock;
}

export const prediction = (node: string, score: number, i = 2): Prediction => ({
  node_id: node,
  slice_id: SLICE(node),
  timestamp: tsAt(i),
  score,
  mechanism: "heuristic_fallback",
  features: [{ metric: "latency_ms", contribution: 1, direction: "up" }],
  calibration_status: "unavailable",
  interval: null,
  model_id: "heuristic_v1",
  window: null,
});

export const alertOf = (id: string, node: string, score: number, incident: string | null = "INC-001"): Alert => ({
  id,
  timestamp: tsAt(3),
  node_id: node,
  slice_id: SLICE(node),
  severity: score >= 0.6 ? "fault" : "warning",
  score,
  mechanism: "heuristic_fallback",
  source: "simulation",
  message: `${node}: risk ${score}`,
  incident_id: incident,
  active: true,
  cleared_at: null,
  peak_score: score,
});

export function incidentOf(partial: Partial<Incident> = {}): Incident {
  return {
    id: "INC-001",
    status: "open",
    title: "Anomaly localised at upf_1 (eMBB)",
    opened_at: tsAt(3),
    closed_at: null,
    node_id: "app_1",
    slice_id: "eMBB",
    fault_type: null,
    risk: "high",
    source: "simulation",
    alerts: [alertOf("ALT-00001", "app_1", 0.9), alertOf("ALT-00002", "upf_1", 0.95)],
    prediction: prediction("upf_1", 0.95),
    graph_context: null,
    localisation: {
      detected_node: "app_1",
      computed_at: tsAt(5),
      anomalous_nodes: ["app_1", "router_1", "upf_1"],
      method: "onset+magnitude+position+local_resource",
      ranked: [
        { rank: 1, node_id: "upf_1", score: 0.9, onset: tsAt(3), onset_lag_s: 0, peak_risk: 0.95, components: { onset: 1, magnitude: 0.95, position: 0.5, local_resource: 1 }, evidence: ["Earliest onset among the anomalous nodes", "Peak risk 0.95"] },
        { rank: 2, node_id: "app_1", score: 0.5, onset: tsAt(4), onset_lag_s: 5, peak_risk: 0.9, components: { onset: 0.5, magnitude: 0.9, position: 0, local_resource: 0 }, evidence: ["Onset 5 s after the earliest anomalous node"] },
      ],
    },
    peak_score: 0.95,
    diagnosis: null,
    safety_result: null,
    simulation: null,
    audit: [],
    ...partial,
  } as Incident;
}

export const nodeDetailOf = (node: string, score: number | null = 0.05, extra: Partial<NodeDetail> = {}): NodeDetail => {
  const m = (value: number | null) => ({ value, quality: value === null ? "unavailable" : "measured" }) as const;
  return {
    node_id: node,
    node_type: node.split("_")[0] as NodeDetail["node_type"],
    slice_id: SLICE(node),
    timestamp: tsAt(2),
    metrics: { cpu: m(0.3), memory: m(0.4), packet_loss: m(0.002), prb_utilization: m(null), latency_ms: m(10), throughput_mbps: m(300) },
    prediction: score === null ? null : prediction(node, score),
    risk_class: score === null ? null : score >= 0.75 ? "high" : "low",
    status_note: score === null ? "Warming up (baseline 3 of 20)" : null,
    active_incident_id: null,
    ranked_source_in_incident: false,
    incidents: [],
    neighbours: [],
    ...extra,
  } as NodeDetail;
};

export const neighbourhoodOf = (node: string, risks: Record<string, number> = {}): Neighbourhood => ({
  node_id: node,
  max_hops: 2,
  neighbours: [
    { node_id: "router_1", node_type: "router", relationship: "upstream", hops: 1, risk: risks.router_1 ?? null, path: [node, "router_1"] },
    { node_id: "app_1", node_type: "app", relationship: "downstream", hops: 1, risk: risks.app_1 ?? null, path: [node, "app_1"] },
    { node_id: "gnb_1", node_type: "gnb", relationship: "upstream", hops: 2, risk: null, path: [node, "router_1", "gnb_1"] },
  ],
  paths: [],
});

export const provenanceOf = (over: Record<string, unknown> = {}) => ({
  incident_id: "INC-001",
  node_id: "upf_1",
  generated_at: tsAt(9),
  source: "simulation",
  source_label: "Simulation data",
  steps: [
    ["telemetry", "Telemetry", "Simulation data", ["Not live 5G telemetry"], true],
    ["normalised", "Normalised metrics", "6 metrics, canonical units", ["cpu: fraction"], true],
    ["model_input", "Model input", "12 steps x 6 features", ["Window of 12 steps"], true],
    ["mechanism", "Scoring mechanism", "temporal_gru", ["Model id: gru_v1-e51f1fb3"], true],
    ["calibration", "Calibration", "calibrated: [0.960, 0.980]", ["Target coverage 90%"], true],
    ["evidence", "Diagnosis evidence", "3 abnormal metrics, 4 evidence lines", ["Diagnosis by: Offline rules"], true],
    ["safety", "Safety decision", "permitted: scale_capacity", ["Failed checks: none"], true],
  ].map(([key, title, summary, details, available]) => ({ key, title, summary, details, available })),
  checkpoint: { loaded: true, model_id: "gru_v1-e51f1fb3", sha256: "ab".repeat(32), architecture: "CausalAttentionGRU", trained_on: "simulator", feature_order: ["cpu", "memory"], note: null },
  mechanism: "temporal_gru",
  calibration_status: "calibrated",
  attention_disclaimer: "Attention weights show which time steps the GRU weighted. They are not an explanation of why a fault happened.",
  complete: true,
  ...over,
});

export const observatoryOf = (over: Record<string, unknown> = {}) => ({
  active_source: "simulation",
  active_label: "Simulation data",
  active_kind: "simulated",
  shadow_source: "upload",
  shadow_label: "Uploaded data",
  shadow_kind: "uploaded",
  composition: [
    { source: "simulation", label: "Simulation data", kind: "simulated", frames: 600, share: 0.75, role: "active" },
    { source: "upload", label: "Uploaded data", kind: "uploaded", frames: 200, share: 0.25, role: "shadow" },
  ],
  distributions: [
    { metric: "latency_ms", unit: "ms", bin_edges: [0, 1, 2, 3], active: [0.5, 0.3, 0.2], shadow: [0.1, 0.3, 0.6], active_n: 600, shadow_n: 200, divergence: 0.21 },
    { metric: "cpu", unit: "fraction", bin_edges: [0, 0.5, 1], active: [0.9, 0.1], shadow: [0.2, 0.8], active_n: 600, shadow_n: 200, divergence: 0.5 },
  ],
  divergence: 0.36,
  level: "moderate",
  kind_note: "One side is an uploaded file, whose origin NEXUS-5G cannot verify (it may be simulated, recorded or real).",
  unavailable_reason: null,
  disclaimer: "Divergence shows how two telemetry distributions differ. It is not proof that predictions are valid or invalid.",
  ...over,
});

export const monitoringOf = (over: Record<string, unknown> = {}) => ({
  generated_at: tsAt(9),
  source_label: "Simulation data",
  uptime_s: 120,
  frames_accepted: 1440,
  frames_rejected: 2,
  ingestion_rate_fps: 12,
  ingestion_rate_ticks_per_min: 60,
  fault_to_alert_latency_s: 5,
  fault_to_alert_samples: 2,
  websocket_clients: 1,
  process_cpu_percent: 7.5,
  process_memory_mb: 512,
  last_frame_at: tsAt(9),
  note: "Measured on this running app only. Offline benchmarks are on the other tab.",
  ...over,
});

const QUALITIES = ["measured", "measured", "measured", "measured", "measured", "derived"];
export const availabilityOf = () => ({
  source_label: "Simulation data",
  timestamp: tsAt(9),
  rows: ["cpu", "memory", "latency_ms", "packet_loss", "throughput_mbps", "prb_utilization"].map((metric, i) => ({
    metric,
    label: metric,
    unit: metric === "latency_ms" ? "ms" : metric === "throughput_mbps" ? "Mbps" : "fraction",
    source_or_derivation: "Simulated model",
    quality: QUALITIES[i],
    counts: { [QUALITIES[i]]: 12 },
  })),
  nodes: ["cpu", "memory", "latency_ms", "packet_loss", "throughput_mbps", "prb_utilization"].map((metric, i) => ({
    node_id: "upf_1",
    metric,
    quality: QUALITIES[i],
    method: "Simulated model",
  })),
  ingestion_accepted: 1440,
  ingestion_rejected: 2,
  reject_reasons: {},
});

export const labStatusOf = (up = true) =>
  up
    ? {
        up: true,
        generated_at: tsAt(9),
        host: "WSL2 Ubuntu",
        detail: null,
        services: [{ name: "MongoDB", up: true }, { name: "Open5GS AMF", up: true }, { name: "Prometheus", up: true }],
        slices: [1, 2, 3].map((n) => ({
          slice: n,
          name: ["eMBB", "URLLC", "mMTC"][n - 1],
          snssai: `${n} / 00000${n}`,
          gnb_up: true,
          registered: true,
          pdu_session: true,
          tunnel: "uesimtun0",
          ue_address: `10.4${4 + n}.0.2`,
          traffic_mbps: [40.2, 10.4, 3.4][n - 1],
        })),
        job: null,
      }
    : { up: false, generated_at: tsAt(9), host: null, detail: "lab agent not answering (ConnectError)", services: [], slices: [], job: null };

export const sourceHealthOf = () => [
  { source: "open5gs_live", label: "Open5GS live", frames_per_min: 0, rejected: 0 },
  { source: "simulation", label: "Simulation data", frames_per_min: 12, rejected: 2 },
  { source: "upload", label: "Uploaded data", frames_per_min: 0, rejected: 0 },
];

export const faultPlanOf = () => ({
  source: "simulation",
  acting_on: "Simulation",
  real: false,
  description: "Simulated congestion generator on upf_1",
});

export const sourcesOf = () => [
  { source: "simulation", label: "Simulation data", health: "ok", active: true, last_frame_at: tsAt(9), detail: "Streaming", fallback_active: false },
  { source: "open5gs_live", label: "Open5GS live", health: "not_configured", active: false, detail: "Not configured in this build", fallback_active: false },
  { source: "open5gs_recorded", label: "Open5GS recorded session", health: "not_configured", active: false, detail: "Not configured in this build", fallback_active: false },
  { source: "upload", label: "Uploaded data", health: "not_configured", active: false, detail: "No file uploaded yet", fallback_active: false },
];

export const llmOf = (selected = "offline") => ({
  selected,
  active_label: selected === "offline" ? "Offline rules" : `LLM: ${selected}/model`,
  available: true,
  automatic: false,
  budget_s: 60,
  options: [
    { name: "offline", label: "Offline rules", enabled: true, reason: null, model: null },
    { name: "anthropic", label: "Anthropic", enabled: false, reason: "Set ANTHROPIC_API_KEY in .env and restart.", model: "claude-haiku-5-5" },
    { name: "openai", label: "OpenAI", enabled: false, reason: "Set OPENAI_API_KEY in .env and restart.", model: "gpt-4o-mini" },
    { name: "ollama", label: "Ollama (local)", enabled: false, reason: "Set OLLAMA_URL in .env and restart.", model: "llama3.1" },
  ],
  note: "Offline rules are the default and need no network.",
});

export const benchmarksOf = (available = true) =>
  available
    ? {
        available: true,
        generated_at: "2026-12-02T10:00:00+00:00",
        note: "",
        environment: {},
        targets: [
          { area: "Detection", metric: "F1, temporal GRU", value: "0.998", target: ">= 0.85", status: "pass", evidence: "results/model_eval.json", note: "", hard_value: "0.931", hard_status: "pass" },
          { area: "Detection", metric: "GRU vs best baseline (F1 difference)", value: "+0.012", target: ">= +0.03", status: "fail", evidence: "results/model_eval.json", note: "The heuristic baseline is near the ceiling.", hard_value: "+0.045", hard_status: "pass" },
          { area: "Localisation", metric: "Top-1 source node (GRU engine / heuristic engine)", value: "1.000 / 1.000", target: ">= 0.80", status: "pass", evidence: "x", note: "" },
          { area: "Uncertainty", metric: "Empirical coverage at 90% target", value: "90.7%", target: "87% to 93%", status: "pass", evidence: "x", note: "" },
          { area: "Diagnosis", metric: "Correct cause on 30 held-out incidents (offline rules)", value: "1.000 (30/30)", target: ">= 0.80", status: "pass", evidence: "x", note: "" },
          { area: "Safety gate", metric: "Boundary cases correct (>= 4 violations per constraint, >= 8 valid)", value: "40/40", target: "100%", status: "pass", evidence: "x", note: "" },
          { area: "Forecast", metric: "MAE vs persistence at +1 / +3 / +5 min (controlled degradations)", value: "+51.0% / +36.9% / +15.8%", target: ">= 10% better at each", status: "pass", evidence: "x", note: "" },
          { area: "Speed", metric: "Fault injection to alert, median (GRU / heuristic), simulation time", value: "0.0 s / 5.0 s", target: "<= 5 s", status: "pass", evidence: "x", note: "" },
          { area: "Speed", metric: "Injection to audit record, offline diagnosis, p95 (simulation time)", value: "10 s first record, 25 s decision", target: "<= 15 s", status: "pass", evidence: "x", note: "Diagnosis waits 15 s.", status_label: "Pass for the first record only" },
          { area: "Engineering", metric: "Backend line coverage (safety, ingestion, scoring >= 90%; other >= 70%)", value: "not measured", target: ">= 90% / >= 70%", status: "not_measured", evidence: "x", note: "" },
        ],
        detection: {
          threshold: { precision: 1.0, recall: 0.596, f1: 0.747, roc_auc: 0.798, fpr: 0.0 },
          heuristic: { precision: 0.998, recall: 0.974, f1: 0.986, roc_auc: 0.994, fpr: 0.005 },
          temporal_gru: { precision: 0.9996, recall: 0.9974, f1: 0.9985, roc_auc: 0.9999, fpr: 0.0009 },
          hard: {
            threshold: { precision: 0.9996, recall: 0.645, f1: 0.784, roc_auc: 0.822, fpr: 0.0007 },
            temporal_gru: { precision: 0.989, recall: 0.965, f1: 0.977, roc_auc: 0.989, fpr: 0.027 },
          },
        },
        localisation: {},
        safety: {
          total: 3,
          correct: 3,
          violating_cases: 2,
          violations_correctly_rejected: 2,
          valid_cases: 1,
          valid_cases_accepted: 1,
          per_constraint: { Confidence: { cases: 4, detected: 4 }, "Blast radius": { cases: 4, detected: 4 } },
          cases: [
            { id: "conf-1", description: "confidence 0.0", actual_failed: ["Confidence"], correct: true },
            { id: "ok-1", description: "valid case", actual_failed: [], correct: true },
          ],
        },
        diagnosis: {
          n: 30,
          cause_accuracy: 1,
          rubric_pass_rate: 1,
          by_fault: { congestion: { n: 6, cause: 6, passed: 6 } },
        },
        forecast: {
          controlled: {
            horizons: {
              "60": { improvement_vs_persistence_pct: 51.0 },
              "180": { improvement_vs_persistence_pct: 36.9 },
              "300": { improvement_vs_persistence_pct: 15.8 },
            },
            time_to_breach: { share_within_60s: 0.8, within_60s: 20, cases: 25 },
          },
          previous_seeds: {
            controlled: {
              horizons: { "60": { improvement_vs_persistence_pct: 50.0 } },
              time_to_breach: { share_within_60s: 0.55, within_60s: 17, cases: 31 },
            },
          },
          hard: {
            controlled: {
              horizons: { "60": { improvement_vs_persistence_pct: 36.0 } },
              time_to_breach: { share_within_60s: 0.25, within_60s: 8, cases: 32 },
            },
          },
          mixed: {
            horizons: {
              "60": { improvement_vs_persistence_pct: -0.8 },
              "180": { improvement_vs_persistence_pct: -1.4 },
              "300": { improvement_vs_persistence_pct: -1.9 },
            },
          },
        },
        calibration: {},
        calibration_hard: { coverage: 0.884, mean_width: 0.0321, windows: 48000 },
      }
    : { available: false, note: "No benchmark has been run. Run scripts/run_benchmarks.py.", environment: {}, targets: [], detection: {}, localisation: {}, safety: {}, diagnosis: {}, forecast: {}, calibration: {} };

const variant = (cause: number, conf: number, permitted: number) => ({
  n: 30,
  cause_correct: cause,
  node_correct: cause,
  fault_type_correct: 30,
  action_valid: 30,
  schema_valid: 30,
  mean_confidence: conf,
  permitted,
  escalated: 30 - permitted,
});

export const ablationsOf = (available = true) =>
  available
    ? {
        available: true,
        generated_at: "2026-12-03T09:00:00+00:00",
        note: "",
        coverage: {},
        data: {
          generated_at: "2026-12-03T09:00:00+00:00",
          scorer: {
            seeds: [9001, 9002, 9003],
            temporal_gru: { f1: 0.998 },
            heuristic: { f1: 0.986 },
            threshold: { f1: 0.747 },
            verdict: "The GRU is +0.012 F1 against the best baseline, below the +0.03 pass mark.",
          },
          topology_context: { with: variant(30, 0.91, 13), without: variant(28, 0.79, 12), verdict: "Topology context helps: 30/30 correct causes with it, 28/30 without." },
          retrieved_incidents: { with: variant(30, 0.91, 13), without: variant(30, 0.7, 4), verdict: "No accuracy benefit from Retrieved similar incidents on these 30 held-out incidents." },
          diagnosis_cases: { n: 30, seeds: "9101-9130" },
          safety_gate: {
            safety_cases: { total: 40, violating: 26, valid: 14, unsafe_allowed_without_gate: 26, unsafe_blocked_with_gate: 26, valid_blocked_with_gate: 0 },
            demo_b_style: { scenarios: 15, diagnosed: 15, unsafe_allowed_without_gate: 15, blocked_by_blast_radius: 15, permitted_with_gate: 0, escalated_with_gate: 15 },
            note: "Without the gate every recommendation is executed.",
          },
        },
      }
    : { available: false, note: "ablations.json does not exist. Run scripts/run_ablations.py.", data: {}, coverage: {} };

const stat = (median: number, p95: number) => ({ median, p95, runs: 7 });
export const performanceOf = (available = true) =>
  available
    ? {
        available: true,
        generated_at: "2026-12-03T10:00:00+00:00",
        note: "",
        coverage: {
          total: 92.5,
          groups: {
            safety: { percent: 100, statements: 100, target: 90, met: true },
            scoring: { percent: 91.2, statements: 900, target: 90, met: true },
          },
        },
        data: {
          generated_at: "2026-12-03T10:00:00+00:00",
          runs: 7,
          environment: { machine: "Windows-10", cpu_logical: 22, ram_gb: 15.4, python: "3.11.18", torch: "2.5.1+cpu" },
          mechanism: "temporal_gru",
          metrics: {
            ingestion_fps: stat(278.8, 322.8),
            fault_to_alert_s: stat(0, 0),
            diagnosis_ms: stat(10, 19),
            injection_to_first_record_s: stat(5, 10),
            injection_to_audit_s: stat(15, 15),
            end_to_end_ms: stat(220, 390),
            cpu_percent: stat(122, 143),
            rss_mb: stat(388, 400),
          },
          notes: [],
          ui_update_latency: { median_ms: 9.2, p95_ms: 13.1, max_ms: 16, runs: 60, target_ms: 1000, method: "x" },
        },
      }
    : { available: false, note: "performance.json does not exist. Run scripts/run_performance.py.", data: {}, coverage: {} };

type Routes = Partial<{
  state: StateResponse;
  incidents: Incident[];
  alerts: Alert[];
  decisions: AuditDecision[];
  node: (id: string) => NodeDetail;
  neighbourhood: (id: string) => Neighbourhood;
}>;

/** URL-aware backend stub for tests of the live pages. */
export function routes(r: Routes = {}) {
  return (url: string) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    if (path.startsWith("/api/sources/status")) return sourcesOf();
    if (path.startsWith("/api/sources/health")) return sourceHealthOf();
    if (path.startsWith("/api/lab/status")) return labStatusOf();
    if (path.startsWith("/api/lab/real-vs-injected")) return { available: false, source: "simulation", source_label: "Simulation data" };
    if (path.startsWith("/api/faults/plan")) return faultPlanOf();
    if (path.startsWith("/api/monitoring")) return monitoringOf();
    if (path.startsWith("/api/benchmarks")) return benchmarksOf();
    if (path.startsWith("/api/ablations")) return ablationsOf();
    if (path.startsWith("/api/performance")) return performanceOf();
    if (path.startsWith("/api/metrics/availability")) return availabilityOf();
    if (path.startsWith("/api/observatory")) return observatoryOf();
    if (path.startsWith("/api/uploads")) return { uploads: [], max_bytes: 10485760, telemetry_columns: ["timestamp", "node_id"], topology_in_use: false };
    if (path.startsWith("/api/llm")) return llmOf();
    if (path.endsWith("/provenance")) return provenanceOf();
    if (path.startsWith("/api/state")) return r.state ?? stateOf([0, 1, 2]);
    const one = path.match(/^\/api\/incidents\/(INC-\d+)$/);
    if (one) {
      const found = (r.incidents ?? []).find((i) => i.id === one[1]) ?? sampleIncidents[one[1]];
      if (found) return found;
      return new Response(JSON.stringify({ detail: `No incident ${one[1]}.` }), { status: 404 });
    }
    if (path.startsWith("/api/incidents")) return { incidents: r.incidents ?? [] };
    if (path.startsWith("/api/audit/decisions")) return { decisions: r.decisions ?? [] };
    if (path.startsWith("/api/audit/events")) return { events: [] };
    if (path.startsWith("/api/alerts")) return { alerts: r.alerts ?? [] };
    if (path.startsWith("/api/topology/neighbourhood")) {
      const node = new URL(url).searchParams.get("node") ?? "upf_1";
      return (r.neighbourhood ?? neighbourhoodOf)(node);
    }
    if (path.startsWith("/api/topology"))
      return { version: 1, slices: ["eMBB", "URLLC", "mMTC"], nodes: [], edges: [] };
    const m = path.match(/^\/api\/nodes\/([a-z0-9_]+)/);
    if (m) return (r.node ?? ((id: string) => nodeDetailOf(id)))(m[1]);
    return r.state ?? stateOf([0, 1, 2]);
  };
}
