import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, type DataStatus } from "../components/DataState";
import { ReasonerAblation, type ReasonerReport } from "../components/ReasonerBenchmark";
import { DenseCard } from "../components/ui";

interface Variant {
  n: number;
  cause_correct: number;
  node_correct: number;
  fault_type_correct: number;
  mean_confidence: number | null;
  permitted: number;
  escalated: number;
}
interface Pair {
  with: Variant;
  without: Variant;
  verdict: string;
}
interface ScorerSide {
  f1: number;
  roc_auc?: number;
  fpr?: number;
  fault_to_alert_median_s?: number;
}
interface Gate {
  safety_cases: {
    total: number;
    violating: number;
    valid: number;
    unsafe_allowed_without_gate: number;
    unsafe_blocked_with_gate: number;
    valid_blocked_with_gate: number;
  };
  demo_b_style: {
    scenarios: number;
    diagnosed: number;
    unsafe_allowed_without_gate: number;
    blocked_by_blast_radius: number;
    permitted_with_gate: number;
    escalated_with_gate: number;
  };
  note: string;
}
interface Ablations {
  generated_at: string;
  scorer: { temporal_gru: ScorerSide; heuristic: ScorerSide; threshold: ScorerSide; verdict: string; seeds: number[] };
  topology_context: Pair;
  retrieved_incidents: Pair;
  diagnosis_cases: { n: number; seeds: string };
  safety_gate: Gate;
}

function Bar({ label, value, hot }: { label: string; value: number; hot?: boolean }) {
  return (
    <div className="row center" style={{ gap: 12, margin: "8px 0" }}>
      <span style={{ width: 150 }}>{label}</span>
      <div style={{ flex: 1, height: 22, background: "rgba(255,255,255,.05)", borderRadius: 8 }}>
        <div
          style={{
            width: `${Math.max(0, Math.min(1, value)) * 100}%`,
            height: "100%",
            borderRadius: 8,
            background: hot ? "var(--violet, #8b5cf6)" : "rgba(160,150,220,.45)",
          }}
        />
      </div>
      <span className="mono" style={{ width: 52 }}>{value.toFixed(3)}</span>
    </div>
  );
}

function PairTable({ title, p, testid, extra }: { title: string; p: Pair; testid: string; extra: string }) {
  const rows: [string, string, string][] = [
    ["Correct cause and node", `${p.with.cause_correct}/${p.with.n}`, `${p.without.cause_correct}/${p.without.n}`],
    ["Correct fault type", `${p.with.fault_type_correct}/${p.with.n}`, `${p.without.fault_type_correct}/${p.without.n}`],
    ["Correct node", `${p.with.node_correct}/${p.with.n}`, `${p.without.node_correct}/${p.without.n}`],
    ["Mean confidence", p.with.mean_confidence?.toFixed(2) ?? "n/a", p.without.mean_confidence?.toFixed(2) ?? "n/a"],
    ["Permitted by the safety gate", `${p.with.permitted}/${p.with.n}`, `${p.without.permitted}/${p.without.n}`],
  ];
  return (
    <DenseCard className="f1" data-testid={testid}>
      <span className="t">{title}</span>
      <table className="tbl" style={{ marginTop: 6 }}>
        <thead><tr><th>Measure</th><th>With</th><th>Without</th></tr></thead>
        <tbody>
          {rows.map(([a, b, c]) => (
            <tr key={a}><td>{a}</td><td className="mono">{b}</td><td className="mono">{c}</td></tr>
          ))}
        </tbody>
      </table>
      <div className="note" style={{ marginTop: 6 }} data-testid={`${testid}-verdict`}>{p.verdict}</div>
      <div className="note" style={{ marginTop: 4 }}>{extra}</div>
    </DenseCard>
  );
}

export function AblationsTab() {
  const q = useQuery({ queryKey: ["ablations"], queryFn: api.ablations });
  const status: DataStatus = q.isPending ? "loading" : q.isError ? "error" : !q.data?.available ? "empty" : "ready";
  const a = (q.data?.data ?? {}) as unknown as Partial<Ablations>;
  const g = a.safety_gate;
  const bench = useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks });
  const llm = (bench.data?.diagnosis_llm ?? null) as unknown as ReasonerReport | null;
  return (
    <DataState
      status={status}
      emptyText={q.data?.note || "Ablations have not been run."}
      errorText="Ablation results could not be loaded. Check that the backend is running, then retry."
      onRetry={() => void q.refetch()}
      minHeight={200}
    >
      {a.scorer && (
        <DenseCard data-testid="ablation-scorer">
          <div className="row between center">
            <span className="t">Ablation: detection F1, scorer</span>
            <span className="sub">Held-out scenarios, seeds {a.scorer.seeds.join(", ")}</span>
          </div>
          <Bar label="Threshold baseline" value={a.scorer.threshold.f1} />
          <Bar label="Heuristic scorer" value={a.scorer.heuristic.f1} />
          <Bar label="Temporal GRU" value={a.scorer.temporal_gru.f1} hot />
          <div className="note">{a.scorer.verdict}</div>
        </DenseCard>
      )}
      {a.topology_context && a.retrieved_incidents && (
        <div className="row" style={{ marginTop: 12, alignItems: "flex-start" }}>
          <PairTable
            title="Diagnosis with and without topology context"
            p={a.topology_context}
            testid="ablation-topology"
            extra="Without topology the incident is diagnosed on the node that first alerted: no localisation, no neighbours."
          />
          <PairTable
            title="Diagnosis with and without retrieved similar incidents"
            p={a.retrieved_incidents}
            testid="ablation-retrieval"
            extra="Without retrieval the knowledge base is never consulted. Confidence includes a retrieval term, so it drops mechanically."
          />
        </div>
      )}
      {llm ? <ReasonerAblation report={llm} /> : <div className="note" style={{ marginTop: 12 }}>The LLM evidence ablation has not been run (scripts/run_diag_benchmark.py).</div>}
      {g && (
        <DenseCard style={{ marginTop: 12 }} data-testid="ablation-gate">
          <span className="t">Recommendations with and without the safety gate</span>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            <div className="tile f1">
              <div className="sub">Unsafe cases that would pass without the gate</div>
              <div className="big mono">{g.safety_cases.unsafe_allowed_without_gate} of {g.safety_cases.violating}</div>
              <div className="note">With the gate: {g.safety_cases.violating - g.safety_cases.unsafe_blocked_with_gate} pass</div>
            </div>
            <div className="tile f1">
              <div className="sub">Demo B style incidents that would execute without the gate</div>
              <div className="big mono">{g.demo_b_style.unsafe_allowed_without_gate} of {g.demo_b_style.diagnosed}</div>
              <div className="note">
                With the gate: {g.demo_b_style.escalated_with_gate} escalated, {g.demo_b_style.permitted_with_gate} permitted
              </div>
            </div>
            <div className="tile f1">
              <div className="sub">Valid cases the gate wrongly blocked</div>
              <div className="big mono">{g.safety_cases.valid_blocked_with_gate} of {g.safety_cases.valid}</div>
              <div className="note">Cost of the gate on the benchmark</div>
            </div>
          </div>
          <div className="note" style={{ marginTop: 6 }}>{g.note}</div>
          <div className="note" style={{ marginTop: 4 }}>
            Generated {a.generated_at}. Diagnosis ablations use {a.diagnosis_cases?.n} held-out incidents (seeds {a.diagnosis_cases?.seeds}).
          </div>
        </DenseCard>
      )}
    </DataState>
  );
}
