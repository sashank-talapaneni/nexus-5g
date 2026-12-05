// The reasoner benchmark of results/diagnosis_llm.json (T88): the rows of the diagnosis table on
// Offline benchmarks and the evidence ablation on Ablations. Nothing here is typed in by hand.
import { DenseCard } from "./ui";

export interface ReasonerSet {
  n: number;
  diagnosed: number;
  cause_correct: number;
  fault_type_correct: number;
  evidence_relevant: number;
  action_correct: number;
  catalogue_valid_actions: number;
  schema_valid: number | null;
  model_replies: number | null;
  fallbacks: number | null;
  permitted: number;
  wrong_and_permitted: number;
  latency_median_s: number | null;
  latency_p95_s: number | null;
}
export interface ReasonerReport {
  generated_at: string;
  model: string;
  budget_s: number;
  machine: string;
  completion?: { rows_done: number | null; rows_total: number; partial: boolean; lab_out_of_date: boolean };
  variants: { id: string; label: string; all: ReasonerSet; simulated: ReasonerSet; lab: ReasonerSet }[];
}

const pct = (a: number | null | undefined, b: number | null | undefined) => (a == null || !b ? "n/a" : `${Math.round((100 * a) / b)}%`);
const secs = (v: number | null | undefined) => (v == null ? "n/a" : `${v.toFixed(v < 1 ? 2 : 1)} s`);
const cause = (s: ReasonerSet) => (s.n ? (s.cause_correct / s.n).toFixed(2) : "n/a");

// Shown wherever the stored numbers are, until a finished run replaces them (T97).
function Staleness({ report }: { report: ReasonerReport }) {
  const c = report.completion;
  if (!c || (!c.partial && !c.lab_out_of_date)) return null;
  const labels = [c.partial ? "Partial" : null, c.lab_out_of_date ? "Out of date" : null].filter(Boolean);
  return (
    <div className="row center" style={{ gap: 8, marginTop: 8, flexWrap: "wrap" }} data-testid="reasoner-stale">
      {labels.map((l) => (
        <span key={l} className="chip amber">{l}</span>
      ))}
      <span className="note warn">
        {c.partial ? `Re-run has ${c.rows_done} of ${c.rows_total} rows; ${c.rows_total - (c.rows_done ?? 0)} are still to run. ` : ""}
        The numbers below are from the earlier complete run ({report.generated_at.slice(0, 10)}).
        {c.lab_out_of_date ? " Its lab incidents, and the totals that include them, were measured with an earlier lab model." : ""}
      </span>
    </div>
  );
}

export function ReasonerTable({ report, offlineMs }: { report: ReasonerReport; offlineMs?: number }) {
  const first = report.variants[0];
  return (
    <>
      <span className="t">Diagnosis benchmark · {first.simulated.n} simulated and {first.lab.n} lab incidents, held out</span>
      <Staleness report={report} />
      <table className="tbl" style={{ marginTop: 6 }} data-testid="reasoner-table">
        <thead>
          <tr><th>Reasoner</th><th>Correct cause</th><th>Simulated / lab</th><th>Cites deciding metric</th><th>Approved action</th><th>Valid action</th><th>Schema valid</th><th>Fallback</th><th>Latency (median)</th></tr>
        </thead>
        <tbody>
          {report.variants.map((v) => (
            <tr key={v.id} data-variant={v.id}>
              <td>{v.label}</td>
              <td className="mono">{cause(v.all)}</td>
              <td className="mono">{v.simulated.cause_correct}/{v.simulated.n} · {v.lab.cause_correct}/{v.lab.n}</td>
              <td className="mono">{pct(v.all.evidence_relevant, v.all.n)}</td>
              <td className="mono">{pct(v.all.action_correct, v.all.n)}</td>
              <td className="mono">{pct(v.all.catalogue_valid_actions, v.all.diagnosed)}</td>
              <td className="mono">{v.id === "offline" ? "n/a" : pct(v.all.schema_valid, v.all.model_replies)}</td>
              <td className="mono">{v.id === "offline" ? "n/a" : pct(v.all.fallbacks, v.all.diagnosed)}</td>
              <td className="mono">{v.id === "offline" ? secs(offlineMs == null ? null : offlineMs / 1000) : secs(v.all.latency_median_s)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="note" style={{ marginTop: 6 }}>
        Model {report.model} on this machine, {report.budget_s} s budget per diagnosis, generated {report.generated_at}. Every reasoner gets the same context and the same rubric: injected node and fault type, the fault&apos;s deciding metric cited, an action approved for that fault from a validated answer. Valid action means in the approved catalogue. Schema valid counts only replies the model returned. Confidence is never scored. The offline rules latency is the diagnosis, gate and audit time from results/performance.json.
      </div>
    </>
  );
}

export function ReasonerAblation({ report }: { report: ReasonerReport }) {
  const rows = report.variants.filter((v) => v.id !== "offline");
  const full = rows.find((v) => v.id === "llm_full");
  return (
    <DenseCard style={{ marginTop: 12 }} data-testid="ablation-llm">
      <span className="t">Ablation: what the LLM reasoner is given ({report.model})</span>
      <Staleness report={report} />
      <table className="tbl" style={{ marginTop: 6 }}>
        <thead><tr><th>Evidence given</th><th>Correct cause and node</th><th>Change from full</th><th>Correct fault type</th><th>Approved action</th><th>Permitted by gate</th><th>Wrong and permitted</th></tr></thead>
        <tbody>
          {rows.map((v) => {
            const delta = full ? v.all.cause_correct - full.all.cause_correct : 0;
            return (
              <tr key={v.id}>
                <td>{v.label}</td>
                <td className="mono">{v.all.cause_correct}/{v.all.n}</td>
                <td className="mono">{v.id === "llm_full" ? "reference" : `${delta > 0 ? "+" : ""}${delta}`}</td>
                <td className="mono">{v.all.fault_type_correct}/{v.all.n}</td>
                <td className="mono">{v.all.action_correct}/{v.all.n}</td>
                <td className="mono">{v.all.permitted}/{v.all.n}</td>
                <td className="mono">{v.all.wrong_and_permitted}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="note" style={{ marginTop: 6 }}>
        The same incidents and model, with one kind of evidence removed from the prompt each time. With {rows[0]?.all.n ?? 0} incidents a difference of a few cases is not a reliable effect. The suspect node comes from localisation in every row.
      </div>
    </DenseCard>
  );
}
