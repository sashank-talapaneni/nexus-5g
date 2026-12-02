import type { TwinNode } from "../../mocks/nodes";

/** Ground-plane position of a node in the 3D scene. Chains run along x, slices stack along z. */
export const SPACING = 3.2;

export function place(n: Pick<TwinNode, "col" | "slice">, minSlice = 1, maxSlice = 3): { x: number; z: number } {
  const mid = (minSlice + maxSlice) / 2;
  return { x: (n.col - 1.5) * SPACING, z: (n.slice - mid) * SPACING };
}

export interface Edge {
  source: string;
  target: string;
  kind: string;
}

/** Chain edges inside each slice, used when the topology has not loaded yet. */
export function chainEdges(nodes: TwinNode[]): Edge[] {
  const out: Edge[] = [];
  for (const n of nodes) {
    const next = nodes.find((k) => k.slice === n.slice && k.col === n.col + 1);
    if (next) out.push({ source: n.id, target: next.id, kind: "chain" });
  }
  return out;
}

export function sliceRange(nodes: TwinNode[]): [number, number] {
  if (nodes.length === 0) return [1, 1];
  return [Math.min(...nodes.map((n) => n.slice)), Math.max(...nodes.map((n) => n.slice))];
}
