import type { TelemetryFrame } from "../api/types";
import type { Tick } from "./store";

export type MetricName = keyof TelemetryFrame["metrics"];

export const METRIC_VIEW: Record<
  "latency_ms" | "packet_loss" | "throughput_mbps" | "cpu",
  { label: string; unit: string; scale: number; digits: number }
> = {
  latency_ms: { label: "Latency", unit: "ms", scale: 1, digits: 1 },
  packet_loss: { label: "Packet loss", unit: "%", scale: 100, digits: 2 },
  throughput_mbps: { label: "Throughput", unit: "Mbps", scale: 1, digits: 0 },
  cpu: { label: "CPU", unit: "%", scale: 100, digits: 0 },
};
export type ChartMetric = keyof typeof METRIC_VIEW;

export const SLICES = ["eMBB", "URLLC", "mMTC"] as const;
export const NODE_IDS = [
  "gnb_1", "router_1", "upf_1", "app_1",
  "gnb_2", "router_2", "upf_2", "app_2",
  "gnb_3", "router_3", "upf_3", "app_3",
];

/** Mean of the non-null values of a metric across frames, or null when none are available. */
export function mean(frames: TelemetryFrame[], metric: MetricName): number | null {
  const vals = frames
    .map((f) => f.metrics[metric].value)
    .filter((v): v is number => v !== null && v !== undefined);
  return vals.length ? vals.reduce((a, b) => a + b, 0) / vals.length : null;
}

/** Nodes that sent at least one real value in this tick. */
export function reporting(frames: TelemetryFrame[]): number {
  return frames.filter((f) => Object.values(f.metrics).some((m) => m.value !== null)).length;
}

export function fmt(v: number | null, metric: ChartMetric): string {
  if (v === null) return "n/a";
  const view = METRIC_VIEW[metric];
  return (v * view.scale).toFixed(view.digits);
}

export function sliceSeries(ticks: Tick[], slice: string, metric: MetricName): number[] {
  return ticks
    .map((t) =>
      mean(
        t.frames.filter((f) => f.slice_id === slice),
        metric,
      ),
    )
    .filter((v): v is number => v !== null);
}

/** Rescale to 0..1 for the sparkline polyline. A flat series sits mid-height. */
export function normalise(values: number[]): number[] {
  if (values.length < 2) return values.length ? [0.5, 0.5] : [];
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  return values.map((v) => (hi === lo ? 0.5 : 0.1 + 0.8 * ((v - lo) / (hi - lo))));
}

export interface ChartPoint {
  ts: string;
  value: number | null;
}

export function nodeSeries(ticks: Tick[], node: string, metric: ChartMetric): ChartPoint[] {
  const scale = METRIC_VIEW[metric].scale;
  return ticks.map((t) => {
    const f = t.frames.find((fr) => fr.node_id === node);
    const v = f?.metrics[metric].value;
    return { ts: t.ts, value: v === null || v === undefined ? null : v * scale };
  });
}

/** Timestamps are UTC (T30); the UI shows them in local time. */
export const hms = (iso: string) => {
  const d = new Date(iso);
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, "0")).join(":");
};

// ---- risk status (Stage 2) --------------------------------------------------------------
/** Mirrors alerts.warning_score and alerts.fault_score in config/scoring.yaml. */
export const WARNING_SCORE = 0.35;
export const FAULT_SCORE = 0.6;

export type NodeStatus = "nom" | "warn" | "fault";

export function statusOf(score: number | null | undefined): NodeStatus {
  if (score == null) return "nom";
  return score >= FAULT_SCORE ? "fault" : score >= WARNING_SCORE ? "warn" : "nom";
}

export const STATUS_LABEL: Record<NodeStatus, string> = { nom: "Healthy", warn: "Warning", fault: "Fault" };

/** Highest score among the given nodes' predictions, or null when none is scored. */
export function maxScore(
  predictions: Record<string, { score: number }>,
  nodeIds: string[],
): { node: string; score: number } | null {
  let best: { node: string; score: number } | null = null;
  for (const id of nodeIds) {
    const p = predictions[id];
    if (p && (best === null || p.score > best.score)) best = { node: id, score: p.score };
  }
  return best;
}

export const nodesOfSlice = (slice: string): string[] => {
  const n = ["eMBB", "URLLC", "mMTC"].indexOf(slice) + 1;
  return n ? ["gnb", "router", "upf", "app"].map((t) => `${t}_${n}`) : [];
};

/** Seconds between two ISO timestamps, formatted mm:ss. */
export function elapsedBetween(from: string, to: string): string {
  const s = Math.max(0, Math.round((Date.parse(to) - Date.parse(from)) / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/** The best-ranked source node of a localisation result, if any. */
export const topOf = (loc: { ranked?: { node_id: string }[] } | null | undefined): string | null =>
  loc?.ranked?.[0]?.node_id ?? null;
