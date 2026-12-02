import type {
  Alert,
  Explanation,
  Forecast,
  MetricGraphResponse,
  ModelInfo,
  AuditDecision,
  AuditEvent,
  AuditExport,
  GroundTruth,
  Incident,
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
  inject: (body: Omit<InjectRequest, "downstream_gain"> & { downstream_gain?: number }) =>
    request<{ ground_truth: GroundTruth }>("/api/sim/inject", { method: "POST", body: JSON.stringify(body) }),
  model: () => request<ModelInfo>("/api/model"),
  metricGraph: () => request<MetricGraphResponse>("/api/metric-graph"),
  explanation: (id: string) => request<Explanation>(`/api/incidents/${encodeURIComponent(id)}/explanation`),
  forecast: (node: string) => request<Forecast>(`/api/forecast/${encodeURIComponent(node)}`),
  clear: () => request<{ cleared: number }>("/api/sim/clear", { method: "POST" }),
};
