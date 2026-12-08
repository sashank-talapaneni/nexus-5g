// Diagnosis, "Retrieved context · GraphRAG" (addendum page 3): the incident now, the similar past
// incidents with their similarity, the symptoms seen, the corrective actions that resolved them and
// the topology neighbours. Everything comes from the diagnosis stored with the incident (T84).
import type { GraphContext, RetrievedContext } from "../api/types";

const INCIDENT = { fill: "#ddd6fe", stroke: "#7c3aed", text: "#241a52" };
const SYMPTOM = { fill: "#e0e7ff", stroke: "#6366f1", text: "#1e1b4b" };
const ACTION = { fill: "#fde68a", stroke: "#d97706", text: "#3a2a05" };
const NEIGHBOUR = { fill: "#99f6e4", stroke: "#0d9488", text: "#06302b" };
const NOW = { fill: "#fecdd3", stroke: "#e11d48", text: "#4a0b1c" };

const shortId = (id: string) => (id.startsWith("LAB-") ? id.slice(0, 7) : id);
const symptomText = (s: string) => s.replace(/ up$/, " ↑").replace(/ down$/, " ↓");

function Pill({ x, y, w, tone, label, title }: { x: number; y: number; w: number; tone: typeof NOW; label: string; title?: string }) {
  return (
    <g>
      {title && <title>{title}</title>}
      <rect x={x - w / 2} y={y - 12} width={w} height={24} rx={12} fill={tone.fill} stroke={tone.stroke} strokeWidth={1.5} />
      <text x={x} y={y + 4} textAnchor="middle" fontSize={11.5} fill={tone.text} className="mono">{label}</text>
    </g>
  );
}

const spread = (n: number, from: number, to: number) =>
  Array.from({ length: n }, (_, i) => (n === 1 ? (from + to) / 2 : from + (i * (to - from)) / (n - 1)));

export function RetrievedGraph({ incidentId, node, rag, ctx }: { incidentId: string; node: string; rag: RetrievedContext; ctx: GraphContext | null | undefined }) {
  const incidents = (rag.incidents ?? []).slice(0, 6);
  const symptoms = (rag.observed_symptoms ?? []).slice(0, 5);
  const actions = [...new Set(incidents.map((i) => i.action).filter((a): a is string => !!a))].slice(0, 3);
  const neighbours = (ctx?.neighbours ?? []).slice(0, 4);
  const cx = 292;
  const cy = 196;
  const iy = spread(incidents.length, 28, 308);
  const sy = spread(symptoms.length, 28, 188);
  const ny = spread(neighbours.length, 262, 386);
  const ax = spread(actions.length, 66, actions.length === 2 ? 220 : 306);
  return (
    <svg
      data-testid="graph-context"
      viewBox="0 0 580 420"
      style={{ width: "100%", display: "block", marginTop: 8, borderRadius: 14, background: "rgba(255,255,255,.04)" }}
      role="img"
      aria-label={`Retrieved context for ${incidentId}: ${incidents.map((i) => `${i.id} similarity ${i.similarity.toFixed(2)}`).join(", ")}; symptoms ${symptoms.join(", ")}; neighbours ${neighbours.map((n) => n.node_id).join(", ")}`}
    >
      <g stroke="rgba(203,198,240,.45)" strokeWidth={1.2}>
        {incidents.map((i, k) => <line key={i.id} x1={cx} y1={cy} x2={64} y2={iy[k]} strokeDasharray={i.seed ? undefined : "3 4"} />)}
        {symptoms.map((s, k) => <line key={s} x1={cx} y1={cy} x2={496} y2={sy[k]} />)}
        {neighbours.map((n, k) => <line key={n.node_id} x1={cx} y1={cy} x2={480} y2={ny[k]} stroke="#2dd4bf" strokeOpacity={0.6} strokeDasharray="5 4" />)}
      </g>
      <g stroke="#d9a441" strokeWidth={1.4} strokeOpacity={0.75}>
        {incidents.map((i, k) => (i.action && actions.includes(i.action) ? <line key={i.id} x1={64} y1={iy[k]} x2={ax[actions.indexOf(i.action)]} y2={398} /> : null))}
      </g>
      {incidents.map((i, k) => (
        <g key={`s-${i.id}`} transform={`translate(${64 + (cx - 64) * 0.4} ${iy[k] + (cy - iy[k]) * 0.4})`}>
          <rect x={-19} y={-10} width={38} height={20} rx={10} fill="#1a1638" stroke="rgba(255,255,255,.25)" />
          <text y={4} textAnchor="middle" fontSize={11} fill="#f1efff" className="mono">{i.similarity.toFixed(2)}</text>
        </g>
      ))}
      {incidents.map((i, k) => (
        <g key={i.id} data-incident-node={i.id}>
          <Pill x={64} y={iy[k]} w={104} tone={INCIDENT} label={shortId(i.id)} title={`${i.id}: ${i.title} (${i.fault_type}, ${i.origin})`} />
        </g>
      ))}
      {symptoms.map((s, k) => <Pill key={s} x={496} y={sy[k]} w={146} tone={SYMPTOM} label={symptomText(s)} />)}
      {actions.map((a, k) => <Pill key={a} x={ax[k]} y={398} w={126} tone={ACTION} label={a} />)}
      {neighbours.map((n, k) => (
        <g key={n.node_id} data-neighbour={n.node_id}>
          <Pill
            x={480}
            y={ny[k]}
            w={186}
            tone={NEIGHBOUR}
            label={`${n.node_id} · ${n.relationship.split(/[ ,]/)[0].toLowerCase()}`}
            title={`${n.node_id}: ${n.relationship}${n.risk == null ? "" : `, risk ${n.risk.toFixed(2)}`}`}
          />
        </g>
      ))}
      <Pill x={cx} y={cy} w={132} tone={NOW} label={`${incidentId} now`} title={`Suspected node ${node}`} />
      <text x={cx} y={cy + 28} textAnchor="middle" fontSize={11} fill="#b6b1d9" className="mono">{node}</text>
    </svg>
  );
}

export function RetrievedLegend() {
  const dot = (color: string, text: string) => (
    <span><span aria-hidden style={{ color }}>●</span> {text}</span>
  );
  return (
    <div className="row sub" style={{ gap: 12, flexWrap: "wrap", marginTop: 8 }}>
      {dot("#a78bfa", "similar incident (similarity)")}
      {dot("#818cf8", "symptom")}
      {dot("#fcd34d", "resolved by corrective action")}
      {dot("#5eead4", "topology neighbour")}
    </div>
  );
}

// Plain-language key for the graph above, checked against backend/app/diagnosis/graphrag.py:
// lab incidents carry no action, and only incidents outside the similarity seeds get a dashed link.
export function RetrievedReadingGuide() {
  return (
    <div data-testid="graph-reading-guide" style={{ marginTop: 10 }}>
      <div className="t2" style={{ fontSize: 13 }}>How to read this graph</div>
      <ul className="sub" style={{ margin: "4px 0 0", paddingLeft: 16, lineHeight: 1.45, listStyle: "disc" }}>
        <li>Centre: the current incident, with the suspected node below it.</li>
        <li>Left: similar past incidents. KB is a written knowledge-base case, LAB a real fault from a lab session. The number on each line is the similarity, 0 to 1.</li>
        <li>Top right: symptoms seen now; the arrow is the direction the metric moved.</li>
        <li>Bottom right: topology neighbours of the suspected node (upstream, downstream, shared or related) on teal dashed lines. A grey dashed line to a past incident means graph expansion found it.</li>
        <li>Yellow: the action that resolved similar knowledge-base incidents; lab incidents record none.</li>
        <li>Supporting evidence for the reasoner, not proof of cause: the rules or the model decide.</li>
      </ul>
    </div>
  );
}
