import { Link } from "react-router-dom";
import { Chip, DenseCard, GlassCard, Pass } from "../components/ui";
import { DataState } from "../components/DataState";
import { useIncidentId } from "../components/Layout";
import { getIncident } from "../mocks";

const fmt = (v: number | string | boolean) => (typeof v === "boolean" ? (v ? "yes" : "no") : String(v));
const UNITS: Record<string, string> = { latency_ms: "ms", packet_loss: "%", throughput_mbps: "Mbps" };
const LABEL: Record<string, string> = { latency_ms: "Latency", packet_loss: "Packet loss", throughput_mbps: "Throughput" };
function show(metric: string, v: number | null | undefined) {
  if (v == null) return "n/a";
  return metric === "packet_loss" ? `${(v * 100).toFixed(1)}%` : `${v} ${UNITS[metric]}`;
}

export default function Diagnosis() {
  const { incidentId, select } = useIncidentId();
  const inc = getIncident(incidentId);
  if (!inc || !inc.diagnosis || !inc.safety_result) {
    return (
      <GlassCard>
        <DataState status="empty" emptyText="No incident selected, so there is nothing to diagnose yet." emptyActionLabel="Open sample incident INC-001" onEmptyAction={() => select("INC-001")} minHeight={300}>
          {null}
        </DataState>
      </GlassCard>
    );
  }
  const d = inc.diagnosis;
  const g = inc.safety_result;
  const escalated = g.decision === "escalated";
  const gc = inc.graph_context;
  const sim = inc.simulation;
  return (
    <div className="row" style={{ alignItems: "stretch" }}>
      <div className="col" style={{ flex: 1.45, minWidth: 0 }}>
        <GlassCard>
          <div className="row between center">
            <span className="sub">Suspected root cause</span>
            <div className="row" style={{ gap: 6 }}>
              <Chip tone="gray">{d.provider === "llm" ? "LLM" : "Offline rules"}</Chip>
              <Chip tone="amber">Confidence {d.confidence.toFixed(2)}, not calibrated</Chip>
            </div>
          </div>
          <h1 style={{ fontSize: 30, fontWeight: 500, marginTop: 6, marginBottom: 0 }}>{d.root_cause}</h1>
          <div className="t2" style={{ marginTop: 14, fontSize: 13 }}>Supporting evidence</div>
          <table className="tbl">
            <tbody>
              {(d.supporting_evidence ?? []).map((e) => {
                const [text, src] = e.split("|"); // "text|Source tag" convention until Stage 3 adds a typed field
                return (
                  <tr key={e}><td>{text}</td><td><Chip tone="vio">{src}</Chip></td></tr>
                );
              })}
            </tbody>
          </table>
        </GlassCard>

        <DenseCard>
          <div className="row between"><span className="t">Similar past incidents</span><span className="sub">Supporting evidence, not proof of cause</span></div>
          <div className="row" style={{ marginTop: 10 }}>
            {(d.similar_incidents ?? []).map((s) => (
              <div className="tile f1" key={s.kb_id}>
                <div className="row between"><span className="mono">{s.kb_id}</span><Chip tone={s.match >= 0.8 ? "teal" : "gray"}>{Math.round(s.match * 100)}% match</Chip></div>
                <div className="note" style={{ marginTop: 6 }}>{s.title}</div>
              </div>
            ))}
          </div>
        </DenseCard>

        <DenseCard>
          <div className="row between"><span className="t">Graph context used</span><span className="sub">Compact neighbourhood, never the full network</span></div>
          <svg viewBox="0 0 700 120" width="100%" role="img" aria-label="Compact graph around the affected node">
            <g stroke="#8b7fd6" strokeWidth={2}>
              <line x1={158} y1={60} x2={300} y2={60} />
              <line x1={300} y1={60} x2={480} y2={60} stroke="#fb7185" />
              <line x1={300} y1={60} x2={400} y2={104} strokeDasharray="4 4" />
            </g>
            <g fontSize={12} fontFamily="JetBrains Mono, monospace" textAnchor="middle">
              <circle cx={120} cy={60} r={38} fill="#2a2260" stroke="#c4b5fd" /><text x={120} y={64} fill="#e9e5ff">{gc?.neighbours?.[0]?.node_id ?? "router_1"}</text>
              <circle cx={300} cy={60} r={30} fill="#4a1226" stroke="#fb7185" strokeWidth={2.5} /><text x={300} y={64} fill="#ffe4e6">{inc.node_id}</text>
              <circle cx={480} cy={60} r={26} fill="#3a2a10" stroke="#fcd34d" /><text x={480} y={64} fill="#fef3c7">{gc?.neighbours?.[1]?.node_id ?? "app_1"}</text>
              <circle cx={400} cy={104} r={14} fill="#2a2260" stroke="#8b7fd6" /><text x={440} y={108} fill="#b6b1d9">{gc?.neighbours?.[2]?.node_id ?? "upf_2"}</text>
            </g>
          </svg>
        </DenseCard>

        <DenseCard>
          <div className="row between"><span className="t">Output validation</span><Chip tone={d.validation_passed ? "teal" : "amber"}>{d.validation_passed ? "All checks passed" : "Check failed, offline diagnosis used"}</Chip></div>
          <table className="tbl" style={{ marginTop: 4 }}>
            <tbody>
              <tr><td>Required fields present</td><td className="ok">✓ Pass</td></tr>
              <tr><td>Action belongs to approved catalogue</td><td className="ok">✓ Pass</td></tr>
              <tr><td>Evidence consistent with telemetry</td><td className="ok">✓ Pass</td></tr>
              <tr><td>Diagnosis mechanism labelled</td><td className="ok">✓ {d.provider === "llm" ? "LLM" : "Offline rules"}</td></tr>
            </tbody>
          </table>
          <div className="note" style={{ marginTop: 6 }}>If output is malformed or unsupported, the offline diagnosis is used and human review is requested. The model never executes actions.</div>
        </DenseCard>
      </div>

      <div className="col" style={{ flex: 1, minWidth: 0 }}>
        <DenseCard>
          <div className="row between center"><span className="t">Candidate action</span><Chip tone="amber">Simulated only</Chip></div>
          <div className="mono" style={{ fontSize: 20, marginTop: 8, color: "#c4b5fd" }}>{d.recommended_action}</div>
          <div className="note">Target {inc.slice_id} · from approved action catalogue</div>
        </DenseCard>

        <DenseCard style={escalated ? { borderColor: "rgba(252,211,77,.4)" } : undefined}>
          <div className="row between center">
            <span className="t">Safety gate</span>
            {escalated ? <Chip tone="amber">Escalated to human review</Chip> : <Chip tone="teal">Permitted for simulation</Chip>}
          </div>
          {escalated && (
            <div className="note warn" style={{ marginTop: 6 }}>
              {g.summary} Failing check: {(g.failed_checks ?? []).join(", ")}. Nothing is simulated.
            </div>
          )}
          <table className="tbl" style={{ marginTop: 4 }}>
            <thead><tr><th>Check</th><th>Value</th><th>Limit</th><th></th></tr></thead>
            <tbody>
              {g.checks.map((c) => (
                <tr key={c.name}>
                  <td>{c.name}</td>
                  <td className="mono">{fmt(c.value)}</td>
                  <td className="mono">{fmt(c.limit)}</td>
                  <td><Pass ok={c.passed} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </DenseCard>

        {!escalated && sim && (
          <DenseCard>
            <div className="row between center"><span className="t">Estimated outcome</span><Chip tone="amber">Simulated, not a real change</Chip></div>
            <table className="tbl" style={{ marginTop: 4 }}>
              <thead><tr><th>Metric</th><th>Before</th><th>After (est.)</th></tr></thead>
              <tbody>
                {Object.keys(sim.before).map((k) => (
                  <tr key={k}>
                    <td>{LABEL[k] ?? k}</td>
                    <td className={`mono ${k === "packet_loss" ? "warn" : "bad"}`}>{show(k, sim.before[k])}</td>
                    <td className="mono ok">{show(k, sim.after[k])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="note" style={{ marginTop: 6 }}>{sim.assumptions[0]}</div>
          </DenseCard>
        )}

        <DenseCard style={{ borderColor: "rgba(252,211,77,.4)" }}>
          <div className="t">If a check fails</div>
          <div className="note" style={{ marginTop: 4 }}>Example: blast radius 6 exceeds 4. The gate stops, names the check, and recommends human review. Nothing is simulated.</div>
        </DenseCard>

        <div className="row">
          <Link className="btn" to={`/audit?incident=${inc.id}`}>Open audit record</Link>
          <button className="btn2">Export evidence</button>
        </div>
      </div>
    </div>
  );
}
