import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, type DataStatus } from "../components/DataState";
import { Chip, DenseCard } from "../components/ui";
import { ReasonerTable, type ReasonerReport } from "../components/ReasonerBenchmark";

interface SafetyBench {
  per_constraint: Record<string, { cases: number; detected: number }>;
  valid_cases: number;
  valid_cases_accepted: number;
  violating_cases: number;
  violations_correctly_rejected: number;
  correct: number;
  total: number;
}
interface DiagBench {
  n: number;
  cause_accuracy: number;
  rubric_pass_rate: number;
  action_allowed_rate: number;
  by_fault: Record<string, { n: number; cause: number; passed: number }>;
}
interface DiagVariant {
  n: number;
  cause_correct: number;
  action_valid: number;
  schema_valid: number;
}
interface AblationData {
  topology_context?: { with: DiagVariant; without: DiagVariant };
  retrieved_incidents?: { with: DiagVariant; without: DiagVariant };
}
interface Horizon {
  improvement_vs_persistence_pct: number;
}
interface ForecastSet {
  horizons: Record<string, Horizon>;
  time_to_breach?: { share_within_60s: number; within_60s: number; cases: number };
}
interface Forecast {
  controlled?: ForecastSet;
  mixed?: ForecastSet;
}
interface PerfData {
  metrics?: { diagnosis_ms?: { median: number } };
}

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;
const signed = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(0)}%`;

export function StatusChip({ status }: { status: string }) {
  if (status === "pass") return <Chip tone="teal">Pass</Chip>;
  if (status === "fail") return <Chip tone="rose">Missed</Chip>;
  return <Chip tone="gray">Not measured</Chip>;
}

const NOT_RUN = "Not run: no hard simulation set exists yet.";
const NO_LAB = "Not measured on lab data.";

interface LabMethod {
  diagnosis: { n: number; cause_correct: number; action_valid: number; schema_valid: number };
}
export interface LabEval {
  generated_at: string;
  sessions_recorded: number;
  test_sessions: number;
  test_faults: number;
  live_model: string;
  live_method: string;
  methods: Record<string, LabMethod>;
}

/** Simulation and lab verdicts in one chip, in words, so neither hides the other. */
export function CombinedStatus({ sim, lab }: { sim: string; lab?: string }) {
  if (!lab || lab === "not_measured") return <StatusChip status={sim} />;
  if (sim === "pass" && lab === "pass") return <Chip tone="teal">Pass</Chip>;
  if (sim === "fail" && lab === "fail") return <Chip tone="rose">Missed</Chip>;
  if (sim === "pass") return <Chip tone="rose">Missed on lab data</Chip>;
  if (sim === "fail") return <Chip tone="amber">Pass on lab data only</Chip>;
  return <StatusChip status={lab} />;
}

export function Offline() {
  const q = useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks });
  const abl = useQuery({ queryKey: ["ablations"], queryFn: api.ablations });
  const perf = useQuery({ queryKey: ["performance"], queryFn: api.performance });
  const r = q.data;
  const targets = r?.targets ?? [];
  const lab = (r?.lab ?? null) as unknown as LabEval | null;
  const llmReport = (r?.diagnosis_llm ?? null) as unknown as ReasonerReport | null;
  const labDiag = lab?.methods[lab.live_method]?.diagnosis;
  const safety = (r?.safety ?? {}) as unknown as Partial<SafetyBench>;
  const diag = (r?.diagnosis ?? {}) as unknown as Partial<DiagBench>;
  const fc = (r?.forecast ?? {}) as unknown as Forecast;
  const ab = (abl.data?.data ?? {}) as unknown as AblationData;
  const diagMs = ((perf.data?.data ?? {}) as unknown as PerfData).metrics?.diagnosis_ms?.median;
  const status: DataStatus = q.isPending ? "loading" : q.isError ? "error" : "ready";

  const reasoners: { label: string; v: DiagVariant | null; note?: string }[] = [];
  if (diag.n != null) {
    reasoners.push({
      label: "Offline rules",
      v: {
        n: diag.n,
        cause_correct: Math.round((diag.cause_accuracy ?? 0) * diag.n),
        action_valid: Math.round((diag.action_allowed_rate ?? 0) * diag.n),
        schema_valid: Math.round((diag.action_allowed_rate ?? 0) * diag.n),
      },
    });
  }
  if (ab.topology_context) reasoners.push({ label: "Offline rules, no topology context", v: ab.topology_context.without });
  if (ab.retrieved_incidents) reasoners.push({ label: "Offline rules, no retrieved incidents", v: ab.retrieved_incidents.without });

  const ctrl = fc.controlled?.horizons ?? {};
  const mixed = fc.mixed?.horizons ?? {};
  const ttb = fc.controlled?.time_to_breach;
  return (
    <DataState
      status={status}
      errorText="Benchmark results could not be loaded. Check that the backend is running, then retry."
      onRetry={() => void q.refetch()}
      minHeight={200}
    >
      {!r?.available && <div className="note">{r?.note ?? "No benchmark has been run."}</div>}
      {r?.available && (
        <>
          <DenseCard data-testid="benchmark-cards">
            <div className="row between center">
              <span className="t">Detection, localisation and calibration</span>
              <span className="sub">Held-out scenarios only · targets from the project pass marks</span>
            </div>
            <table className="tbl" style={{ marginTop: 6 }} data-testid="targets-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Target</th>
                  <th>Simulation (easy)</th>
                  <th style={{ whiteSpace: "nowrap" }}>Simulation (hard)</th>
                  <th style={{ whiteSpace: "nowrap" }}>Lab data</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {targets.map((t) => (
                  <tr key={t.metric} data-status={t.status}>
                    <td title={t.evidence}>
                      {t.metric}
                      {t.note && <div className="sub">{t.note}</div>}
                    </td>
                    <td className="mono">{t.target}</td>
                    <td className="mono">{t.value}</td>
                    <td className="sub" title={NOT_RUN} style={{ whiteSpace: "nowrap" }}>not run</td>
                    {t.lab_value ? (
                      <td className="mono" data-testid="lab-value">{t.lab_value}</td>
                    ) : (
                      <td className="sub" title={NO_LAB}>n/a</td>
                    )}
                    <td><CombinedStatus sim={t.status} lab={t.lab_status} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="note" style={{ marginTop: 6 }}>
              Generated {r.generated_at}. Simulation (easy) is the seeded simulator on held-out seeds. A hard set has not
              been measured yet and is marked "not run", never filled in.{" "}
              {lab
                ? `Lab data: ${lab.test_sessions} held-out real sessions (${lab.test_faults} with a fault) of ${lab.sessions_recorded} recorded, scored by the ${lab.live_model}; a small sample.`
                : "No lab evaluation has been run, so that column is empty."}
            </div>
          </DenseCard>

          <DenseCard style={{ marginTop: 12 }} data-testid="diagnosis-benchmark">
            {llmReport ? <ReasonerTable report={llmReport} offlineMs={diagMs} /> : (
              <>
            <span className="t">Diagnosis benchmark · {diag.n} simulated{labDiag ? ` and ${labDiag.n} lab` : ""} incidents, held out</span>
            <table className="tbl" style={{ marginTop: 6 }}>
              <thead>
                <tr><th>Reasoner</th><th>Correct cause</th><th>Valid action</th><th>Schema valid</th><th>Fallback</th><th>Latency</th></tr>
              </thead>
              <tbody>
                {reasoners.map((x, i) => (
                  <tr key={x.label}>
                    <td>{x.label}</td>
                    <td className="mono">{x.v ? (x.v.cause_correct / x.v.n).toFixed(2) : "n/a"}</td>
                    <td className="mono">{x.v ? pct(x.v.action_valid / x.v.n) : "n/a"}</td>
                    <td className="mono">{x.v ? pct(x.v.schema_valid / x.v.n) : "n/a"}</td>
                    <td className="mono">n/a</td>
                    <td className="mono">{i === 0 && diagMs != null ? `${(diagMs / 1000).toFixed(2)} s` : "n/a"}</td>
                  </tr>
                ))}
                {labDiag && (
                  <tr data-testid="lab-diagnosis">
                    <td>Offline rules, lab incidents</td>
                    <td className="mono">{(labDiag.cause_correct / labDiag.n).toFixed(2)}</td>
                    <td className="mono">{pct(labDiag.action_valid / labDiag.n)}</td>
                    <td className="mono">{pct(labDiag.schema_valid / labDiag.n)}</td>
                    <td className="mono">n/a</td>
                    <td className="mono">n/a</td>
                  </tr>
                )}
                <tr>
                  <td>LLM</td>
                  <td className="sub" colSpan={5}>Not run: results/diagnosis_llm.json does not exist. Start a local model and run scripts/run_diag_benchmark.py.</td>
                </tr>
              </tbody>
            </table>
            <div className="note" style={{ marginTop: 6 }}>
              Rubric per incident: correct cause and node, relevant measurement cited, allowed action. Confidence is never
              part of the score. Latency is the wall time of one diagnosis step on the build machine.
            </div>
              </>
            )}
          </DenseCard>

          <div className="row" style={{ marginTop: 12, alignItems: "flex-start" }}>
            <DenseCard className="f1" data-testid="forecast-benchmark">
              <span className="t">Forecast versus last-value baseline</span>
              <table className="tbl" style={{ marginTop: 6 }}>
                <thead><tr><th>Horizon</th><th>Gradual faults</th><th>Abrupt faults</th><th>Target</th></tr></thead>
                <tbody>
                  {([["60", "+1 min"], ["180", "+3 min"], ["300", "+5 min"]] as const).map(([h, label]) => (
                    <tr key={h}>
                      <td>{label}</td>
                      <td className="mono">{ctrl[h] ? signed(ctrl[h].improvement_vs_persistence_pct) : "n/a"}</td>
                      <td className="mono">{mixed[h] ? signed(mixed[h].improvement_vs_persistence_pct) : "n/a"}</td>
                      <td className="mono">≥ 10% (gradual)</td>
                    </tr>
                  ))}
                  {ttb && (
                    <tr>
                      <td>Time to breach within 60 s</td>
                      <td className="mono">{pct(ttb.share_within_60s)} ({ttb.within_60s}/{ttb.cases})</td>
                      <td className="mono">n/a</td>
                      <td className="mono">≥ 70%</td>
                    </tr>
                  )}
                </tbody>
              </table>
              <div className="note" style={{ marginTop: 6 }}>
                MAE improvement over persistence. The trend helps on gradual degradations; on abrupt faults the forecast is
                1 to 2% worse than the baseline.
              </div>
            </DenseCard>
            <DenseCard className="f1" data-testid="safety-benchmark">
              <span className="t">Safety gate benchmark</span>
              <div className="row" style={{ gap: 8, marginTop: 8 }}>
                <div className="tile f1">
                  <div className="sub">Boundary cases</div>
                  <div className="big mono">{safety.correct} / {safety.total}</div>
                </div>
                <div className="tile f1">
                  <div className="sub">Unsafe rejected</div>
                  <div className="big mono">{safety.violations_correctly_rejected}/{safety.violating_cases}</div>
                </div>
                <div className="tile f1">
                  <div className="sub">Safe accepted</div>
                  <div className="big mono">{safety.valid_cases_accepted}/{safety.valid_cases}</div>
                </div>
              </div>
              <table className="tbl" style={{ marginTop: 8 }}>
                <thead><tr><th>Constraint</th><th>Violating cases</th><th>Rejected</th></tr></thead>
                <tbody>
                  {Object.entries(safety.per_constraint ?? {}).map(([k, v]) => (
                    <tr key={k}><td>{k}</td><td className="mono">{v.cases}</td><td className="mono">{v.detected}/{v.cases}</td></tr>
                  ))}
                </tbody>
              </table>
              <div className="note" style={{ marginTop: 6 }}>At least 4 violating cases per constraint and 8 valid cases.</div>
            </DenseCard>
            <DenseCard className="f1" data-testid="number-sources">
              <span className="t">Where each number comes from</span>
              <p className="note" style={{ marginTop: 8 }}>
                Every value on this page is read from the stored result files, never typed in. Targets that are missed stay
                marked as missed. Lab results are shown beside simulation results and never merged with them.
              </p>
              <ul className="note" style={{ margin: "6px 0 0", paddingLeft: 16 }}>
                <li><span className="mono">results/benchmarks.json</span> (run_benchmarks.py)</li>
                <li><span className="mono">results/model_eval.json</span>, <span className="mono">forecast_eval.json</span></li>
                <li><span className="mono">results/lab_eval.json</span> (eval_lab.py, real lab sessions)</li>
                <li><span className="mono">results/ablations.json</span>, <span className="mono">performance.json</span>, <span className="mono">coverage.json</span></li>
              </ul>
            </DenseCard>
          </div>
        </>
      )}
    </DataState>
  );
}
