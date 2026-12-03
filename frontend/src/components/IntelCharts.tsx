// The two drawings DECISIONS 1.9 asks for on the Intelligence page: the metric chain with edge
// strengths (Causal evidence) and history plus dashed projection against the SLA line (Forecast).
import type { Explanation, Forecast } from "../api/types";
import { nodeSeries } from "../live/derive";
import { useLive } from "../live/store";

type Edge = NonNullable<Explanation["relevant_edges"]>[number];

const W = 640;
const BOX_W = 124;
const BOX_H = 30;

/** Column per metric: one step to the right of its furthest cause. Bounded, so a cycle cannot hang. */
export function chainColumns(edges: Edge[]): Map<string, number> {
  const col = new Map<string, number>();
  edges.forEach((e) => {
    col.set(e.cause_metric, 0);
    col.set(e.effect_metric, 0);
  });
  for (let pass = 0; pass < col.size - 1; pass++) {
    edges.forEach((e) => col.set(e.effect_metric, Math.max(col.get(e.effect_metric)!, col.get(e.cause_metric)! + 1)));
  }
  return col;
}

export function MetricChain({ edges, labels }: { edges: Edge[]; labels: Record<string, string> }) {
  const col = chainColumns(edges);
  const columns: string[][] = [];
  col.forEach((c, m) => (columns[c] ??= []).push(m));
  const used = columns.filter(Boolean);
  // An edge that skips a column arcs above the boxes it would otherwise run behind.
  const top = edges.some((e) => col.get(e.effect_metric)! - col.get(e.cause_metric)! > 1) ? 30 : 0;
  const body = Math.max(...used.map((c) => c.length)) * 52 + 8;
  const height = body + top;
  const pos = new Map<string, { x: number; y: number }>();
  used.forEach((metrics, i) =>
    metrics.forEach((m, j) =>
      pos.set(m, {
        x: used.length === 1 ? (W - BOX_W) / 2 : (i * (W - BOX_W - 2)) / (used.length - 1) + 1,
        y: top + (body * (j + 0.5)) / metrics.length - BOX_H / 2,
      }),
    ),
  );
  const name = (m: string) => labels[m] ?? m;
  return (
    <svg
      data-testid="metric-chain"
      viewBox={`0 0 ${W} ${height}`}
      style={{ width: "100%", maxWidth: 760, display: "block", marginTop: 8 }}
      role="img"
      aria-label={`Metric chain: ${edges.map((e) => `${name(e.cause_metric)} to ${name(e.effect_metric)}, strength ${e.strength.toFixed(2)}`).join("; ")}`}
    >
      {edges.map((e) => {
        const a = pos.get(e.cause_metric)!;
        const b = pos.get(e.effect_metric)!;
        const x1 = a.x + BOX_W;
        const y1 = a.y + BOX_H / 2;
        const x2 = b.x;
        const y2 = b.y + BOX_H / 2;
        const skips = col.get(e.effect_metric)! - col.get(e.cause_metric)! > 1;
        const cy = skips ? Math.min(y1, y2) - 58 : (y1 + y2) / 2;
        // Labels sit nearer the effect so edges that share a cause do not print over each other.
        const t = skips ? 0.5 : 0.7;
        const lx = skips ? (x1 + x2) / 2 : x1 + (x2 - x1) * t;
        const ly = skips ? 0.25 * y1 + 0.5 * cy + 0.25 * y2 : y1 + (y2 - y1) * t;
        const d = skips ? `M ${x1} ${y1} Q ${(x1 + x2) / 2} ${cy} ${x2} ${y2}` : `M ${x1} ${y1} L ${x2} ${y2}`;
        return (
          <g key={`${e.cause_metric}-${e.effect_metric}`}>
            <path d={d} fill="none" stroke="#a78bfa" strokeOpacity={0.75} strokeWidth={1 + 3 * e.strength} />
            <path d={`M ${x2} ${y2} l -8 -5 l 0 10 z`} fill="#a78bfa" />
            <text x={lx} y={ly - 5} textAnchor="middle" fontSize={11} fill="#f1efff" className="mono">
              {e.strength.toFixed(2)}
            </text>
          </g>
        );
      })}
      {[...pos].map(([m, p]) => (
        <g key={m}>
          <rect x={p.x} y={p.y} width={BOX_W} height={BOX_H} rx={9} fill="#2a2352" stroke="rgba(255,255,255,.2)" />
          <text x={p.x + BOX_W / 2} y={p.y + BOX_H / 2 + 4} textAnchor="middle" fontSize={12} fill="#f1efff">
            {name(m)}
          </text>
        </g>
      ))}
    </svg>
  );
}

const CH = 170;
const PAD = { left: 40, right: 12, top: 14, bottom: 22 };

/** Latency: recent measured history (solid), the estimate (dashed) and the slice SLA limit. */
export function LatencyForecastChart({ f }: { f: Forecast }) {
  const ticks = useLive((s) => s.ticks);
  const sla = (f.breaches ?? []).find((b) => b.metric === "latency_ms");
  const projected = (f.points ?? [])
    .filter((p) => p.metric === "latency_ms" && p.projected_value != null)
    .sort((a, b) => a.horizon_s - b.horizon_s)
    .map((p) => ({ t: p.horizon_s, v: p.projected_value! }));
  if (!sla || !projected.length) return null;

  const series = nodeSeries(ticks, f.node_id, "latency_ms").slice(-(f.history_points || 24));
  const end = series.length ? Date.parse(series[series.length - 1].ts) : 0;
  const history = series.map((p) => ({ t: (Date.parse(p.ts) - end) / 1000, v: p.value }));
  const known = history.filter((p): p is { t: number; v: number } => p.v != null);
  const now = sla.current_value ?? known[known.length - 1]?.v;
  const dashed = now == null ? projected : [{ t: 0, v: now }, ...projected];

  const t0 = Math.min(known[0]?.t ?? 0, -60);
  const t1 = projected[projected.length - 1].t;
  const top = 1.1 * Math.max(sla.limit, ...known.map((p) => p.v), ...dashed.map((p) => p.v));
  const x = (t: number) => PAD.left + ((t - t0) / (t1 - t0)) * (W - PAD.left - PAD.right);
  const y = (v: number) => CH - PAD.bottom - (v / top) * (CH - PAD.top - PAD.bottom);
  const line = (pts: { t: number; v: number }[]) => pts.map((p) => `${x(p.t).toFixed(1)},${y(p.v).toFixed(1)}`).join(" ");

  return (
    <div style={{ marginTop: 10 }}>
      <div className="sub">Latency at {f.node_id}: measured (solid), estimate (dashed), {f.sla_slice} SLA limit (amber)</div>
      <svg
        data-testid="forecast-chart"
        viewBox={`0 0 ${W} ${CH}`}
        style={{ width: "100%", maxWidth: 760, display: "block" }}
        role="img"
        aria-label={`Latency history and estimate for ${f.node_id} against the ${sla.limit.toFixed(0)} ms SLA limit`}
      >
        <line x1={PAD.left} x2={W - PAD.right} y1={y(0)} y2={y(0)} stroke="rgba(255,255,255,.18)" />
        <line x1={x(0)} x2={x(0)} y1={PAD.top} y2={y(0)} stroke="rgba(255,255,255,.18)" />
        <line data-testid="sla-line" x1={PAD.left} x2={W - PAD.right} y1={y(sla.limit)} y2={y(sla.limit)} stroke="#fcd34d" strokeDasharray="2 4" strokeWidth={1.5} />
        <text x={PAD.left - 6} y={y(sla.limit) + 4} textAnchor="end" fontSize={11} fill="#fcd34d">{sla.limit.toFixed(0)}</text>
        <text x={PAD.left - 6} y={y(0) + 4} textAnchor="end" fontSize={11} fill="#b6b1d9">0 ms</text>
        {known.length > 1 && <polyline data-testid="history-line" points={line(known)} fill="none" stroke="#a78bfa" strokeWidth={2} />}
        <polyline data-testid="projection-line" points={line(dashed)} fill="none" stroke="#c4b5fd" strokeWidth={2} strokeDasharray="6 5" />
        {projected.map((p) => <circle key={p.t} cx={x(p.t)} cy={y(p.v)} r={3} fill="#c4b5fd" />)}
        {known.length > 1 && <text x={x(known[0].t)} y={CH - 6} fontSize={11} fill="#b6b1d9">{Math.round(known[0].t)} s</text>}
        <text x={x(0)} y={CH - 6} textAnchor="middle" fontSize={11} fill="#b6b1d9">now</text>
        {projected.map((p) => (
          <text key={p.t} x={x(p.t)} y={CH - 6} textAnchor={p.t === t1 ? "end" : "middle"} fontSize={11} fill="#b6b1d9">
            +{p.t / 60} min
          </text>
        ))}
      </svg>
    </div>
  );
}
