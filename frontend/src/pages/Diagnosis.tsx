import { useMutation, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Diagnosis as DiagnosisRecord, Incident, SafetyResult } from "../api/types";
import { DataState } from "../components/DataState";
import { InfoTip } from "../components/InfoTip";
import { termFor } from "../explain/glossary";
import { LIMITS, explainCheck, explainConfidence, explainDecision, explainDiagnosis, explainInterval, explainRisk } from "../explain/live";
import { useIncidentId } from "../components/Layout";
import { RetrievedGraph, RetrievedLegend, RetrievedReadingGuide } from "../components/RetrievedGraph";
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

const splitEvidence = (e: string) => {
  const at = e.lastIndexOf("|");
  return at >= 0 ? { text: e.slice(0, at), source: e.slice(at + 1) } : { text: e, source: "" };
};

/** A one-line form of a long evidence sentence; the full text the reasoner got stays in the tooltip. */
function shortEvidence(text: string) {
  const incident = /^((?:KB|LAB)-\d+)\S* .*\(similarity ([\d.]+)\): fault (\w+);(?:.*action taken: (\w+))?/.exec(text);
  if (incident) return [incident[1], `similarity ${incident[2]}`, incident[3], incident[4]].filter(Boolean).join(" · ");
  if (text.startsWith("Learned edge ")) return text.replace(/: plausible, not proven causal$/, "");
  if (text.startsWith("Neighbours of ")) {
    const [head, rest = ""] = text.split(": ");
    return `${head}: ${rest.split("; ").map((n) => n.split(" ")[0]).join(", ")}`;
  }
  return text;
}

/** The model's own words, or the deciding rule when the offline rules answered. */
function reasoningText(d: DiagnosisRecord) {
  if (d.reasoning) return d.reasoning;
  const rule = (d.supporting_evidence ?? []).map(splitEvidence).find((x) => x.text.startsWith("Rule: "));
  return rule ? `Offline rules: ${rule.text.slice(6)}.` : "No reasoning text was stored for this diagnosis.";
}

/** The number in a gate limit such as "≥ 0.70", so the popovers quote the configured limit. */
function limitOf(g: SafetyResult | null | undefined, name: string, fallback: number) {
  const c = g?.checks.find((x) => x.name === name);
  const m = /\d+(\.\d+)?/.exec(String(c?.limit ?? ""));
  return m ? Number(m[0]) : fallback;
}
const faultTerm = (f: string | null | undefined) => (f === "packet_loss" ? "fault_packet_loss" : termFor(f, "fault_type"));

function DiagnosisCard({ inc, d }: { inc: Incident; d: DiagnosisRecord }) {
  const llm = d.provider === "llm";
  const g = inc.safety_result;
  // Already returned by the backend for the Intelligence page; used here only to explain the diagnosis.
  const expl = useQuery({ queryKey: ["explanation", inc.id], queryFn: () => api.explanation(inc.id), retry: false, staleTime: 15_000 });
  return (
    <GlassCard data-testid="diagnosis-card">
      <div className="row center" style={{ gap: 6, flexWrap: "wrap" }}>
        <span className="t" style={{ marginRight: 6 }}>Diagnosis<InfoTip term="diagnosis" live={explainDiagnosis(inc, d, expl.data)} /></span>
        <Chip tone={llm ? "teal" : "gray"}>{d.provider_label ?? "Offline rules"}</Chip>
        <InfoTip term={llm ? "llm_reasoner" : "offline_rules"} />
        {d.schema_valid === true && <Chip tone="teal">Schema valid</Chip>}
        {d.schema_valid === false && <Chip tone="amber">Schema invalid</Chip>}
        {d.cached && <Chip tone="gray">Cached reply</Chip>}
      </div>
      <div className="lab" style={{ marginTop: 12 }}>Suspected component</div>
      <div className="mono" style={{ fontSize: 20 }}>{d.affected_node}</div>
      <div className="lab" style={{ marginTop: 10 }}>Probable fault<InfoTip term={faultTerm(d.fault_type ?? inc.fault_type)} /></div>
      <h1 style={{ fontSize: 20, fontWeight: 500, margin: 0 }} data-testid="root-cause">{d.root_cause}</h1>
      {inc.prediction && (
        <div className="row" style={{ gap: 6, marginTop: 8, flexWrap: "wrap" }} data-testid="diagnosis-risk">
          <span><Chip tone="vio" mono>{inc.prediction.mechanism}</Chip><InfoTip term={termFor(inc.prediction.mechanism, "mechanism")} /></span>
          <span><Chip tone="gray">{`Risk ${inc.prediction.score.toFixed(2)}`}</Chip><InfoTip term="risk" live={explainRisk(inc.prediction.score, inc.prediction.node_id, inc.prediction.mechanism)} /></span>
          <CalibrationChip pred={inc.prediction} />
          {intervalText(inc.prediction) && <span className="mono sub">{intervalText(inc.prediction)}<InfoTip term="conformal_interval" live={explainInterval(inc.prediction, limitOf(g, "Uncertainty", LIMITS.width))} /></span>}
        </div>
      )}
      <div className="lab" style={{ marginTop: 12 }}>Reasoning from evidence</div>
      <div className="note" data-testid="reasoning">{reasoningText(d)}</div>
      <div className="row" style={{ gap: 6, marginTop: 10, flexWrap: "wrap" }}>
        <span><Chip tone="gray">{`Confidence ${d.confidence.toFixed(2)}, not calibrated`}</Chip><InfoTip term="confidence" live={explainConfidence(d, limitOf(g, "Confidence", LIMITS.confidence))} /></span>
        <Chip tone="vio" mono>{`Action: ${d.recommended_action}`}</Chip>
        <Chip tone="teal">In approved catalogue</Chip>
        {d.requires_human_review && <Chip tone="amber">Human review requested</Chip>}
      </div>
      <div className="t2" style={{ marginTop: 12, fontSize: 13 }}>Supporting evidence</div>
      <table className="tbl" data-testid="evidence">
        <tbody>
          {(d.supporting_evidence ?? []).map((e) => {
            const x = splitEvidence(e);
            return (
              <tr key={e}>
                <td style={{ overflowWrap: "anywhere" }} title={x.text}>{shortEvidence(x.text)}</td>
                <td>{x.source && <Chip tone="vio">{x.source}</Chip>}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </GlassCard>
  );
}

/** What happens when the model cannot answer; an amber banner when that is what happened here. */
function FallbackCard({ d }: { d: DiagnosisRecord }) {
  const failed = !!d.fallback_reason;
  const invalid = d.schema_valid === false;
  return (
    <DenseCard style={failed ? { borderColor: "rgba(252,211,77,.55)" } : undefined} data-testid="llm-fallback">
      <div className="row between center">
        <span className="t">{failed ? "The LLM failed here" : "If the LLM fails"}</span>
        <Chip tone="gray">Offline rules</Chip>
      </div>
      <div className="note" style={{ marginTop: 4 }}>
        Ollama unreachable, a timeout, or output that fails validation: the deterministic offline rules answer instead, the diagnosis is marked as requiring human review, and the reason is shown.
      </div>
      {failed && (
        <div role="status" style={{ marginTop: 8 }} data-testid="llm-fallback-banner">
          <Chip tone="amber">{invalid ? "LLM output rejected, showing Offline rules" : "LLM unavailable, showing Offline rules"}</Chip>
          <div className="note warn" style={{ marginTop: 6 }}>{d.reasoner_model ?? "Model"}: {d.fallback_reason}</div>
        </div>
      )}
    </DenseCard>
  );
}

/** The top three of what the graph shows; older records only have the knowledge base matches. */
function similarTiles(d: DiagnosisRecord) {
  const found = d.retrieved_context?.incidents ?? [];
  if (found.length)
    return [...found]
      .sort((a, b) => b.similarity - a.similarity)
      .slice(0, 3)
      .map((i) => ({ id: i.id.startsWith("LAB-") ? i.id.slice(0, 7) : i.id, title: i.title, note: `similarity ${i.similarity.toFixed(2)} · ${i.origin === "lab" ? "real lab" : "written"}` }));
  return (d.similar_incidents ?? []).map((m) => ({ id: m.kb_id, title: m.title, note: `${Math.round(m.match * 100)}% match · written` }));
}

function RetrievedCard({ inc, d }: { inc: Incident; d: DiagnosisRecord }) {
  const rag = d.retrieved_context;
  return (
    <GlassCard data-testid="retrieved-context" style={{ flex: 1 }}>
      <div className="row between">
        <span className="t">Retrieved context · GraphRAG<InfoTip term="graphrag" /></span>
        <span className="sub" style={{ textAlign: "right", maxWidth: 220 }}>Similar incidents, symptoms, actions and topology neighbours</span>
      </div>
      {(rag || (inc.graph_context?.neighbours ?? []).length > 0) && (
        <>
          <RetrievedGraph incidentId={inc.id} node={d.affected_node} rag={rag ?? { observed_symptoms: [], incidents: [] } as never} ctx={inc.graph_context} />
          <RetrievedLegend />
        </>
      )}
      {rag && (rag.incidents ?? []).length > 0 ? (
        <div className="sub" style={{ marginTop: 6 }}>
          Searched {rag.graph_incidents} historical incidents (written knowledge base and real lab sessions). A dashed link was reached by graph expansion. Supporting evidence, not proof of cause.
        </div>
      ) : (
        <div className="note" style={{ marginTop: 8 }}>No retrieved context is stored with this diagnosis.</div>
      )}
      <div className="t2" style={{ marginTop: 10, fontSize: 13 }}>Most similar past incidents</div>
      <div className="row" style={{ marginTop: 6, gap: 8 }} data-testid="similar">
        {similarTiles(d).map((x) => (
          <div className="tile f1" key={x.id} style={{ padding: 8, minWidth: 0 }} title={x.title}>
            <div className="mono" style={{ fontSize: 12 }}>{x.id}</div>
            <div className="sub">{x.note}</div>
          </div>
        ))}
      </div>
      {(rag || (inc.graph_context?.neighbours ?? []).length > 0) && <RetrievedReadingGuide />}
    </GlassCard>
  );
}

const USED_TONE: Record<string, string> = { yes: "ok", weak: "warn", no: "sub" };

function EvidenceCard({ d }: { d: DiagnosisRecord }) {
  const items = d.evidence_items ?? [];
  return (
    <DenseCard data-testid="evidence-table" style={{ flex: 1 }}>
      <div className="t">Evidence given to the reasoner<InfoTip term="evidence" /></div>
      {items.length ? (
        <table className="tbl" style={{ marginTop: 4 }}>
          <thead><tr><th>ID</th><th>Evidence</th><th>Used</th></tr></thead>
          <tbody>
            {items.map((x) => (
              <tr key={x.id} data-evidence={x.id} data-kind={x.kind}>
                <td className="mono">{x.id}</td>
                <td style={{ fontSize: 12, overflowWrap: "anywhere" }} title={x.text}>{shortEvidence(x.text)}</td>
                <td className={USED_TONE[x.used ?? "no"]}>{x.used === "yes" ? "Yes" : x.used === "weak" ? "Weak" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <div className="note" style={{ marginTop: 6 }}>No numbered evidence is stored with this diagnosis.</div>
      )}
      <div className="note" style={{ marginTop: 8 }}>
        {items.some((x) => x.kind === "causal") && "Learned edges are plausible, not proven causal. "}All telemetry and incident text is passed as delimited data. A model can only pick an action from the catalogue and can never execute anything. The safety gate below decides.{d.provider === "llm" ? "" : " The offline rules read the metrics, topology and knowledge base, not the learned edges."}
      </div>
    </DenseCard>
  );
}

function ReasonerCards({ d }: { d: DiagnosisRecord }) {
  return (
    <>
      <DenseCard style={{ flex: "1 1 320px", minWidth: 0 }} data-testid="reasoner-io">
        <div className="t">What the reasoner receives and returns</div>
        <div className="note" style={{ marginTop: 4 }}>
          <b>In:</b> abnormal metrics, learned edges, topology neighbourhood and retrieved incidents, each numbered, inside a delimited data block.
          <br />
          <b>Out:</b> JSON with suspected component, probable fault, evidence IDs, action and confidence. It must validate against the diagnosis schema and the action must be in the approved catalogue.
        </div>
      </DenseCard>
      <DenseCard style={{ flex: "1 1 320px", minWidth: 0 }} data-testid="reasoner-chain">
        <div className="t">Reasoner chain</div>
        <div className="row center" style={{ gap: 8, flexWrap: "wrap", marginTop: 8 }}>
          <Chip tone="teal">LLM · local model</Chip>
          <span className="sub">timeout or invalid</span>
          <Chip tone="gray">Offline rules</Chip>
          <span className="sub">low confidence or failed gate</span>
          <Chip tone="amber">Human review</Chip>
        </div>
        <div className="note" style={{ marginTop: 8 }}>
          Replies are cached per incident, and a model works off the detection loop with a fixed time budget, so a slow model never blocks the pipeline.
          {d.latency_s != null && ` This answer took ${d.latency_s.toFixed(1)} s.`}
        </div>
      </DenseCard>
    </>
  );
}

export default function Diagnosis() {
  const { incidentId, select } = useIncidentId();
  const incidents = useLive((s) => s.incidents);
  const link = useLive((s) => s.link);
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
          <Chip tone="gray">{resolved ? "Closed without a diagnosis" : inc.status === "diagnosing" ? "Reasoner is working" : "Diagnosis pending"}</Chip>
          <div className="t2" style={{ textAlign: "center", maxWidth: 520 }}>
            {resolved
              ? `${inc.id} cleared before it was diagnosed.`
              : inc.status === "diagnosing"
                ? `The model is reading the evidence for ${inc.id}. Detection carries on meanwhile; if it fails or takes too long, the offline rules answer.`
                : `${inc.id} was detected at ${inc.node_id}. The root cause is worked out a few seconds after the first alert, once the source is localised.`}
          </div>
          {!resolved && inc.status !== "diagnosing" && (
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
  return (
    <div className="col" data-testid="diagnosis-page" data-decision={g.decision}>
      {link === "disconnected" && <div role="status" className="chip amber" style={{ alignSelf: "flex-start" }}>Reconnecting...</div>}
      <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap" }}>
        <div className="col" style={{ flex: "1 1 330px", minWidth: 0 }}>
          <DiagnosisCard inc={inc} d={d} />
          <FallbackCard d={d} />
        </div>
        <div className="col" style={{ flex: "1.5 1 440px", minWidth: 0 }}>
          <RetrievedCard inc={inc} d={d} />
        </div>
        <div className="col" style={{ flex: "1 1 340px", minWidth: 0 }}>
          <EvidenceCard d={d} />
        </div>
      </div>

      <DenseCard style={escalated ? { borderColor: "rgba(252,211,77,.4)" } : undefined} data-testid="safety-gate">
          <div className="row between center">
            <span className="t">Safety gate<InfoTip term="safety_gate" /></span>
            <span data-testid="gate-decision">
              {escalated ? <Chip tone="amber">Escalated to human review</Chip> : <Chip tone="teal">Permitted for simulation</Chip>}
              <InfoTip term={escalated ? "escalated" : "permitted"} live={explainDecision(g)} />
            </span>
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
                  <td title={c.reason}>{c.name}<InfoTip term={termFor(c.name, "safety_gate")} label={`${c.name} check`} live={explainCheck(c)} /></td>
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

      <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap" }}>
        <DenseCard style={{ flex: "1 1 280px", minWidth: 0 }}>
          <div className="row between center"><span className="t">Candidate action<InfoTip term={termFor(d.recommended_action, "action_catalogue")} /></span><span><Chip tone="amber">Simulated only</Chip><InfoTip term="simulated" /></span></div>
          <div className="mono" style={{ fontSize: 20, marginTop: 8, color: "#c4b5fd" }} data-testid="action">{d.recommended_action}</div>
          <div className="note">{ACTION_LABEL[d.recommended_action] ?? d.recommended_action} · target {d.affected_node} ({inc.slice_id}) · from approved action catalogue</div>
          {d.action_rationale && <div className="note" style={{ marginTop: 4 }}>{d.action_rationale}</div>}
        </DenseCard>

        {!escalated && sim && (
          <DenseCard style={{ flex: "1.2 1 320px", minWidth: 0 }} data-testid="outcome">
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

        <DenseCard style={{ flex: "1 1 260px", minWidth: 0, borderColor: "rgba(252,211,77,.4)" }}>
          <div className="t">If a check fails</div>
          <div className="note" style={{ marginTop: 4 }}>
            {escalated
              ? `This incident: ${g.summary} A person decides what happens next.`
              : "Example: blast radius 9 exceeds 4. The gate stops, names the check, and recommends human review. Nothing is simulated."}
          </div>
        </DenseCard>
      </div>

      <div className="row" style={{ alignItems: "stretch", flexWrap: "wrap" }}>
        <DenseCard style={{ flex: "1 1 320px", minWidth: 0 }}>
          <div className="row between"><span className="t">Output validation<InfoTip term="output_validation" /></span><Chip tone={d.validation_passed ? "teal" : "amber"}>{d.validation_passed ? "All checks passed" : d.provider === "llm" ? "Check failed, human review requested" : "Check failed, offline diagnosis used"}</Chip></div>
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

      <div className="row" style={{ flexWrap: "wrap" }}>
        <Link className="btn" to={`/audit?incident=${inc.id}`}>Open audit record</Link>
        <button className="btn2" onClick={() => exportEvidence(inc)}>Export evidence</button>
        {!resolved && (
          <button className="btn2" onClick={() => rerun.mutate(inc.id)} disabled={rerun.isPending}>Re-run diagnosis</button>
        )}
      </div>

      <details data-testid="how-produced">
        <summary className="t" style={{ cursor: "pointer" }}>How this diagnosis was produced</summary>
        <div className="row" style={{ flexWrap: "wrap", marginTop: 10 }}>
          <ReasonerCards d={d} />
        </div>
      </details>
      {rerun.isError && <div className="bad" role="alert">{(rerun.error as Error).message}</div>}
    </div>
  );
}
