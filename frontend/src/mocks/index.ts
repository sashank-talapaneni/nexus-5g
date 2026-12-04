import type { Alert, Forecast, Incident, SourceStatus } from "../api/types";

/**
 * Typed mock fixtures (Stage 0B). Every shape that exists in the backend OpenAPI schema is typed with
 * the generated types, so contract drift fails the TypeScript build (T3). Sample values only.
 */

/** Fixed "now" so the elapsed timer in the incident bar is deterministic in mocks and tests. */
export const MOCK_NOW = "2026-12-02T14:00:54Z";

const t = (hms: string) => `2026-12-02T${hms}Z`;

const alerts001: Alert[] = [
  { id: "ALR-004", timestamp: t("14:00:12"), node_id: "upf_1", slice_id: "slice_1", severity: "fault", score: 0.91, mechanism: "temporal_gru", source: "simulation", message: "Fault risk above threshold", incident_id: "INC-001", active: true, cleared_at: null, peak_score: null },
  { id: "ALR-003", timestamp: t("14:00:07"), node_id: "upf_1", slice_id: "slice_1", severity: "warning", score: 0.62, mechanism: "temporal_gru", source: "simulation", message: "Latency rising", incident_id: "INC-001", active: true, cleared_at: null, peak_score: null },
  { id: "ALR-002", timestamp: t("14:00:07"), node_id: "app_1", slice_id: "slice_1", severity: "warning", score: 0.55, mechanism: "temporal_gru", source: "simulation", message: "Throughput below SLA", incident_id: "INC-001", active: true, cleared_at: null, peak_score: null },
  { id: "ALR-001", timestamp: t("13:41:50"), node_id: "router_2", slice_id: "slice_2", severity: "warning", score: 0.12, mechanism: "heuristic_fallback", source: "simulation", message: "Cleared after 40 s", incident_id: null, active: true, cleared_at: null, peak_score: null },
];

export const incident001: Incident = {
  id: "INC-001",
  status: "diagnosed",
  title: "UPF congestion on upf_1",
  opened_at: t("14:00:12"),
  closed_at: null,
  node_id: "upf_1",
  slice_id: "slice_1",
  fault_type: "congestion",
  risk: "low",
  localisation: null,
  peak_score: null,
  provisional_decision_id: null,
  source: "simulation",
  alerts: alerts001,
  prediction: {
    node_id: "upf_1",
    slice_id: "slice_1",
    timestamp: t("14:00:12"),
    score: 0.91,
    mechanism: "temporal_gru",
    model_id: "temporal_gru v1",
    calibration_status: "calibrated",
    interval: { lower: 0.84, upper: 0.96, target_coverage: 0.9 },
    features: [
      { metric: "latency_ms", contribution: 0.42, direction: "up" },
      { metric: "packet_loss", contribution: 0.31, direction: "up" },
      { metric: "cpu", contribution: 0.18, direction: "up" },
    ],
    window: { length: 12, start: t("13:59:12"), end: t("14:00:12"), sample_interval_s: 5 },
  },
  graph_context: {
    node_id: "upf_1",
    affected_slices: ["slice_1"],
    neighbours: [
      { node_id: "router_1", node_type: "router", relationship: "Upstream, carries traffic into upf_1", hops: 1, risk: 0.44 },
      { node_id: "app_1", node_type: "app", relationship: "Downstream, depends on upf_1", hops: 1, risk: 0.55 },
      { node_id: "upf_2", node_type: "upf", relationship: "Peer in slice_2, shares router fabric", hops: 2, risk: 0.07 },
    ],
    metric_relationships: [
      { cause_metric: "cpu", effect_metric: "latency_ms", strength: 0.71, note: "plausible relationship", slice_votes: 3, slices_total: 3, weight: 0.5, stability: 0.9 },
      { cause_metric: "latency_ms", effect_metric: "packet_loss", strength: 0.64, note: "plausible relationship", slice_votes: 3, slices_total: 3, weight: 0.5, stability: 0.9 },
      { cause_metric: "packet_loss", effect_metric: "throughput_mbps", strength: 0.58, note: "plausible relationship", slice_votes: 3, slices_total: 3, weight: 0.5, stability: 0.9 },
    ],
  },
  diagnosis: {
    incident_id: "INC-001",
    affected_node: "upf_1",
    root_cause: "Suspected UPF congestion on upf_1",
    supporting_evidence: [
      "Latency up 3.1x versus baseline|Telemetry",
      "Packet loss rose from 0.5% to 8%|Telemetry",
      "CPU to latency relationship found in 3 slices|Metric graph",
      "router_1 and app_1 degraded after upf_1|Topology",
    ],
    recommended_action: "reroute_slice",
    risk_classification: "low",
    requires_human_review: false,
    provider: "offline",
    confidence: 0.82,
    confidence_label: "confidence, not calibrated",
    similar_incidents: [
      { kb_id: "KB-014", title: "UPF congestion after traffic surge. Fix: reroute slice.", match: 0.91 },
      { kb_id: "KB-009", title: "UPF queue saturation. Fix: scale capacity.", match: 0.84 },
      { kb_id: "KB-021", title: "Router congestion upstream of UPF. Fix: alternate path.", match: 0.71 },
    ],
    validation_passed: true,
    validation_notes: [],
    provider_label: "Offline rules",
    fault_type: "congestion",
    action_rationale: "",
    abnormal_metrics: [],
    evidence_items: [],
    retrieved_context: null,
    reasoner_model: null,
    reasoning: "",
    schema_valid: null,
    fallback_reason: null,
    latency_s: null,
    cached: false,
  },
  safety_result: {
    incident_id: "INC-001",
    action: "reroute_slice",
    decision: "permitted",
    failed_checks: [],
    summary: "All 6 checks passed",
    checks: [
      { name: "Confidence", value: 0.82, limit: "≥ 0.70", passed: true, reason: "Confidence is at or above the limit" },
      { name: "Risk class", value: "low", limit: "low", passed: true, reason: "Action risk is low" },
      { name: "Blast radius", value: 2, limit: "≤ 4", passed: true, reason: "Affects 2 components" },
      { name: "Downtime", value: "3 s", limit: "≤ 10 s", passed: true, reason: "Estimated downtime within limit" },
      { name: "Uncertainty", value: 0.12, limit: "≤ 0.30", passed: true, reason: "Interval width within limit" },
      { name: "Action valid", value: "yes", limit: "yes", passed: true, reason: "Action is valid for this fault" },
    ],
  },
  simulation: {
    incident_id: "INC-001",
    action: "reroute_slice",
    before: { latency_ms: 94, packet_loss: 0.08, throughput_mbps: 38 },
    after: { latency_ms: 41, packet_loss: 0.015, throughput_mbps: 71 },
    assumptions: ["Based on explicit effect assumptions for rerouting."],
    risk: "low",
    simulated: true,
  },
  audit: [],
};

/** Escalated example: blast radius 6 exceeds 4. Used by ?incident=INC-000 to show the failed gate state. */
export const incident000: Incident = {
  ...incident001,
  id: "INC-000",
  status: "escalated",
  title: "CPU overload on upf_2",
  opened_at: t("13:12:03"),
  node_id: "upf_2",
  slice_id: "slice_2",
  alerts: [],
  prediction: { ...incident001.prediction!, node_id: "upf_2", slice_id: "slice_2", score: 0.88, interval: { lower: 0.8, upper: 0.94, target_coverage: 0.9 } },
  diagnosis: {
    ...incident001.diagnosis!,
    incident_id: "INC-000",
    affected_node: "upf_2",
    root_cause: "Suspected CPU overload on upf_2",
    recommended_action: "migrate_workload",
    requires_human_review: true,
    confidence: 0.78,
  },
  safety_result: {
    incident_id: "INC-000",
    action: "migrate_workload",
    decision: "escalated",
    failed_checks: ["Blast radius"],
    summary: "Blast radius 6 exceeds 4. Escalated to human review.",
    checks: [
      { name: "Confidence", value: 0.78, limit: "≥ 0.70", passed: true, reason: "Confidence is at or above the limit" },
      { name: "Risk class", value: "low", limit: "low", passed: true, reason: "Action risk is low" },
      { name: "Blast radius", value: 6, limit: "≤ 4", passed: false, reason: "Blast radius 6 exceeds 4" },
      { name: "Downtime", value: "8 s", limit: "≤ 10 s", passed: true, reason: "Estimated downtime within limit" },
      { name: "Uncertainty", value: 0.14, limit: "≤ 0.30", passed: true, reason: "Interval width within limit" },
      { name: "Action valid", value: "yes", limit: "yes", passed: true, reason: "Action is valid for this fault" },
    ],
  },
  simulation: null,
};

export const incidents: Record<string, Incident> = {
  "INC-001": incident001,
  "INC-000": incident000,
};

export function getIncident(id: string | null): Incident | undefined {
  return id ? incidents[id] : undefined;
}

export function elapsed(openedAt: string, now: string = MOCK_NOW): string {
  const s = Math.max(0, Math.round((Date.parse(now) - Date.parse(openedAt)) / 1000));
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `${mm}:${ss}`;
}

export const sources: SourceStatus[] = [
  { source: "simulation", label: "Simulation data", health: "ok", active: true, last_frame_at: t("14:00:12"), detail: "Deterministic, seed 42. Default for development, tests and demos.", fallback_active: false, offer_fallback: false, placeholder: false, selectable: false },
  { source: "open5gs_live", label: "Open5GS live", health: "not_configured", active: false, last_frame_at: null, detail: "Prometheus at localhost:9090. Falls back to simulation with a visible label.", fallback_active: false, offer_fallback: false, placeholder: false, selectable: false },
  { source: "open5gs_recorded", label: "Open5GS recorded session", health: "ok", active: false, last_frame_at: null, detail: "Replays one captured lab session. Always labelled as recorded, never live.", fallback_active: false, offer_fallback: false, placeholder: false, selectable: false },
  { source: "upload", label: "Uploaded data", health: "not_configured", active: false, last_frame_at: null, detail: "CSV or JSON telemetry, with optional topology file.", fallback_active: false, offer_fallback: false, placeholder: false, selectable: false },
];

export const forecast001: Forecast = {
  node_id: "upf_1",
  generated_at: t("14:00:12"),
  available: true,
  unavailable_reason: null,
  method: "Trend extrapolation",
  label: "Estimate",
  points: [
    { horizon_s: 60, metric: "latency_ms", projected_value: 66, projected_risk: 0.7 },
    { horizon_s: 180, metric: "latency_ms", projected_value: 74, projected_risk: 0.8 },
    { horizon_s: 300, metric: "latency_ms", projected_value: 88, projected_risk: 0.9 },
  ],
  history_points: 24,
  history_span_s: 115,
  sample_interval_s: 5,
  sla_slice: "eMBB",
  preventive_action: null,
  preventive_note: null,
  breaches: [{ metric: "latency_ms", limit: 80, time_to_breach_s: 240, current_value: 60, breached_now: false, slope_per_min: 4 }],
};

export const SLICES = [
  { id: "slice_1", name: "Slice 1 · eMBB", risk: 0.91, latency: 94, tone: "rose" as const, label: "Fault", spark: [0.1, 0.1, 0.12, 0.2, 0.4, 0.7, 0.9, 0.95], color: "#fb7185" },
  { id: "slice_2", name: "Slice 2 · URLLC", risk: 0.07, latency: 8, tone: "teal" as const, label: "Healthy", spark: [0.1, 0.12, 0.1, 0.11, 0.1, 0.12, 0.1, 0.11], color: "#5eead4" },
  { id: "slice_3", name: "Slice 3 · mMTC", risk: 0.11, latency: 22, tone: "teal" as const, label: "Healthy", spark: [0.2, 0.18, 0.22, 0.2, 0.25, 0.2, 0.19, 0.22], color: "#5eead4" },
];

/** Healthy-state slice cards (no incident). */
export const SLICES_HEALTHY = SLICES.map((s, i) => ({
  ...s,
  risk: [0.08, 0.07, 0.11][i],
  latency: [18, 8, 22][i],
  tone: "teal" as const,
  label: "Healthy",
  spark: [0.1, 0.12, 0.1, 0.11, 0.1, 0.12, 0.1, 0.11],
  color: "#5eead4",
}));

export const ALERTS_HEALTHY: Alert[] = [alerts001[3]];
