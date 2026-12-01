import { create } from "zustand";
import type { DataSource, GroundTruth, StateResponse, TelemetryFrame } from "../api/types";

export type LinkStatus = "connecting" | "live" | "disconnected";
export const MAX_TICKS = 120; // 10 minutes at 5 s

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
  setLink: (l: LinkStatus) => void;
  setError: (e: string | null) => void;
  applyState: (s: StateResponse) => void;
  mergeFrames: (frames: TelemetryFrame[]) => void;
  setFaults: (f: GroundTruth[]) => void;
  addFault: (f: GroundTruth) => void;
  reset: () => void;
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
    })),
  mergeFrames: (frames) => set((st) => ({ ticks: mergeTicks(st.ticks, frames) })),
  setFaults: (activeFaults) => set({ activeFaults }),
  addFault: (f) => set((st) => ({ activeFaults: [...st.activeFaults, f] })),
  reset: () => set({ ...initial }),
}));

export const latestTick = (ticks: Tick[]): Tick | undefined => ticks[ticks.length - 1];
