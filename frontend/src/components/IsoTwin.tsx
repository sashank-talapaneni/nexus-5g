import type { NodeStatus, TwinNode } from "../mocks/nodes";
import { SLICE_NAME } from "../mocks/nodes";

/** Static isometric twin drawn as SVG (cubes as in the design PDF). Stage 5 replaces this with the real 3D scene. */
const TONE: Record<NodeStatus | "dim", [string, string, string]> = {
  nom: ["#c4b5fd", "#7c3aed", "#5b21b6"],
  warn: ["#fde68a", "#d97706", "#92400e"],
  fault: ["#fda4af", "#e11d48", "#9f1239"],
  dim: ["#a5a1c9", "#5b5788", "#403c66"],
};
const STATUS_WORD: Record<NodeStatus, string> = { nom: "nominal", warn: "warning", fault: "fault" };

function Cube({
  x,
  y,
  s,
  status,
  label,
  bold,
  ring,
  relation,
  onSelect,
}: {
  x: number;
  y: number;
  s: number;
  status: NodeStatus;
  label: string;
  bold?: boolean;
  ring?: "source" | "neighbour";
  relation?: string;
  onSelect?: () => void;
}) {
  const c = TONE[status];
  const w = 44 * s;
  const h = 22 * s;
  const H = 44 * s;
  return (
    <g
      className={status === "fault" ? "float" : undefined}
      data-node={label}
      data-status={status}
      data-ring={ring}
      role={onSelect ? "button" : undefined}
      aria-label={`${label}, ${STATUS_WORD[status]}${bold ? ", selected" : ""}${ring === "source" ? ", ranked source" : ""}${ring === "neighbour" ? ", dependency neighbour" : ""}`}
      tabIndex={onSelect ? 0 : undefined}
      onClick={onSelect}
      onKeyDown={(e) => {
        if (onSelect && (e.key === "Enter" || e.key === " ")) onSelect();
      }}
      style={{ cursor: onSelect ? "pointer" : undefined }}
    >
      <title>{`${label} (${STATUS_WORD[status]})`}</title>
      {ring && (
        <ellipse
          cx={x}
          cy={y + h + H}
          rx={w * 1.25}
          ry={h * 1.25}
          fill="none"
          stroke={ring === "source" ? "#fb7185" : "#c4b5fd"}
          strokeWidth={2.5}
          strokeDasharray={ring === "source" ? undefined : "5 4"}
        />
      )}
      <polygon points={`${x},${y - h} ${x + w},${y} ${x},${y + h} ${x - w},${y}`} fill={c[0]} />
      <polygon points={`${x - w},${y} ${x},${y + h} ${x},${y + h + H} ${x - w},${y + H}`} fill={c[1]} />
      <polygon points={`${x},${y + h} ${x + w},${y} ${x + w},${y + H} ${x},${y + h + H}`} fill={c[2]} />
      {bold && (
        <polygon
          points={`${x},${y - h} ${x + w},${y} ${x},${y + h} ${x - w},${y}`}
          fill="none"
          stroke="#fff"
          strokeWidth={2}
        />
      )}
      <text
        x={x}
        y={y + h + H + 18}
        textAnchor="middle"
        fontSize={12}
        fontWeight={bold ? 700 : 400}
        fill={status === "fault" ? "#ffe4e6" : "#e9e5ff"}
        fontFamily="JetBrains Mono, monospace"
      >
        {label}
      </text>
      {(ring === "source" || relation) && (
        <text x={x} y={y + h + H + 32} textAnchor="middle" fontSize={11} fill={ring === "source" ? "#fda4af" : "#c4b5fd"}>
          {ring === "source" ? "ranked source" : relation}
        </text>
      )}
    </g>
  );
}

/** Four-node slice view for the Dashboard hero (gnb -> router -> upf -> app). */
export function IsoSlice({ nodes, slice = "eMBB" }: { nodes: { id: string; status: NodeStatus }[]; slice?: string }) {
  const pos = [
    [110, 86],
    [250, 156],
    [390, 226],
    [530, 296],
  ];
  const faultIdx = nodes.findIndex((n) => n.status === "fault");
  return (
    <svg viewBox="40 40 560 360" style={{ width: "100%", height: 322 }} role="img" aria-label={`Isometric view of the ${slice} slice`}>
      {faultIdx >= 0 && (
        <ellipse className="glow" cx={pos[faultIdx][0]} cy={pos[faultIdx][1] + 46} rx={90} ry={30} fill="#fb7185" opacity={0.35} />
      )}
      {[0, 1, 2].map((i) => (
        <line
          key={i}
          className="flow"
          x1={pos[i][0]}
          y1={pos[i][1]}
          x2={pos[i + 1][0]}
          y2={pos[i + 1][1]}
          stroke={faultIdx >= 0 && i >= faultIdx - 1 && i > 0 ? "#fb7185" : "#c4b5fd"}
          strokeWidth={2.5}
          strokeDasharray="5 8"
        />
      ))}
      {nodes.map((n, i) => (
        <Cube key={n.id} x={pos[i][0]} y={pos[i][1]} s={1} status={n.status} label={n.id} bold={n.status === "fault"} />
      ))}
    </svg>
  );
}

/** Full 12-node isometric grid for the Topology page. Click selects a node. */
export interface Overlay {
  source?: string | null; // ranked source of the selected incident
  neighbours?: Record<string, string>; // dependency neighbours of the selected node -> relationship
}

const ringOf = (id: string, o?: Overlay): "source" | "neighbour" | undefined =>
  o?.source === id ? "source" : o?.neighbours && id in o.neighbours ? "neighbour" : undefined;

export function IsoGrid({
  nodes,
  selected,
  onSelect,
  overlay,
}: {
  nodes: TwinNode[];
  selected: string;
  onSelect: (id: string) => void;
  overlay?: Overlay;
}) {
  const placed = nodes.map((n) => ({ ...n, x: 430 + 100 * n.col - 100 * (n.slice - 1), y: 60 + 50 * n.col + 50 * (n.slice - 1) }));
  const byPos = (slice: number, col: number) => placed.find((k) => k.slice === slice && k.col === col)!;
  const lines = placed
    .filter((n) => n.col < 3)
    .map((n) => {
      const m = byPos(n.slice, n.col + 1);
      const onFault = n.status === "fault" || m.status === "fault";
      return { n, m, onFault };
    });
  const fault = placed.find((n) => n.status === "fault");
  const sorted = [...placed].sort((a, b) => a.y - b.y || a.x - b.x);
  return (
    <svg viewBox="0 0 860 440" width="100%" role="group" aria-label="Network twin, 12 nodes">
      {fault && <ellipse className="glow" cx={fault.x} cy={fault.y + 45} rx={84} ry={28} fill="#fb7185" opacity={0.35} />}
      {lines.map(({ n, m, onFault }) => (
        <line
          key={`${n.id}-${m.id}`}
          className="flow"
          x1={n.x}
          y1={n.y}
          x2={m.x}
          y2={m.y}
          stroke={onFault ? "#fb7185" : "#8b7fd6"}
          strokeWidth={2}
          strokeDasharray="5 8"
        />
      ))}
      {SLICE_NAME.map((s, j) => (
        <text key={s} x={430 - 100 * j - 56} y={60 + 50 * j + 8} textAnchor="end" fontSize={12} fill="#b6b1d9">
          {`Slice ${j + 1} · ${s}`}
        </text>
      ))}
      {sorted.map((n) => (
        <Cube key={n.id} x={n.x} y={n.y} s={0.8} status={n.status} label={n.id} bold={n.id === selected} ring={ringOf(n.id, overlay)} relation={overlay?.neighbours?.[n.id]} onSelect={() => onSelect(n.id)} />
      ))}
    </svg>
  );
}

/** 2D graph view: the first-class fallback for the 3D scene (DECISIONS 1.4). */
export function Graph2D({
  nodes,
  selected,
  onSelect,
  overlay,
  edges,
}: {
  nodes: TwinNode[];
  selected: string;
  onSelect: (id: string) => void;
  overlay?: Overlay;
  edges?: { source: string; target: string; kind: string }[];
}) {
  const fill: Record<NodeStatus, [string, string]> = {
    nom: ["#2a2260", "#c4b5fd"],
    warn: ["#3a2a10", "#fcd34d"],
    fault: ["#4a1226", "#fb7185"],
  };
  const X = (n: TwinNode) => 120 + n.col * 200;
  const Y = (n: TwinNode) => 70 + (n.slice - 1) * 130;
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
    <svg viewBox="0 0 860 400" width="100%" role="group" aria-label="2D network graph, 12 nodes" data-testid="graph2d">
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
