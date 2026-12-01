import { vi } from "vitest";
import type { GroundTruth, StateResponse, TelemetryFrame } from "../api/types";
import { NODE_IDS } from "../live/derive";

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
