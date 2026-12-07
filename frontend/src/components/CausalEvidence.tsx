// Intelligence, Causal evidence tab (addendum page 4): the NOTEARS metric graph, its edges, the
// comparison with the correlation graph, the method, per-slice runs and how diagnosis uses it.
// Everything shown comes from GET /api/causal-graph and the incident's explanation (T83).
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { CausalEdge, CausalGraphResponse, Explanation } from "../api/types";
import { useLive } from "../live/store";
import { DataState, type DataStatus } from "./DataState";
import { Chip, DenseCard, GlassCard } from "./ui";
import { InfoTip } from "./InfoTip";

const SHORT: Record<string, string> = {
  cpu: "cpu",
  memory: "memory",
  latency_ms: "latency",
  packet_loss: "loss",
  throughput_mbps: "thr",
  prb_utilization: "prb",
};
const short = (m: string) => SHORT[m] ?? m;
const SLICE_ORDER = ["eMBB", "URLLC", "mMTC"];
const edgeName = (e: { cause_metric: string; effect_metric: string }) => `${short(e.cause_metric)} → ${short(e.effect_metric)}`;

type Point = { x: number; y: number };
const NODES: Record<string, Point & { w: number }> = {
  cpu: { x: 170, y: 128, w: 128 },
  latency_ms: { x: 466, y: 128, w: 140 },
  memory: { x: 170, y: 291, w: 128 },
  throughput_mbps: { x: 770, y: 291, w: 176 },
  packet_loss: { x: 466, y: 372, w: 152 },
  prb_utilization: { x: 170, y: 455, w: 176 },
};
const NODE_H = 36;

const at = (a: Point, c: Point, b: Point, t: number): Point => ({
  x: (1 - t) * (1 - t) * a.x + 2 * (1 - t) * t * c.x + t * t * b.x,
  y: (1 - t) * (1 - t) * a.y + 2 * (1 - t) * t * c.y + t * t * b.y,
});
const inside = (p: Point, name: string, pad = 8) => {
  const n = NODES[name];
  return Math.abs(p.x - n.x) < n.w / 2 + pad && Math.abs(p.y - n.y) < NODE_H / 2 + pad;
};

interface Routed {
  edge: CausalEdge;
  d: string;
  tip: Point;
  angle: number;
  label: Point;
}

/** A straight edge where it is clear, otherwise bowed far enough to pass beside the boxes. */
export function routeEdges(edges: CausalEdge[]): Routed[] {
  const labels: Point[] = [];
  return edges
    .filter((e) => NODES[e.cause_metric] && NODES[e.effect_metric])
    .map((edge) => {
      const a = NODES[edge.cause_metric];
      const b = NODES[edge.effect_metric];
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      const normal = { x: -(b.y - a.y) / len, y: (b.x - a.x) / len };
      const others = Object.keys(NODES).filter((m) => m !== edge.cause_metric && m !== edge.effect_metric);
      const steps = Array.from({ length: 49 }, (_, i) => (i + 1) / 50);
      let control = mid;
      for (const bow of [0, 90, -90, 150, -150, 220, -220, 300, -300]) {
        const c = { x: mid.x + normal.x * bow, y: mid.y + normal.y * bow };
        const path = steps.map((t) => at(a, c, b, t));
        if (path.every((p) => p.x > 12 && p.x < 898 && p.y > 68 && p.y < 515 && !others.some((m) => inside(p, m, 30)))) {
          control = c;
          break;
        }
      }
      // visible part of the curve: from leaving the cause box to reaching the effect box
      let t0 = 0;
      let t1 = 1;
      while (t0 < 0.45 && inside(at(a, control, b, t0), edge.cause_metric, 4)) t0 += 0.01;
      while (t1 > 0.55 && inside(at(a, control, b, t1), edge.effect_metric, 6)) t1 -= 0.01;
      const start = at(a, control, b, t0);
      const tip = at(a, control, b, t1);
      const before = at(a, control, b, t1 - 0.03);
      const angle = (Math.atan2(tip.y - before.y, tip.x - before.x) * 180) / Math.PI;
      const pick = [0.5, 0.38, 0.62, 0.28, 0.72]
        .map((u) => at(a, control, b, t0 + (t1 - t0) * u))
        .find((p) => labels.every((q) => Math.abs(p.x - q.x) > 56 || Math.abs(p.y - q.y) > 26));
      const label = pick ?? at(a, control, b, (t0 + t1) / 2);
      labels.push(label);
      // quadratic segment between t0 and t1
      const c01 = {
        x: (1 - t0) * ((1 - t1) * a.x + t1 * control.x) + t0 * ((1 - t1) * control.x + t1 * b.x),
        y: (1 - t0) * ((1 - t1) * a.y + t1 * control.y) + t0 * ((1 - t1) * control.y + t1 * b.y),
      };
      return { edge, d: `M ${start.x} ${start.y} Q ${c01.x} ${c01.y} ${tip.x} ${tip.y}`, tip, angle, label };
    });
}

function NotearsGraph({ graph, abnormal }: { graph: CausalGraphResponse; abnormal: Set<string> }) {
  const level = graph.method?.stability_level ?? 0.5;
  const routed = routeEdges(graph.edges ?? []);
  return (
    <svg
      data-testid="notears-graph"
      viewBox="0 60 910 440"
      style={{ width: "100%", display: "block", marginTop: 8, borderRadius: 14, background: "rgba(255,255,255,.04)" }}
      role="img"
      aria-label={`Learned metric graph: ${(graph.edges ?? []).map((e) => `${short(e.cause_metric)} to ${short(e.effect_metric)}, weight ${e.weight.toFixed(2)}, stability ${e.stability.toFixed(2)}`).join("; ")}`}
    >
      {routed.map(({ edge, d, tip, angle }) => {
        const width = 1 + 4 * edge.stability;
        const size = 7 + width;
        return (
          <g key={edgeName(edge)} opacity={edge.stability < level ? 0.4 : 1} data-edge={edgeName(edge)} data-faded={String(edge.stability < level)}>
            <path d={d} fill="none" stroke="#a78bfa" strokeWidth={width} />
            <path d={`M 4 0 L ${-size} ${-size / 1.8} L ${-size} ${size / 1.8} Z`} fill="#a78bfa" transform={`translate(${tip.x} ${tip.y}) rotate(${angle})`} />
          </g>
        );
      })}
      {Object.entries(NODES).map(([m, n]) => (
        <g key={m}>
          <rect x={n.x - n.w / 2} y={n.y - NODE_H / 2} width={n.w} height={NODE_H} rx={NODE_H / 2} fill="#ddd6fe" stroke={abnormal.has(m) ? "#fb7185" : "#7c3aed"} strokeWidth={abnormal.has(m) ? 4 : 1.5} />
          <text x={n.x} y={n.y + 5} textAnchor="middle" fontSize={14} fill="#241a52" className="mono">{m}</text>
        </g>
      ))}
      {routed.map(({ edge, label }) => (
        <g key={`w-${edgeName(edge)}`}>
          <rect x={label.x - 27} y={label.y - 12} width={54} height={24} rx={12} fill="#1a1638" stroke="rgba(255,255,255,.28)" />
          <text x={label.x} y={label.y + 4} textAnchor="middle" fontSize={13} fill="#f1efff" className="mono">{edge.weight.toFixed(2)}</text>
        </g>
      ))}
    </svg>
  );
}

function Runs({ runs, first }: { runs: CausalGraphResponse["slices"]; first: string }) {
  return (
    <table className="tbl">
      <thead><tr><th>{first}</th><th>Edges found</th><th>Agrees with others</th></tr></thead>
      <tbody>
        {(runs ?? []).map((r) => (
          <tr key={r.name} title={(r.edges ?? []).join(", ")}>
            <td>{r.name.replace(/_/g, " ")}</td>
            <td className="mono">{r.edges_found}</td>
            <td className="mono">{r.agrees} of {r.edges_found}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function CausalEvidence({ e }: { e: Explanation }) {
  const q = useQuery({ queryKey: ["causal-graph", e.source], queryFn: api.causalGraph, retry: false });
  const link = useLive((s) => s.link);
  const g = q.data;
  const status: DataStatus = !g
    ? q.isError ? (link === "disconnected" ? "disconnected" : "error") : "loading"
    : !g.available ? "empty" : link === "disconnected" ? "disconnected" : "ready";
  const m = g?.method;
  const abnormal = new Set((e.abnormal_metrics ?? []).map((x) => x.metric));
  const used = e.relevant_edges ?? [];
  const edges = g?.edges ?? [];

  if (!g || !g.available) {
    return (
      <DenseCard data-testid="causal" style={{ minHeight: 420 }}>
        <span className="t">Learned metric graph · NOTEARS<InfoTip term="causal_graph" /></span>
        <DataState status={status} emptyText={g?.reason ?? "No learned graph yet."} errorText="The learned metric graph could not be loaded. Check that the backend is running, then retry." onRetry={() => void q.refetch()} minHeight={300}>
          {null}
        </DataState>
      </DenseCard>
    );
  }
  return (
    <div className="col" data-testid="causal">
      <DataState status={status}>
        <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap" }}>
          <GlassCard style={{ flex: "2 1 620px", minWidth: 0, padding: 20 }} data-testid="causal-graph-card">
            <div className="row between center">
              <span className="t">Learned metric graph · NOTEARS<InfoTip term="causal_graph" /></span>
              <Chip tone="amber">{g.label}</Chip>
            </div>
            {edges.length ? <NotearsGraph graph={g} abnormal={abnormal} /> : <div className="note" style={{ minHeight: 200 }}>No edge passed the threshold, the stability level and cross-slice voting.</div>}
            <div className="note" style={{ marginTop: 10 }}>
              Edge thickness shows stability across {m?.bootstraps} bootstrap resamples. Labels are learned weights. Faded edges are below the {m?.stability_level} stability level. A rose outline marks a metric that is abnormal at {e.node_id}. Learned offline from the {m?.data} ({m?.rows.toLocaleString("en-US")} rows).
            </div>
          </GlassCard>
          <div className="col" style={{ flex: "1 1 340px", minWidth: 0 }}>
            <DenseCard>
              <div className="t">Edges</div>
              <table className="tbl" data-testid="causal-edges">
                <thead><tr><th>Edge</th><th>Weight</th><th>Stability</th><th>Corr. graph</th></tr></thead>
                <tbody>
                  {edges.map((x) => (
                    <tr key={edgeName(x)}>
                      <td className="mono">{edgeName(x)}</td>
                      <td className="mono">{x.weight.toFixed(2)}</td>
                      <td className="mono">{x.stability.toFixed(2)}</td>
                      <td className={x.in_correlation_graph ? "ok" : "warn"}>{x.in_correlation_graph ? "agrees" : "differs"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DenseCard>
            <DenseCard data-testid="causal-comparison">
              <div className="t">Comparison with correlation graph</div>
              <div className="row" style={{ marginTop: 8 }}>
                <div className="tile"><div className="lab">Edge agreement</div><div className="big ok">{g.agreement} / {edges.length}</div></div>
                <div className="tile"><div className="lab">Acyclic</div><div className={`big ${g.acyclic ? "ok" : "bad"}`}>{g.acyclic ? "Yes" : "No"}</div></div>
                <div className="tile"><div className="lab">Structural distance</div><div className="big">{g.structural_distance ?? "n/a"}</div></div>
              </div>
              <div className="sub" style={{ marginTop: 6 }}>
                The correlation graph has {g.correlation_edges} edges. Structural distance counts missing, extra and reversed edges between the two.
              </div>
            </DenseCard>
            <DenseCard data-testid="causal-method">
              <div className="t">Method</div>
              <div className="note" style={{ marginTop: 4 }}>
                Linear NOTEARS with an acyclicity penalty and L1 sparsity ({m?.lambda1}). Seed {m?.seed}, threshold {m?.threshold}, {m?.bootstraps} bootstraps, cross-slice voting. Physical priors forbid a delivery metric (latency, loss, throughput) from driving a resource, and throughput from driving latency or loss.
              </div>
              <details style={{ marginTop: 4 }}>
                <summary className="sub" style={{ cursor: "pointer" }}>All {m?.forbidden.length} forbidden directions</summary>
                <div className="note mono">{m?.forbidden.map((f) => f.split(" -> ").map(short).join(" → ")).join(", ")}</div>
              </details>
            </DenseCard>
          </div>
        </div>
        <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap", marginTop: 14 }}>
          <DenseCard style={{ flex: "1 1 300px", minWidth: 0 }} data-testid="causal-slices">
            <div className="t">Per-slice runs</div>
            <Runs runs={[...(g.slices ?? [])].sort((a, b) => SLICE_ORDER.indexOf(a.name) - SLICE_ORDER.indexOf(b.name))} first="Slice" />
            <details style={{ marginTop: 6 }}>
              <summary className="sub" style={{ cursor: "pointer" }}>Runs per fault context</summary>
              <Runs runs={g.contexts} first="Context" />
            </details>
          </DenseCard>
          <DenseCard style={{ flex: "1 1 300px", minWidth: 0 }} data-testid="causal-voting">
            <div className="t">Cross-slice voting</div>
            <div className="note" style={{ marginTop: 4 }}>
              An edge is kept only if it passes the stability level in at least {m?.min_slice_votes} slices. Edges that fail are listed as unconfirmed.
            </div>
            <div className="row" style={{ gap: 8, marginTop: 8 }}>
              <Chip tone="teal">{edges.length} edges kept</Chip>
              <Chip tone="gray">{(g.unconfirmed ?? []).length} unconfirmed</Chip>
            </div>
            {(g.unconfirmed ?? []).length > 0 && (
              <details style={{ marginTop: 6 }}>
                <summary className="sub" style={{ cursor: "pointer" }}>Unconfirmed edges</summary>
                <div className="note mono">{(g.unconfirmed ?? []).map((x) => `${edgeName(x)} (${x.slice_votes}/${x.slices_total})`).join(", ")}</div>
              </details>
            )}
          </DenseCard>
          <DenseCard style={{ flex: "1 1 300px", minWidth: 0 }} data-testid="causal-use">
            <div className="t">How the diagnosis uses it</div>
            <div className="note" style={{ marginTop: 4 }}>
              Stable edges that touch the abnormal metrics are given to the reasoner as evidence (listed on the Diagnosis page). They support a hypothesis and never prove a cause.
            </div>
            <div className="sub" style={{ marginTop: 8 }}>For {e.incident_id} at {e.node_id}:</div>
            {used.length ? (
              <ul className="note mono" style={{ margin: "4px 0 0", paddingLeft: 16 }} data-testid="causal-incident-edges">
                {used.map((x) => <li key={edgeName(x)}>{edgeName(x)}{x.weight == null ? "" : ` (${x.weight.toFixed(2)})`}</li>)}
              </ul>
            ) : (
              <div className="note">No learned edge touches this incident's abnormal metrics.</div>
            )}
          </DenseCard>
        </div>
      </DataState>
    </div>
  );
}
