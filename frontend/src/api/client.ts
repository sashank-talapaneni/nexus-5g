import type {
  Alert,
  Explanation,
  Forecast,
  MetricGraphResponse,
  CausalGraphResponse,
  ModelInfo,
  AuditDecision,
  AuditEvent,
  AuditExport,
  FaultPlan,
  GroundTruth,
  LabAction,
  LabJob,
  LabStatus,
  RealVsInjected,
  RephraseRequest,
  RephraseResult,
  SourceHealthRow,
  Incident,
  BenchmarkReport,
  ResultFile,
  LiveMonitoring,
  LlmSetting,
  MetricAvailability,
  Observatory,
  Provenance,
  UploadResult,
  UploadsResponse,
  InjectRequest,
  Neighbourhood,
  NodeDetail,
  SourceStatus,
  StateResponse,
  TelemetryFrame,
  Topology,
} from "./types";

/** Typed API client. Shapes come from the generated OpenAPI types (T3). */
export const API_URL: string = import.meta.env?.VITE_API_URL ?? "http://127.0.0.1:8000";
export const WS_URL = API_URL.replace(/^http/, "ws") + "/ws";

/** Required by the backend on every request that acts on the real lab (blocks cross-site forms). */
const LAB_HEADER = { "X-Nexus-Lab": "1" };

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(API_URL + path, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError("Cannot reach the backend. Check that it is running, then retry.", 0);
  }
  if (!res.ok) {
    let detail = `Request failed (${res.status}).`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail)) detail = body.detail.map((d: { msg: string }) => d.msg).join("; ");
    } catch {
      /* keep the generic message */
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

/** Upload a file as the raw request body (no multipart). A 422 carries a structured UploadResult. */
export async function uploadFile(kind: "telemetry" | "topology", file: File): Promise<UploadResult> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}/api/upload/${kind}?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      headers: { "Content-Type": "application/octet-stream" },
      body: file,
    });
  } catch {
    throw new ApiError("Cannot reach the backend. Check that it is running, then retry.", 0);
  }
  if (res.status === 413) {
    return { accepted: false, errors: [{ where: "file", message: "The file is larger than 10 MB." }], error_count: 1, stored_nothing: true, message: "The file was rejected and nothing was stored." };
  }
  if (res.ok || res.status === 422) return (await res.json()) as UploadResult;
  throw new ApiError(`Upload failed (${res.status}).`, res.status);
}

export const api = {
  state: (since?: string) =>
    request<StateResponse>(`/api/state${since ? `?since=${encodeURIComponent(since)}` : ""}`),
  telemetry: (params: { node?: string; slice?: string; limit?: number } = {}) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v));
    return request<{ frames: TelemetryFrame[]; limit: number; truncated: boolean }>(`/api/telemetry?${q}`);
  },
  topology: () => request<Topology>("/api/topology"),
  incidents: () => request<{ incidents: Incident[] }>("/api/incidents?limit=50"),
  incident: (id: string) => request<Incident>(`/api/incidents/${encodeURIComponent(id)}`),
  diagnose: (id: string) =>
    request<Incident>(`/api/incidents/${encodeURIComponent(id)}/diagnose`, { method: "POST" }),
  decisions: (params: { incident?: string; decision?: string } = {}) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(params)) if (v) q.set(k, v);
    return request<{ decisions: AuditDecision[] }>(`/api/audit/decisions?${q}`);
  },
  auditEvents: (incident: string) =>
    request<{ events: AuditEvent[] }>(`/api/audit/events?incident=${encodeURIComponent(incident)}`),
  auditExport: (incident?: string) =>
    request<AuditExport>(`/api/audit/export${incident ? `?incident=${encodeURIComponent(incident)}` : ""}`),
  alerts: () => request<{ alerts: Alert[] }>("/api/alerts?limit=50"),
  node: (id: string) => request<NodeDetail>(`/api/nodes/${encodeURIComponent(id)}`),
  neighbourhood: (id: string, hops = 2) =>
    request<Neighbourhood>(`/api/topology/neighbourhood?node=${encodeURIComponent(id)}&hops=${hops}`),
  sources: () => request<SourceStatus[]>("/api/sources/status"),
  switchSource: (source: SourceStatus["source"], fallback = false) =>
    request<SourceStatus[]>("/api/sources/switch", { method: "POST", body: JSON.stringify({ source, fallback }) }),
  inject: (body: Omit<InjectRequest, "downstream_gain"> & { downstream_gain?: number }) =>
    request<{ ground_truth: GroundTruth }>("/api/sim/inject", { method: "POST", headers: LAB_HEADER, body: JSON.stringify(body) }),
  model: () => request<ModelInfo>("/api/model"),
  metricGraph: () => request<MetricGraphResponse>("/api/metric-graph"),
  causalGraph: () => request<CausalGraphResponse>("/api/causal-graph"),
  explanation: (id: string) => request<Explanation>(`/api/incidents/${encodeURIComponent(id)}/explanation`),
  forecast: (node: string) => request<Forecast>(`/api/forecast/${encodeURIComponent(node)}`),
  provenance: (id: string) => request<Provenance>(`/api/incidents/${encodeURIComponent(id)}/provenance`),
  observatory: () => request<Observatory>("/api/observatory"),
  monitoring: () => request<LiveMonitoring>("/api/monitoring"),
  benchmarks: () => request<BenchmarkReport>("/api/benchmarks"),
  ablations: () => request<ResultFile>("/api/ablations"),
  performance: () => request<ResultFile>("/api/performance"),
  availability: () => request<MetricAvailability>("/api/metrics/availability"),
  uploads: () => request<UploadsResponse>("/api/uploads"),
  llm: () => request<LlmSetting>("/api/llm"),
  selectLlm: (provider: LlmSetting["selected"]) =>
    request<LlmSetting>("/api/llm/select", { method: "POST", body: JSON.stringify({ provider }) }),
  clear: () => request<{ cleared: number }>("/api/sim/clear", { method: "POST", headers: LAB_HEADER }),
  faultPlan: (body: Omit<InjectRequest, "downstream_gain">) =>
    request<FaultPlan>("/api/faults/plan", { method: "POST", body: JSON.stringify(body) }),
  labStatus: () => request<LabStatus>("/api/lab/status"),
  labAction: (action: LabAction) => request<LabJob>(`/api/lab/${action}`, { method: "POST", headers: LAB_HEADER }),
  realVsInjected: () => request<RealVsInjected>("/api/lab/real-vs-injected"),
  sourceHealth: () => request<SourceHealthRow[]>("/api/sources/health"),
  /** Stage 11 (T101): on request only; the backend keeps the template text on any failure. */
  rephrase: (body: RephraseRequest) =>
    request<RephraseResult>("/api/explain/rephrase", { method: "POST", body: JSON.stringify(body) }),
};
