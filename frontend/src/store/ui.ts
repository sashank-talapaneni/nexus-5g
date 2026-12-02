import { create } from "zustand";

interface UiState {
  reduceMotion: boolean;
  setReduceMotion: (v: boolean) => void;
  /** Selected incident, mirrored in the ?incident= URL parameter (DECISIONS 1.1). */
  incidentId: string | null;
  setIncidentId: (id: string | null) => void;
  /** Selected node on the twin (syncs 3D, 2D and the detail panel). */
  selectedNode: string;
  /** True once the user (or a link) picked a node, so navigation can carry ?node= along. */
  nodeChosen: boolean;
  setSelectedNode: (id: string) => void;
  /** Incidents the user cleared from the bar, so auto-select does not bring them back. */
  dismissed: string[];
  dismiss: (id: string) => void;
}

const STORAGE_KEY = "nexus.reduceMotion";

function initialReduce(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

function apply(v: boolean) {
  if (typeof document !== "undefined") document.documentElement.dataset.reduceMotion = String(v);
}

export const useUi = create<UiState>((set) => {
  const reduce = initialReduce();
  apply(reduce);
  return {
    reduceMotion: reduce,
    setReduceMotion: (v) => {
      apply(v);
      try {
        localStorage.setItem(STORAGE_KEY, String(v));
      } catch {
        /* storage unavailable: keep in memory only */
      }
      set({ reduceMotion: v });
    },
    incidentId: null,
    setIncidentId: (id) => set({ incidentId: id }),
    selectedNode: "upf_1",
    nodeChosen: false,
    setSelectedNode: (id) => set({ selectedNode: id, nodeChosen: true }),
    dismissed: [],
    dismiss: (id) => set((s) => ({ dismissed: s.dismissed.includes(id) ? s.dismissed : [...s.dismissed, id] })),
  };
});
