import type { NodeStatus, TwinNode } from "../mocks/nodes";

const STATUS_WORD: Record<NodeStatus, string> = { nom: "nominal", warn: "warning", fault: "fault", none: "not scored" };

export interface Overlay {
  source?: string | null; // ranked source of the selected incident
  neighbours?: Record<string, string>; // dependency neighbours of the selected node -> relationship
}

const ringOf = (id: string, o?: Overlay): "source" | "neighbour" | undefined =>
  o?.source === id ? "source" : o?.neighbours && id in o.neighbours ? "neighbour" : undefined;

/** 2D graph view: the first-class fallback for the 3D scene (DECISIONS 1.4). */
export function Graph2D({
  nodes,
  selected,
  onSelect,
  overlay,
  edges,
  compact,
}: {
  nodes: TwinNode[];
  selected: string;
  onSelect: (id: string) => void;
  overlay?: Overlay;
  edges?: { source: string; target: string; kind: string }[];
  /** One slice in a hero card: tighter spacing and a shorter canvas. */
  compact?: boolean;
}) {
  const fill: Record<NodeStatus, [string, string]> = {
    nom: ["#2a2260", "#c4b5fd"],
    warn: ["#3a2a10", "#fcd34d"],
    fault: ["#4a1226", "#fb7185"],
    none: ["#26233a", "#8a85ad"],
  };
  const slices = nodes.map((n) => n.slice);
  const minSlice = nodes.length ? Math.min(...slices) : 1;
  const maxSlice = nodes.length ? Math.max(...slices) : 1;
  const W = compact ? 560 : 860;
  const H = Math.max(compact ? 250 : 140, 140 + (maxSlice - minSlice) * 130);
  const padY = (H - (maxSlice - minSlice) * 130) / 2;
  const X = (n: TwinNode) => (compact ? 80 + n.col * 133 : 120 + n.col * 200);
  const Y = (n: TwinNode) => padY + (n.slice - minSlice) * 130;
  const byId = new Map(nodes.map((n) => [n.id, n] as const));
  const list =
    edges ??
    nodes
      .filter((n) => n.col < 3)
      .map((n) => ({
        source: n.id,
        target: nodes.find((k) => k.slice === n.slice && k.col === n.col + 1)!.id,
        kind: "chain",
      }));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="group" aria-label="2D network graph, 12 nodes" data-testid="graph2d">
      {list.map((e) => {
        const a = byId.get(e.source);
        const b = byId.get(e.target);
        if (!a || !b) return null;
        const incident = e.source === selected || e.target === selected;
        const onFault = a.status === "fault" || b.status === "fault";
        const stroke = onFault ? "#fb7185" : incident ? "#c4b5fd" : "#8b7fd6";
        const common = {
          stroke,
          strokeWidth: incident ? 3 : 2,
          opacity: e.kind === "router_fabric" && !incident ? 0.55 : 1,
        };
        const key = `${e.source}-${e.target}`;
        if (e.kind === "router_fabric" && Math.abs(a.slice - b.slice) === 2) {
          const x = X(a);
          return (
            <path
              key={key}
              d={`M${x},${Y(a)} C${x + 120},${Y(a)} ${x + 120},${Y(b)} ${x},${Y(b)}`}
              fill="none"
              strokeDasharray="6 5"
              {...common}
            />
          );
        }
        return (
          <line
            key={key}
            x1={X(a)}
            y1={Y(a)}
            x2={X(b)}
            y2={Y(b)}
            strokeDasharray={e.kind === "router_fabric" ? "6 5" : undefined}
            {...common}
          />
        );
      })}
      {nodes.map((n) => {
        const ring = ringOf(n.id, overlay);
        const relation = overlay?.neighbours?.[n.id];
        return (
          <g
            key={n.id}
            data-node={n.id}
            data-status={n.status}
            data-ring={ring}
            role="button"
            tabIndex={0}
            aria-label={`${n.id}, ${STATUS_WORD[n.status]}${n.id === selected ? ", selected" : ""}${ring === "source" ? ", ranked source" : ""}${ring === "neighbour" ? ", dependency neighbour" : ""}`}
            onClick={() => onSelect(n.id)}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect(n.id)}
            style={{ cursor: "pointer" }}
          >
            {ring && (
              <circle
                cx={X(n)}
                cy={Y(n)}
                r={40}
                fill="none"
                stroke={ring === "source" ? "#fb7185" : "#c4b5fd"}
                strokeWidth={2.5}
                strokeDasharray={ring === "source" ? undefined : "5 4"}
              />
            )}
            <circle
              cx={X(n)}
              cy={Y(n)}
              r={n.id === selected ? 34 : 30}
              fill={fill[n.status][0]}
              stroke={fill[n.status][1]}
              strokeWidth={n.id === selected ? 3.5 : 1.5}
            />
            <text x={X(n)} y={Y(n) + 4} textAnchor="middle" fontSize={12} fontFamily="JetBrains Mono, monospace" fill="#f1efff">
              {n.id}
            </text>
            {(ring === "source" || relation) && (
              <text x={X(n)} y={Y(n) + 56} textAnchor="middle" fontSize={11} fill={ring === "source" ? "#fda4af" : "#c4b5fd"}>
                {ring === "source" ? "ranked source" : relation}
              </text>
            )}
          </g>
        );
      })}
    </svg>
  );
}
