import { useMutation } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { GraphContext, Incident } from "../api/types";
import { DataState } from "../components/DataState";
import { useIncidentId } from "../components/Layout";
import { CalibrationChip, Chip, DenseCard, GlassCard, Pass, intervalText } from "../components/ui";
import { useIncident } from "../live/useIncident";
import { newestLiveIncident, useLive } from "../live/store";

const fmt = (v: number | string | boolean) => (typeof v === "boolean" ? (v ? "yes" : "no") : String(v));
const UNITS: Record<string, string> = {
  latency_ms: "ms",
  throughput_mbps: "Mbps",
};
const LABEL: Record<string, string> = {
  latency_ms: "Latency",
  packet_loss: "Packet loss",
  throughput_mbps: "Throughput",
  cpu: "CPU",
  memory: "Memory",
  prb_utilization: "PRB utilization",
};
const FRACTION = new Set(["cpu", "memory", "packet_loss", "prb_utilization"]);
function show(metric: string, v: number | null | undefined) {
  if (v == null) return "n/a";
  if (FRACTION.has(metric)) return `${(v * 100).toFixed(1)}%`;
  return `${v.toFixed(1)} ${UNITS[metric] ?? ""}`.trim();
}
const ACTION_LABEL: Record<string, string> = {
  reroute_slice: "Reroute slice traffic",
  scale_capacity: "Scale capacity",
  alternate_path: "Switch to alternate path",
  migrate_workload: "Migrate workload",
  low_latency_route: "Apply low-latency route",
};

function exportEvidence(inc: Incident) {
  const blob = new Blob([JSON.stringify({ exported_from: "NEXUS-5G (simulated remediation only)", incident: inc }, null, 2)], {
    type: "application/json",
  });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `nexus-evidence-${inc.id}.json`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** The affected node in the middle, up to three neighbours around it, risk shown by colour AND text. */
function GraphSketch({ node, ctx }: { node: string; ctx: GraphContext | null | undefined }) {
  const ns = (ctx?.neighbours ?? []).slice(0, 4);
  const tone = (risk?: number | null) =>
    risk == null ? { stroke: "#8b7fd6", fill: "#2a2260", text: "#e9e5ff" } : risk >= 0.6 ? { stroke: "#fb7185", fill: "#4a1226", text: "#ffe4e6" } : risk >= 0.35 ? { stroke: "#fcd34d", fill: "#3a2a10", text: "#fef3c7" } : { stroke: "#c4b5fd", fill: "#2a2260", text: "#e9e5ff" };
  const cx = 350;
  const spots = [
    [130, 60],
    [570, 60],
    [215, 130],
    [485, 130],
  ];
  return (
    <svg viewBox="0 0 700 188" width="100%" role="img" aria-label={`Compact graph around ${node}`} data-testid="graph-context">
      <g stroke="#8b7fd6" strokeWidth={2}>
        {ns.map((n, i) => (
          <line key={n.node_id} x1={cx} y1={60} x2={spots[i][0]} y2={spots[i][1]} strokeDasharray={n.hops > 1 ? "4 4" : undefined} stroke={n.risk != null && n.risk >= 0.6 ? "#fb7185" : "#8b7fd6"} />
        ))}
      </g>
      <g fontSize={12} fontFamily="JetBrains Mono, monospace" textAnchor="middle">
        {ns.map((n, i) => {
          const c = tone(n.risk);
          return (
            <g key={n.node_id} data-neighbour={n.node_id}>
              <circle cx={spots[i][0]} cy={spots[i][1]} r={i < 2 ? 36 : 18} fill={c.fill} stroke={c.stroke} />
              <text x={spots[i][0]} y={spots[i][1] + (i < 2 ? 4 : 36)} fill={c.text}>{n.node_id}</text>
              <text x={spots[i][0]} y={spots[i][1] + (i < 2 ? 18 : 48)} fill="#b6b1d9" fontSize={10}>{n.relationship}</text>
            </g>
          );
        })}
        <circle cx={cx} cy={60} r={34} fill="#4a1226" stroke="#fb7185" strokeWidth={2.5} />
        <text x={cx} y={64} fill="#ffe4e6">{node}</text>
      </g>
    </svg>
  );
}

export default function Diagnosis() {
  const { incidentId, select } = useIncidentId();
  const incidents = useLive((s) => s.incidents);
  const lookup = useIncident(incidentId);
  const rerun = useMutation({
    mutationFn: (id: string) => api.diagnose(id),
    onSuccess: (inc) => useLive.getState().upsertIncident(inc),
  });

  if (lookup.status !== "ready") {
    const newest = newestLiveIncident(incidents) ?? Object.values(incidents).sort((a, b) => (a.id < b.id ? 1 : -1))[0];
    const status =
      lookup.status === "loading" ? "loading" : lookup.status === "error" ? "error" : "empty";
    const text =
      lookup.status === "missing"
        ? `No incident ${incidentId} exists. Pick another incident.`
        : "No incident selected, so there is nothing to diagnose yet. Inject a fault on the Dashboard to create one.";
    return (
      <GlassCard>
        <DataState
          status={status}
          emptyText={text}
          emptyActionLabel={newest ? `Open ${newest.id}` : undefined}
          onEmptyAction={newest ? () => select(newest.id) : undefined}
          errorText={lookup.status === "error" ? lookup.message : undefined}
          onRetry={lookup.status === "error" ? lookup.retry : undefined}
          minHeight={300}
        >
          {null}
        </DataState>
      </GlassCard>
    );
  }

  const inc = lookup.incident;
  const d = inc.diagnosis;
  const g = inc.safety_result;
  if (!d || !g) {
    const resolved = inc.status === "resolved" || inc.status === "closed";
    return (
      <GlassCard>
        <div className="col" style={{ minHeight: 240, justifyContent: "center", alignItems: "center", gap: 10 }} data-testid="diagnosis-pending">
          <Chip tone="gray">{resolved ? "Closed without a diagnosis" : "Diagnosis pending"}</Chip>
          <div className="t2" style={{ textAlign: "center", maxWidth: 520 }}>
            {resolved
              ? `${inc.id} cleared before it was diagnosed.`
              : `${inc.id} was detected at ${inc.node_id}. The root cause is worked out a few seconds after the first alert, once the source is localised.`}
          </div>
          {!resolved && (
            <button className="btn2" onClick={() => rerun.mutate(inc.id)} disabled={rerun.isPending}>
              Run diagnosis now
            </button>
          )}
          {rerun.isError && <div className="bad" role="alert">{(rerun.error as Error).message}</div>}
        </div>
      </GlassCard>
    );
  }

  const escalated = g.decision === "escalated";
  const failing = g.checks.filter((c) => !c.passed);
  const sim = inc.simulation;
  const resolved = inc.status === "resolved" || inc.status === "closed";
  const label = d.provider === "llm" ? "LLM" : "Offline rules";
  return (
    <div className="row" style={{ alignItems: "stretch" }} data-testid="diagnosis-page" data-decision={g.decision}>
      <div className="col" style={{ flex: 1.45, minWidth: 0 }}>
        <GlassCard>
          <div className="row between center">
            <span className="sub">Suspected root cause</span>
            <div className="row" style={{ gap: 6 }}>
              <Chip tone="gray">{label}</Chip>
              <Chip tone="amber">Confidence {d.confidence.toFixed(2)}, not calibrated</Chip>
              {d.requires_human_review && <Chip tone="amber">Human review requested</Chip>}
            </div>
          </div>
          <h1 style={{ fontSize: 30, fontWeight: 500, marginTop: 6, marginBottom: 0 }} data-testid="root-cause">{d.root_cause}</h1>
          {inc.prediction && (
            <div className="row" style={{ gap: 6, marginTop: 8 }} data-testid="diagnosis-risk">
              <Chip tone="vio" mono>{inc.prediction.mechanism}</Chip>
              <Chip tone="gray">{`Risk ${inc.prediction.score.toFixed(2)}`}</Chip>
              <CalibrationChip pred={inc.prediction} />
              {intervalText(inc.prediction) && <span className="mono sub">{intervalText(inc.prediction)}</span>}
            </div>
          )}
          <div className="t2" style={{ marginTop: 14, fontSize: 13 }}>Supporting evidence</div>
          <table className="tbl" data-testid="evidence">
            <tbody>
              {(d.supporting_evidence ?? []).map((e) => {
                const at = e.lastIndexOf("|");
                const text = at >= 0 ? e.slice(0, at) : e;
                const src = at >= 0 ? e.slice(at + 1) : "";
                return (
                  <tr key={e}>
                    <td>{text}</td>
                    <td>{src && <Chip tone="vio">{src}</Chip>}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </GlassCard>

        <DenseCard>
          <div className="row between"><span className="t">Similar past incidents</span><span className="sub">Synthetic knowledge base. Supporting evidence, not proof of cause</span></div>
          <div className="row" style={{ marginTop: 10 }} data-testid="similar">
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
          <GraphSketch node={d.affected_node} ctx={inc.graph_context} />
          {(inc.graph_context?.metric_relationships ?? []).length > 0 && (
            <div className="note" style={{ marginTop: 4 }}>
              Plausible relationships: {inc.graph_context!.metric_relationships!.map((r) => `${LABEL[r.cause_metric] ?? r.cause_metric} to ${LABEL[r.effect_metric] ?? r.effect_metric}`).join(", ")}.
            </div>
          )}
        </DenseCard>

        <DenseCard>
          <div className="row between"><span className="t">Output validation</span><Chip tone={d.validation_passed ? "teal" : "amber"}>{d.validation_passed ? "All checks passed" : d.provider === "llm" ? "Check failed, human review requested" : "Check failed, offline diagnosis used"}</Chip></div>
          <table className="tbl" style={{ marginTop: 4 }} data-testid="validation">
            <tbody>
              {(d.validation_notes ?? []).map((n) => {
                const ok = n.startsWith("pass:");
                return (
                  <tr key={n}>
                    <td>{n.replace(/^(pass|fail):\s*/, "")}</td>
                    <td className={ok ? "ok" : "warn"}>{ok ? "✓ Pass" : "✕ Fail"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div className="note" style={{ marginTop: 6 }}>If output is malformed or unsupported, the offline diagnosis is used and human review is requested. The model never executes actions.</div>
        </DenseCard>
      </div>

      <div className="col" style={{ flex: 1, minWidth: 0 }}>
        <DenseCard>
          <div className="row between center"><span className="t">Candidate action</span><Chip tone="amber">Simulated only</Chip></div>
          <div className="mono" style={{ fontSize: 20, marginTop: 8, color: "#c4b5fd" }} data-testid="action">{d.recommended_action}</div>
          <div className="note">{ACTION_LABEL[d.recommended_action] ?? d.recommended_action} · target {d.affected_node} ({inc.slice_id}) · from approved action catalogue</div>
          {d.action_rationale && <div className="note" style={{ marginTop: 4 }}>{d.action_rationale}</div>}
        </DenseCard>

        <DenseCard style={escalated ? { borderColor: "rgba(252,211,77,.4)" } : undefined} data-testid="safety-gate">
          <div className="row between center">
            <span className="t">Safety gate</span>
            {escalated ? <Chip tone="amber">Escalated to human review</Chip> : <Chip tone="teal">Permitted for simulation</Chip>}
          </div>
          {escalated && (
            <div className="note warn" style={{ marginTop: 6 }} data-testid="escalation-reason">
              {g.summary} Failing check: {failing.map((c) => c.name).join(", ") || (g.failed_checks ?? []).join(", ")}. Nothing is simulated.
            </div>
          )}
          <table className="tbl" style={{ marginTop: 4 }}>
            <thead><tr><th>Check</th><th>Value</th><th>Limit</th><th></th></tr></thead>
            <tbody>
              {g.checks.map((c) => (
                <tr key={c.name} data-check={c.name} data-passed={c.passed}>
                  <td title={c.reason}>{c.name}</td>
                  <td className="mono">{fmt(c.value)}</td>
                  <td className="mono">{fmt(c.limit)}</td>
                  <td><Pass ok={c.passed} /></td>
                </tr>
              ))}
            </tbody>
          </table>
          {failing.length > 1 && failing.map((c) => (
            <div className="note warn" key={c.name} style={{ marginTop: 4 }}>{c.name}: {c.reason}</div>
          ))}
        </DenseCard>

        {!escalated && sim && (
          <DenseCard data-testid="outcome">
            <div className="row between center"><span className="t">Estimated outcome</span><Chip tone="amber">Simulated, not a real change</Chip></div>
            <table className="tbl" style={{ marginTop: 4 }}>
              <thead><tr><th>Metric</th><th>Before</th><th>After (est.)</th></tr></thead>
              <tbody>
                {Object.keys(sim.before).map((k) => (
                  <tr key={k}>
                    <td>{LABEL[k] ?? k}</td>
                    <td className="mono bad">{show(k, sim.before[k])}</td>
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
          <div className="note" style={{ marginTop: 4 }}>
            {escalated
              ? `This incident: ${g.summary} A person decides what happens next.`
              : "Example: blast radius 9 exceeds 4. The gate stops, names the check, and recommends human review. Nothing is simulated."}
          </div>
        </DenseCard>

        <div className="row">
          <Link className="btn" to={`/audit?incident=${inc.id}`}>Open audit record</Link>
          <button className="btn2" onClick={() => exportEvidence(inc)}>Export evidence</button>
          {!resolved && (
            <button className="btn2" onClick={() => rerun.mutate(inc.id)} disabled={rerun.isPending}>Re-run diagnosis</button>
          )}
        </div>
        {rerun.isError && <div className="bad" role="alert">{(rerun.error as Error).message}</div>}
      </div>
    </div>
  );
}
