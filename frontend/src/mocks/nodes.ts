import type { TelemetryMetrics } from "../api/types";
import { statusOf } from "../live/derive";

export type NodeStatus = "nom" | "warn" | "fault" | "none"; // "none": no score, never shown as nominal

export interface TwinNode {
  id: string;
  type: "gnb" | "router" | "upf" | "app";
  slice: number; // 1..3
  col: number; // 0..3 along the chain
  status: NodeStatus;
  risk: number;
}

const TYPES = ["gnb", "router", "upf", "app"] as const;
export const TYPE_LABEL: Record<string, string> = { gnb: "gNB", router: "Router", upf: "UPF", app: "Application service" };
export const SLICE_NAME = ["eMBB", "URLLC", "mMTC"];

/** 12-node blueprint (T25): three slices, each gNB -> router -> UPF -> app. */
export function buildNodes(incident: boolean): TwinNode[] {
  const out: TwinNode[] = [];
  for (let j = 0; j < 3; j++) {
    for (let i = 0; i < 4; i++) {
      let status: NodeStatus = "nom";
      let risk = 0.05 + ((i * 7 + j * 3) % 6) / 100;
      if (incident && j === 0 && i === 1) risk = 0.44;
      if (incident && j === 0 && i === 2) {
        status = "fault";
        risk = 0.91;
      }
      if (incident && j === 0 && i === 3) {
        status = "warn";
        risk = 0.55;
      }
      out.push({ id: `${TYPES[i]}_${j + 1}`, type: TYPES[i], slice: j + 1, col: i, status, risk });
    }
  }
  return out;
}

type M = TelemetryMetrics;
const m = (value: number | null, quality: M["cpu"]["quality"] = "measured") => ({ value, quality });

/** Metrics for the node-detail panel. PRB utilisation is null with quality "unavailable", never invented (T6). */
export function nodeMetrics(node: TwinNode): M {
  if (node.status === "fault") {
    return { cpu: m(0.82), memory: m(0.71), latency_ms: m(94), packet_loss: m(0.08), throughput_mbps: m(38), prb_utilization: m(null, "unavailable") };
  }
  if (node.status === "warn") {
    return { cpu: m(0.61), memory: m(0.55), latency_ms: m(61), packet_loss: m(0.04), throughput_mbps: m(52), prb_utilization: m(null, "unavailable") };
  }
  return { cpu: m(0.34 + node.col * 0.02), memory: m(0.42), latency_ms: m(8 + node.col * 3), packet_loss: m(0.005), throughput_mbps: m(80), prb_utilization: node.type === "gnb" ? m(0.37, "derived") : m(null, "unavailable") };
}

/** Twin nodes with status and risk taken from live predictions (Stage 2). */
export function liveNodes(predictions: Record<string, { score: number }>): TwinNode[] {
  return buildNodes(false).map((n) => {
    const p = predictions[n.id];
    const score = p?.score ?? null;
    return { ...n, status: score == null ? "none" : statusOf(score), risk: score ?? 0 };
  });
}
