import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, type DataStatus } from "../components/DataState";
import { DetectionCompare, type DetectionCompareProps } from "../components/DetectionCompare";
import { ForecastSetsTable, type ForecastEval } from "../components/ForecastSets";
import { Chip, DenseCard } from "../components/ui";
import { InfoTip } from "../components/InfoTip";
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
interface PerfData {
  metrics?: { diagnosis_ms?: { median: number } };
}

const pct = (v: number) => `${(v * 100).toFixed(0)}%`;

export function StatusChip({ status }: { status: string }) {
  if (status === "pass") return <Chip tone="teal">Pass</Chip>;
  if (status === "fail") return <Chip tone="rose">Missed</Chip>;
  return <Chip tone="gray">Not measured</Chip>;
}

const NO_HARD = "Not measured on the hard set.";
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

/** The easy, hard and lab verdicts in one chip, in words, so none of them hides another. */
export function CombinedStatus({ sim, hard, lab, label }: { sim: string; hard?: string; lab?: string; label?: string | null }) {
  if (label) {
    const text = lab === "fail" ? `${label}, missed on lab data` : label;
    return <Chip tone={text.startsWith("Missed") ? "rose" : "amber"}>{text}</Chip>;
  }
  const sets = [
    { name: "the easy set", status: sim },
    { name: "hard set", status: hard },
    { name: "lab data", status: lab },
  ].filter((x) => x.status === "pass" || x.status === "fail");
  const passed = sets.filter((x) => x.status === "pass").map((x) => x.name);
  const failed = sets.filter((x) => x.status === "fail").map((x) => x.name);
  if (sets.length === 0) return <StatusChip status="not_measured" />;
  if (failed.length === 0) return <Chip tone="teal">Pass</Chip>;
  if (passed.length === 0) return <Chip tone="rose">Missed</Chip>;
  const join = (names: string[]) =>
    names.length === 2 && names[0] === "hard set" ? "hard and lab sets" : names.join(" and ");
  if (sim === "pass") return <Chip tone="rose">Missed on {join(failed)}</Chip>;
  const only = sim === "fail" && failed.length === 1 && passed.length === 2 ? "" : " only";
  return <Chip tone="amber">Pass on {join(passed)}{only}</Chip>;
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
  const fc = (r?.forecast ?? {}) as unknown as ForecastEval;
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

  const noted = targets.filter((t) => t.note);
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
              <span className="t">Detection, localisation and calibration<InfoTip term="benchmark" /></span>
              <span className="sub">Held-out scenarios only · targets from the project pass marks</span>
            </div>
            <table className="tbl" style={{ marginTop: 6 }} data-testid="targets-table">
              <thead>
                <tr>
                  <th>Metric</th>
                  <th>Target</th>
                  <th>Simulation (easy)</th>
                  <th>Simulation (hard)</th>
                  <th>Lab data</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {targets.map((t) => (
                  <tr key={t.metric} data-status={t.status}>
                    <td title={t.evidence}>{t.metric}</td>
                    <td className="mono">{t.target}</td>
                    <td className="mono">{t.value}</td>
                    {t.hard_value ? (
                      <td className="mono" data-testid="hard-value">{t.hard_value}</td>
                    ) : (
                      <td className="sub" title={NO_HARD}>n/a</td>
                    )}
                    {t.lab_value ? (
                      <td className="mono" data-testid="lab-value">{t.lab_value}</td>
                    ) : (
                      <td className="sub" title={NO_LAB}>n/a</td>
                    )}
                    <td>
                      <CombinedStatus sim={t.status} hard={t.hard_status} lab={t.lab_status} label={t.status_label} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {noted.length > 0 && (
              <ul className="note" style={{ margin: "8px 0 0", paddingLeft: 16 }} data-testid="target-notes">
                {noted.map((t) => (
                  <li key={t.metric}>
                    <b>{t.metric}:</b> {t.note}
                  </li>
                ))}
              </ul>
            )}
            <div className="note" style={{ marginTop: 6 }}>
              Generated {r.generated_at}. Simulation (easy) is the seeded simulator on held-out seeds. Simulation (hard)
              adds more noise, missing data, drift, slow onsets and overlapping faults, on its own held-out seeds. n/a means
              not measured, never filled in.{" "}
              {lab
                ? `Lab data: ${lab.test_sessions} held-out real sessions (${lab.test_faults} with a fault) of ${lab.sessions_recorded} recorded, scored by the ${lab.live_model}; a small sample.`
                : "No lab evaluation has been run, so that column is empty."}
            </div>
          </DenseCard>

          <DenseCard style={{ marginTop: 12 }} data-testid="detection-compare-card">
            <div className="row between center">
              <span className="t">Detection versus the threshold baseline<InfoTip term="threshold_baseline" /></span>
              <span className="sub">Per tick, held-out sets · precision, recall, F1, ROC-AUC</span>
            </div>
            <DetectionCompare
              detection={r.detection ?? {}}
              labMethods={(lab?.methods ?? null) as DetectionCompareProps["labMethods"]}
              labLiveMethod={lab?.live_method ?? null}
            />
            <div className="note" style={{ marginTop: 6 }}>
              The threshold baseline flags a tick when the latest reading crosses a static limit (CPU, memory, PRB, loss,
              the slice latency SLA, a throughput floor). False positives are the share of
              healthy ticks flagged. Lab rows come from {lab ? `${lab.test_sessions} real sessions, a small sample` : "no lab run"}.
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

          <div className="row" style={{ marginTop: 12, alignItems: "flex-start", flexWrap: "wrap" }}>
            <DenseCard style={{ flex: "1.6 1 460px" }} data-testid="forecast-benchmark">
              <span className="t">Forecast versus last-value baseline<InfoTip term="forecast" /></span>
              <ForecastSetsTable forecast={fc} />
            </DenseCard>
            <DenseCard style={{ flex: "1 1 350px" }} data-testid="safety-benchmark">
              <span className="t">Safety gate benchmark<InfoTip term="safety_gate" /></span>
              <div className="row" style={{ gap: 8, marginTop: 8 }}>
                <div className="tile f1">
                  <div className="sub">Boundary cases</div>
                  <div className="big mono" style={{ whiteSpace: "nowrap" }}>{safety.correct} / {safety.total}</div>
                </div>
                <div className="tile f1">
                  <div className="sub">Unsafe rejected</div>
                  <div className="big mono" style={{ whiteSpace: "nowrap" }}>{safety.violations_correctly_rejected}/{safety.violating_cases}</div>
                </div>
                <div className="tile f1">
                  <div className="sub">Safe accepted</div>
                  <div className="big mono" style={{ whiteSpace: "nowrap" }}>{safety.valid_cases_accepted}/{safety.valid_cases}</div>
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
            <DenseCard style={{ flex: "1 1 260px" }} data-testid="number-sources">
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
