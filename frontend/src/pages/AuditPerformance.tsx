import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { DataState, type DataStatus } from "../components/DataState";
import { Chip, DenseCard } from "../components/ui";

interface Stat {
  median: number;
  p95: number;
  runs: number;
}
interface Perf {
  generated_at: string;
  runs: number;
  environment: Record<string, string | number | null>;
  mechanism?: string;
  metrics: Record<string, Stat>;
  notes: string[];
  ui_update_latency?: { median_ms: number; p95_ms: number; max_ms: number; runs: number; target_ms: number; method: string };
}
interface Coverage {
  total: number;
  groups: Record<string, { percent: number; statements: number; target: number; met: boolean }>;
}

const ROWS: [string, string, string, string, number][] = [
  ["ingestion_fps", "Ingestion throughput", "frames per second", "validated, scored and stored", 0],
  ["fault_to_alert_s", "Fault to alert", "s, simulation time", "≤ 5 s", 1],
  ["diagnosis_ms", "Diagnosis latency", "ms, wall time", "diagnosis, gate, simulation, audit write", 0],
  ["injection_to_first_record_s", "Injection to first audit record", "s, simulation time", "≤ 15 s (p95)", 1],
  ["injection_to_audit_s", "Injection to decision record", "s, simulation time", "≤ 15 s (p95)", 1],
  ["end_to_end_ms", "End to end, inject to audit readable", "ms, wall time", "Demo A over the API", 0],
  ["cpu_percent", "Backend CPU", "% of one core", "median of 0.2 s samples", 0],
  ["rss_mb", "Backend memory", "MB resident, peak", "process tree", 0],
];

export function PerformanceCard() {
  const q = useQuery({ queryKey: ["performance"], queryFn: api.performance });
  const status: DataStatus = q.isPending ? "loading" : q.isError ? "error" : !q.data?.available ? "empty" : "ready";
  const p = (q.data?.data ?? {}) as unknown as Partial<Perf>;
  const cov = (q.data?.coverage ?? {}) as unknown as Partial<Coverage>;
  const ui = p.ui_update_latency;
  const env = p.environment ?? {};
  return (
    <DataState
      status={status}
      emptyText={q.data?.note || "Performance has not been measured."}
      errorText="Performance results could not be loaded. Check that the backend is running, then retry."
      onRetry={() => void q.refetch()}
      minHeight={120}
    >
      <DenseCard style={{ marginTop: 12 }} data-testid="performance-table">
        <div className="row between center">
          <span className="t">Measured performance, repeated runs</span>
          <span className="sub">{p.runs} runs · median and p95 · generated {p.generated_at}</span>
        </div>
        <table className="tbl" style={{ marginTop: 6 }}>
          <thead><tr><th>Measure</th><th>Median</th><th>p95</th><th>Unit</th><th>Note</th></tr></thead>
          <tbody>
            {ROWS.map(([key, label, unit, note, d]) => {
              const s = p.metrics?.[key];
              return (
                <tr key={key} data-metric={key}>
                  <td>{label}</td>
                  <td className="mono">{s ? s.median.toFixed(d) : "n/a"}</td>
                  <td className="mono">{s ? s.p95.toFixed(d) : "n/a"}</td>
                  <td className="sub">{unit}</td>
                  <td className="sub">{note}</td>
                </tr>
              );
            })}
            <tr data-metric="ui_update_latency">
              <td>UI update after a new frame</td>
              <td className="mono">{ui ? ui.median_ms.toFixed(0) : "n/a"}</td>
              <td className="mono">{ui ? ui.p95_ms.toFixed(0) : "n/a"}</td>
              <td className="sub">ms, WebSocket frame to Dashboard DOM</td>
              <td className="sub">
                {ui ? <>≤ 1,000 ms <Chip tone={ui.p95_ms <= ui.target_ms ? "teal" : "rose"}>{ui.p95_ms <= ui.target_ms ? "Pass" : "Missed"}</Chip> ({ui.runs} frames)</> : "Run npm run e2e:latency"}
              </td>
            </tr>
          </tbody>
        </table>
        <div className="note" style={{ marginTop: 6 }}>
          Machine: {String(env.machine ?? "n/a")}, {String(env.cpu_logical ?? "?")} logical CPUs, {String(env.ram_gb ?? "?")} GB RAM,
          Python {String(env.python ?? "?")}, torch {String(env.torch ?? "?")}, scorer {p.mechanism ?? "n/a"}. Simulation clock stepped
          as fast as the machine allows, so wall times show compute cost, not real-time delay.
        </div>
      </DenseCard>
      {cov.groups && (
        <DenseCard style={{ marginTop: 12 }} data-testid="coverage-card">
          <div className="row between center">
            <span className="t">Backend line coverage</span>
            <span className="sub">pytest-cov · whole backend {cov.total?.toFixed(1)}%</span>
          </div>
          <div className="row" style={{ gap: 8, marginTop: 8 }}>
            {Object.entries(cov.groups).map(([k, g]) => (
              <div className="tile f1" key={k}>
                <div className="sub">{k}</div>
                <div className="big mono">{g.percent.toFixed(1)}%</div>
                <div className="note">Target ≥ {g.target}% · {g.met ? "met" : "below target"}</div>
              </div>
            ))}
          </div>
        </DenseCard>
      )}
    </DataState>
  );
}
