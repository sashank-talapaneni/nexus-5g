import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, type DataStatus } from "../components/DataState";
import { Chip, DenseCard, Pass } from "../components/ui";

/** The eight headline pass marks (DECISIONS.md Part 4). Each is matched to a measured row by its metric prefix. */
const KPIS: [string, string][] = [
  ["Detection F1", "F1, temporal GRU"],
  ["Localisation top-1", "Top-1 source node"],
  ["Interval coverage", "Empirical coverage"],
  ["Diagnosis accuracy", "Correct cause"],
  ["Safety cases correct", "Boundary cases"],
  ["Forecast vs persistence", "MAE vs persistence"],
  ["Time to alert", "Fault injection to alert"],
  ["Incident to audit", "Injection to audit"],
];

const FAULT_LABEL: Record<string, string> = {
  congestion: "Congestion",
  cpu_overload: "CPU overload",
  packet_loss: "Packet loss",
  vnf_degradation: "VNF degradation",
  latency_spike: "Latency spike",
};

interface SafetyCase {
  id: string;
  description: string;
  actual_failed: string[];
  correct: boolean;
}
interface SafetyBench {
  cases: SafetyCase[];
  per_constraint: Record<string, { cases: number; detected: number }>;
  valid_cases: number;
  valid_cases_accepted: number;
  correct: number;
  total: number;
}
interface DiagBench {
  n: number;
  cause_accuracy: number;
  rubric_pass_rate: number;
  by_fault: Record<string, { n: number; cause: number; passed: number }>;
}
interface AblationRow {
  label: string;
  value: string;
  note?: string;
}

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;

function StatusChip({ status }: { status: string }) {
  if (status === "pass") return <Chip tone="teal">Pass</Chip>;
  if (status === "fail") return <Chip tone="rose">Fail</Chip>;
  return <Chip tone="gray">Not measured</Chip>;
}

export function Offline() {
  const q = useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks });
  const r = q.data;
  const targets = r?.targets ?? [];
  const find = (prefix: string) => targets.find((t) => t.metric.startsWith(prefix));
  const safety = (r?.safety ?? {}) as unknown as Partial<SafetyBench>;
  const diag = (r?.diagnosis ?? {}) as unknown as Partial<DiagBench>;
  const ablations = (r?.ablations ?? {}) as unknown as Record<string, AblationRow[]>;
  const status: DataStatus = q.isPending ? "loading" : q.isError ? "error" : "ready";
  return (
    <DataState
      status={status}
      errorText="Benchmark results could not be loaded. Check that the backend is running, then retry."
      onRetry={() => void q.refetch()}
      minHeight={200}
    >
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4,minmax(0,1fr))", gap: 12 }} data-testid="benchmark-cards">
        {KPIS.map(([label, prefix]) => {
          const t = find(prefix);
          return (
            <DenseCard key={label}>
              <div className="sub">{label}</div>
              <div className="row between" style={{ alignItems: "baseline" }}>
                <span className="big mono" style={{ fontSize: 22 }}>
                  {t && t.status !== "not_measured" ? t.value.split(" (")[0] : "n/a"}
                </span>
                {t ? <StatusChip status={t.status} /> : <Chip tone="gray">Not measured</Chip>}
              </div>
              <div className="note" style={{ marginTop: 6 }}>Target {t?.target ?? "see Part 4"}</div>
            </DenseCard>
          );
        })}
      </div>
      {!r?.available && <div className="note" style={{ marginTop: 8 }}>{r?.note ?? "No benchmark has been run."}</div>}
      {r?.available && (
        <>
          <div className="note" style={{ marginTop: 8 }}>
            Measured on held-out simulator scenarios only (generated {r.generated_at}). These do not show performance on a real
            network, and simulated remediation outcomes are not part of these numbers.
          </div>
          <DenseCard style={{ marginTop: 12 }}>
            <div className="t">All pass marks</div>
            <table className="tbl" style={{ marginTop: 6 }} data-testid="targets-table">
              <thead>
                <tr><th>Area</th><th>Metric</th><th>Measured</th><th>Target</th><th></th></tr>
              </thead>
              <tbody>
                {targets.map((t) => (
                  <tr key={t.metric} data-status={t.status}>
                    <td>{t.area}</td>
                    <td title={t.evidence}>
                      {t.metric}
                      {t.note && <div className="sub">{t.note}</div>}
                    </td>
                    <td className="mono">{t.value}</td>
                    <td className="mono">{t.target}</td>
                    <td><StatusChip status={t.status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </DenseCard>
          <div className="row" style={{ marginTop: 12, alignItems: "flex-start" }}>
            <DenseCard className="f1" data-testid="safety-benchmark">
              <div className="t">Safety gate benchmark</div>
              <div className="sub">
                {safety.correct}/{safety.total} cases correct, {safety.valid_cases_accepted}/{safety.valid_cases} valid cases accepted
              </div>
              <table className="tbl" style={{ marginTop: 6 }}>
                <thead>
                  <tr><th>Constraint</th><th>Violating cases</th><th>Rejected for that reason</th></tr>
                </thead>
                <tbody>
                  {Object.entries(safety.per_constraint ?? {}).map(([k, v]) => (
                    <tr key={k}>
                      <td>{k}</td>
                      <td className="mono">{v.cases}</td>
                      <td className="mono">{v.detected}/{v.cases}</td>
                    </tr>
                  ))}
                  <tr>
                    <td>Valid low-risk cases</td>
                    <td className="mono">{safety.valid_cases}</td>
                    <td className="mono">{safety.valid_cases_accepted}/{safety.valid_cases} accepted</td>
                  </tr>
                </tbody>
              </table>
              <details style={{ marginTop: 6 }}>
                <summary className="sub">Show every case</summary>
                <table className="tbl">
                  <thead>
                    <tr><th>Case</th><th>Description</th><th>Gate said</th><th></th></tr>
                  </thead>
                  <tbody>
                    {(safety.cases ?? []).map((c) => (
                      <tr key={c.id}>
                        <td className="mono">{c.id}</td>
                        <td>{c.description}</td>
                        <td className="mono">{c.actual_failed.length ? `fail: ${c.actual_failed.join(", ")}` : "permitted"}</td>
                        <td><Pass ok={c.correct} /></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            </DenseCard>
            <DenseCard className="f1" data-testid="diagnosis-benchmark">
              <div className="t">Diagnosis benchmark, offline rules</div>
              <div className="sub">
                {diag.n} held-out incidents; rubric: correct cause, relevant measurement cited, allowed action
              </div>
              <table className="tbl" style={{ marginTop: 6 }}>
                <thead>
                  <tr><th>Fault</th><th>Incidents</th><th>Correct cause</th><th>Full rubric</th></tr>
                </thead>
                <tbody>
                  {Object.entries(diag.by_fault ?? {}).map(([k, v]) => (
                    <tr key={k}>
                      <td>{FAULT_LABEL[k] ?? k}</td>
                      <td className="mono">{v.n}</td>
                      <td className="mono">{v.cause}/{v.n}</td>
                      <td className="mono">{v.passed}/{v.n}</td>
                    </tr>
                  ))}
                  {diag.cause_accuracy != null && (
                    <tr>
                      <td>All</td>
                      <td className="mono">{diag.n}</td>
                      <td className="mono">{pct(diag.cause_accuracy)}</td>
                      <td className="mono">{pct(diag.rubric_pass_rate ?? 0)}</td>
                    </tr>
                  )}
                </tbody>
              </table>
              <div className="note" style={{ marginTop: 6 }}>
                Confidence is never part of the score. A hosted LLM would be benchmarked separately.
              </div>
            </DenseCard>
          </div>
          <DenseCard style={{ marginTop: 12 }} data-testid="ablations">
            <div className="t">Ablations</div>
            {Object.keys(ablations).length === 0 ? (
              <p className="note" style={{ marginTop: 8 }}>Ablations have not been run.</p>
            ) : (
              Object.entries(ablations).map(([name, rows]) => (
                <div key={name} style={{ marginTop: 8 }}>
                  <div className="sub">{name}</div>
                  <table className="tbl">
                    <tbody>
                      {rows.map((a) => (
                        <tr key={a.label}>
                          <td>{a.label}</td>
                          <td className="mono">{a.value}</td>
                          <td className="sub">{a.note}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ))
            )}
          </DenseCard>
        </>
      )}
    </DataState>
  );
}
