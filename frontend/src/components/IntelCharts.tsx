// The forecast drawing DECISIONS 1.9 asks for on the Intelligence page: history plus dashed
// projection against the SLA line. The metric graph is in CausalEvidence.tsx.
import type { Forecast } from "../api/types";
import { nodeSeries } from "../live/derive";
import { useLive } from "../live/store";

const W = 640;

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
