import { create } from "zustand";
import type {
  Alert,
  DataSource,
  EngineInfo,
  GroundTruth,
  Incident,
  Prediction,
  StateResponse,
  TelemetryFrame,
} from "../api/types";

export type LinkStatus = "connecting" | "live" | "disconnected";
export const MAX_TICKS = 120; // 10 minutes at 5 s
export const MAX_ALERTS = 50;

export interface Tick {
  ts: string;
  frames: TelemetryFrame[];
}

interface LiveState {
  link: LinkStatus;
  loaded: boolean;
  error: string | null;
  source: DataSource;
  sourceLabel: string;
  fallbackActive: boolean;
  ticks: Tick[];
  activeFaults: GroundTruth[];
  seed: number | null;
  sim: StateResponse["sim"];
  predictions: Record<string, Prediction>;
  engine: EngineInfo | null;
  alerts: Alert[];
  incidents: Record<string, Incident>;
  setLink: (l: LinkStatus) => void;
  setError: (e: string | null) => void;
  applyState: (s: StateResponse) => void;
  mergeFrames: (frames: TelemetryFrame[]) => void;
  setFaults: (f: GroundTruth[]) => void;
  addFault: (f: GroundTruth) => void;
  setPredictions: (p: Prediction[], engine?: Partial<EngineInfo>) => void;
  setAlerts: (a: Alert[]) => void;
  upsertAlert: (a: Alert) => void;
  setIncidents: (i: Incident[]) => void;
  upsertIncident: (i: Incident) => void;
  reset: () => void;
}

/** Newest first, de-duplicated by id, capped. */
export function mergeAlerts(existing: Alert[], incoming: Alert[]): Alert[] {
  const byId = new Map(existing.map((a) => [a.id, a] as const));
  for (const a of incoming) byId.set(a.id, a);
  return [...byId.values()]
    .sort((a, b) => (a.timestamp < b.timestamp ? 1 : a.timestamp > b.timestamp ? -1 : a.id < b.id ? 1 : -1))
    .slice(0, MAX_ALERTS);
}

/** Group frames by timestamp and merge them into an ordered, capped, de-duplicated tick list. */
export function mergeTicks(existing: Tick[], frames: TelemetryFrame[]): Tick[] {
  const byTs = new Map(existing.map((t) => [t.ts, t.frames] as const));
  const incoming = new Map<string, TelemetryFrame[]>();
  for (const f of frames) {
    const list = incoming.get(f.timestamp) ?? [];
    list.push(f);
    incoming.set(f.timestamp, list);
  }
  for (const [ts, list] of incoming) byTs.set(ts, list);
  return [...byTs.entries()]
    .sort((a, b) => (a[0] < b[0] ? -1 : a[0] > b[0] ? 1 : 0))
    .slice(-MAX_TICKS)
    .map(([ts, fr]) => ({ ts, frames: fr }));
}

const initial = {
  link: "connecting" as LinkStatus,
  loaded: false,
  error: null as string | null,
  source: "simulation" as DataSource,
  sourceLabel: "Simulation data",
  fallbackActive: false,
  ticks: [] as Tick[],
  activeFaults: [] as GroundTruth[],
  seed: null as number | null,
  sim: null as StateResponse["sim"],
  predictions: {} as Record<string, Prediction>,
  engine: null as EngineInfo | null,
  alerts: [] as Alert[],
  incidents: {} as Record<string, Incident>,
};

export const useLive = create<LiveState>((set) => ({
  ...initial,
  setLink: (link) => set({ link }),
  setError: (error) => set({ error }),
  applyState: (s) =>
    set((st) => ({
      loaded: true,
      error: null,
      source: s.source,
      sourceLabel: s.source_label,
      fallbackActive: s.fallback_active ?? false,
      ticks: mergeTicks(st.ticks, s.frames),
      activeFaults: s.active_faults ?? [],
      sim: s.sim ?? null,
      seed: s.sim?.seed ?? null,
      predictions: Object.fromEntries((s.predictions ?? []).map((p) => [p.node_id, p])),
      engine: s.engine ?? st.engine,
    })),
  mergeFrames: (frames) => set((st) => ({ ticks: mergeTicks(st.ticks, frames) })),
  setFaults: (activeFaults) => set({ activeFaults }),
  addFault: (f) => set((st) => ({ activeFaults: [...st.activeFaults, f] })),
  setPredictions: (preds, engine) =>
    set((st) => ({
      predictions: Object.fromEntries(preds.map((p) => [p.node_id, p])),
      engine: st.engine
        ? { ...st.engine, ...engine, warming_up: preds.length === 0 }
        : engine
          ? ({ mechanism: "heuristic_fallback", warming_up: preds.length === 0, ...engine } as EngineInfo)
          : null,
    })),
  setAlerts: (alerts) => set((st) => ({ alerts: mergeAlerts(st.alerts, alerts) })),
  upsertAlert: (a) => set((st) => ({ alerts: mergeAlerts(st.alerts, [a]) })),
  setIncidents: (list) =>
    set((st) => ({ incidents: { ...st.incidents, ...Object.fromEntries(list.map((i) => [i.id, i])) } })),
  upsertIncident: (i) => set((st) => ({ incidents: { ...st.incidents, [i.id]: i } })),
  reset: () => set({ ...initial }),
}));

export const latestTick = (ticks: Tick[]): Tick | undefined => ticks[ticks.length - 1];

/** Highest-id (newest) incident that is still live, or undefined. */
export function newestLiveIncident(incidents: Record<string, Incident>): Incident | undefined {
  return Object.values(incidents)
    .filter((i) => i.status !== "resolved" && i.status !== "closed")
    .sort((a, b) => (a.id < b.id ? 1 : -1))[0];
}
