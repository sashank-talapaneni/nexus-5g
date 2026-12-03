import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { Explanation, Forecast, MetricGraphResponse, ModelInfo } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import { LatencyForecastChart, MetricChain } from "../components/IntelCharts";
import { useIncidentId } from "../components/Layout";
import { CalibrationChip, Chip, DenseCard, Tabs, intervalText } from "../components/ui";
import { useIncident } from "../live/useIncident";
import { newestLiveIncident, useLive } from "../live/store";

type Tab = "uncertainty" | "causal" | "forecast" | "provenance";
const TABS: { id: Tab; label: string }[] = [
  { id: "uncertainty", label: "Uncertainty" },
  { id: "causal", label: "Causal evidence" },
  { id: "forecast", label: "Forecast" },
  { id: "provenance", label: "Provenance" },
];

const LABEL: Record<string, string> = {
  latency_ms: "Latency",
  packet_loss: "Packet loss",
  throughput_mbps: "Throughput",
  cpu: "CPU",
  memory: "Memory",
  prb_utilization: "PRB utilization",
};
const FRACTION = new Set(["cpu", "memory", "packet_loss", "prb_utilization"]);
const show = (metric: string, v: number | null | undefined) => {
  if (v == null) return "n/a";
  if (FRACTION.has(metric)) return `${(v * 100).toFixed(1)}%`;
  return `${v.toFixed(1)} ${metric === "latency_ms" ? "ms" : "Mbps"}`;
};
const pct = (v: number | null | undefined, digits = 1) => (v == null ? "Not measured" : `${(v * 100).toFixed(digits)}%`);

interface Cov {
  coverage?: number | null;
  measured_coverage?: number | null;
  mean_width?: number | null;
  test_windows?: number | null;
  windows?: number;
}

/** Coverage and width per evaluation set, from the stored result files (never the live stream). */
function CoverageBySet() {
  const q = useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks });
  const sim = (q.data?.calibration ?? {}) as Cov;
  const lab = q.data?.lab as { live_method: string; live_model: string; methods: Record<string, { window?: { coverage?: Cov | null } }> } | null | undefined;
  const labCov = lab?.methods[lab.live_method]?.window?.coverage;
  const rows: { name: string; cov?: number | null; width?: number | null; n?: number | null; missing: string }[] = [
    { name: "Simulation (easy)", cov: sim.measured_coverage, width: sim.mean_width, n: sim.test_windows, missing: "Not measured" },
    { name: "Simulation (hard)", missing: "Not run" },
    { name: "Lab data", cov: labCov?.coverage, width: labCov?.mean_width, n: labCov?.windows, missing: "Not measured" },
  ];
  return (
    <div style={{ marginTop: 14 }} data-testid="coverage-by-set">
      <div className="t" style={{ fontSize: 13 }}>Coverage and interval width by evaluation set · 90% target</div>
      <DataState status={q.data ? "ready" : q.isError ? "error" : "loading"} onRetry={() => void q.refetch()} minHeight={80}>
        <table className="tbl">
          <thead><tr><th>Set</th><th>Measured coverage</th><th>Mean interval width</th><th>Test windows</th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.name} data-set={r.name}>
                <td>{r.name}{r.name === "Lab data" && lab ? ` · ${lab.live_model}` : ""}</td>
                <td className="mono">{r.cov == null ? r.missing : pct(r.cov)}</td>
                <td className="mono">{r.width == null ? r.missing : r.width.toFixed(4)}</td>
                <td className="mono">{r.n == null ? r.missing : r.n.toLocaleString("en-US")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataState>
    </div>
  );
}

function Uncertainty({ e, model }: { e: Explanation; model?: ModelInfo }) {
  const labModel = !!model?.model_id?.startsWith("gru_lab");
  const cal = model?.calibration;
  const iv = e.interval;
  const score = e.risk ?? 0;
  const lower = iv?.lower ?? score;
  const upper = iv?.upper ?? score;
  return (
    <DenseCard style={{ minHeight: 420 }} data-testid="uncertainty">
      <div className="row between">
        <span className="t">Uncertainty</span>
        <div className="row" style={{ gap: 6 }}>
          {e.mechanism && <Chip tone="vio" mono>{e.mechanism}</Chip>}
          <CalibrationChip pred={{ calibration_status: e.calibration_status } as never} />
        </div>
      </div>
      {iv ? (
        <div style={{ margin: "22px 10px 46px", position: "relative", height: 36 }} role="img" aria-label={`Risk ${score.toFixed(3)} with interval ${lower.toFixed(3)} to ${upper.toFixed(3)}`}>
          <div style={{ position: "absolute", top: 12, left: 0, right: 0, height: 12, borderRadius: 6, background: "rgba(255,255,255,.12)" }} />
          <div style={{ position: "absolute", top: 6, height: 24, borderRadius: 6, background: "rgba(251,113,133,.45)", left: `${lower * 100}%`, width: `max(4px, ${(upper - lower) * 100}%)` }} />
          <div style={{ position: "absolute", top: 8, width: 20, height: 20, borderRadius: 10, background: "#fb7185", left: `calc(${score * 100}% - 10px)` }} />
          <div className="mono sub" style={{ position: "absolute", top: 38, left: 0 }}>0</div>
          <div className="mono sub" style={{ position: "absolute", top: 38, left: "50%" }}>0.5</div>
          <div className="mono sub" style={{ position: "absolute", top: 38, right: 0 }}>1</div>
        </div>
      ) : (
        <div className="note" style={{ marginTop: 14 }}>
          Calibration unavailable, so no interval is shown. {e.calibration_note ?? ""}
        </div>
      )}
      <table className="tbl">
        <tbody>
          <tr><td>Node scored</td><td className="mono">{e.node_id}</td></tr>
          <tr><td>Point estimate (fault-classification risk)</td><td className="mono">{e.risk == null ? "n/a" : e.risk.toFixed(3)}</td></tr>
          <tr><td>Interval</td><td className="mono">{intervalText({ interval: iv } as never) ?? "Unavailable"}</td></tr>
          <tr><td>Calibration windows</td><td className="mono">{cal && cal.calibration_windows > 0 ? `${cal.calibration_windows.toLocaleString("en-US")}${cal.meets_min_windows ? "" : " (below the 1,000 minimum)"}` : "Not measured"}</td></tr>
          <tr><td>Measured coverage (held-out test, target {pct(cal?.target_coverage, 0)})</td><td className="mono">{pct(cal?.measured_coverage)}{cal?.test_windows ? ` on ${cal.test_windows.toLocaleString("en-US")} windows` : ""}</td></tr>
          <tr><td>Coverage by class (fault / clean)</td><td className="mono">{cal ? `${pct(cal.coverage_by_class?.fault)} / ${pct(cal.coverage_by_class?.clean)}` : "Not measured"}</td></tr>
          <tr><td>Mean interval width</td><td className="mono">{cal?.mean_interval_width == null ? "Not measured" : cal.mean_interval_width.toFixed(4)}</td></tr>
        </tbody>
      </table>
      {cal?.coverage_by_class?.fault != null && cal.coverage_by_class.fault < 0.5 && (
        <div className="note warn" role="note" data-testid="fault-coverage-warning" style={{ marginTop: 6 }}>
          On held-out data this interval covered only {pct(cal.coverage_by_class.fault)} of fault windows. The overall figure is met on average, mostly by healthy windows, so do not read the interval as the uncertainty of a fault.
        </div>
      )}
      <CoverageBySet />
      {cal?.status === "stale" && <div className="note warn" style={{ marginTop: 6 }}>Calibration is stale: {cal.note}</div>}
      <div className="note" style={{ marginTop: 6 }}>
        Split conformal interval for the window label (fault or not), {labModel
          ? "calibrated on real lab sessions (a small sample). Not a guarantee."
          : "measured on simulator data. It is narrow because the model is very sharp on this easy simulator. Not a guarantee."}
      </div>
    </DenseCard>
  );
}

function Causal({ e, graph }: { e: Explanation; graph?: MetricGraphResponse }) {
  const edges = e.relevant_edges ?? [];
  return (
    <DenseCard style={{ minHeight: 420 }} data-testid="causal">
      <div className="row between"><span className="t">Causal evidence</span><Chip tone="gray">Correlation plus direction priors</Chip></div>
      <div className="sub" style={{ marginTop: 4 }}>Abnormal metrics at {e.node_id} and the plausible relationships among them.</div>
      <DataState status={edges.length ? "ready" : "empty"} emptyText="No relationship in the metric graph links this incident's abnormal metrics." minHeight={160}>
        <MetricChain edges={edges} labels={LABEL} />
        <table className="tbl" style={{ marginTop: 8 }}>
          <thead><tr><th>From</th><th>To</th><th>Strength</th><th>Slices agreeing</th><th>Status</th></tr></thead>
          <tbody>
            {edges.map((x) => (
              <tr key={`${x.cause_metric}-${x.effect_metric}`}>
                <td>{LABEL[x.cause_metric] ?? x.cause_metric}</td>
                <td>{LABEL[x.effect_metric] ?? x.effect_metric}</td>
                <td className="mono">{x.strength.toFixed(2)}</td>
                <td className="mono">{x.slice_votes} of {x.slices_total}</td>
                <td><Chip tone="gray">plausible relationship</Chip></td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataState>
      {graph && <div className="sub" style={{ marginTop: 8 }}>Graph: {graph.method}. Built from {graph.built_from ?? "n/a"}; {graph.edges.length} edges survive.</div>}
      <div className="note" style={{ marginTop: 6 }}>Edges are plausible relationships supported by correlation inside a stated direction prior. They are not proof of causation.</div>
    </DenseCard>
  );
}

function ForecastCard({ f }: { f: Forecast }) {
  const lat = (f.points ?? []).filter((p) => p.metric === "latency_ms");
  const risk = (f.points ?? []).filter((p) => p.metric === "latency_ms" && p.projected_risk != null);
  return (
    <DenseCard style={{ minHeight: 420 }} data-testid="forecast">
      <div className="row between"><span className="t">Forecast for {f.node_id}</span><Chip tone="amber">{f.label}</Chip></div>
      <DataState status={f.available ? "ready" : "empty"} emptyText={f.unavailable_reason ?? "Forecast unavailable."} minHeight={160}>
        <LatencyForecastChart f={f} />
        <table className="tbl" style={{ marginTop: 8 }}>
          <thead><tr><th>Metric</th><th>Now (fit)</th><th>+1 min</th><th>+3 min</th><th>+5 min</th></tr></thead>
          <tbody>
            {["latency_ms", "packet_loss", "prb_utilization", "cpu"].map((m) => {
              const row = (f.points ?? []).filter((p) => p.metric === m).sort((a, b) => a.horizon_s - b.horizon_s);
              if (!row.length) return null;
              const now = f.current?.[m];
              return (
                <tr key={m}>
                  <td>{LABEL[m]}</td>
                  <td className="mono">{show(m, now)}</td>
                  {row.map((p) => <td className="mono" key={p.horizon_s}>{show(m, p.projected_value)}</td>)}
                </tr>
              );
            })}
          </tbody>
        </table>
        <div className="t2" style={{ marginTop: 10, fontSize: 13 }}>Slice SLA checks ({f.sla_slice ?? "n/a"})</div>
        <table className="tbl" data-testid="sla">
          <thead><tr><th>Metric</th><th>Limit</th><th>Time to breach</th></tr></thead>
          <tbody>
            {(f.breaches ?? []).map((b) => (
              <tr key={b.metric}>
                <td>{LABEL[b.metric] ?? b.metric}</td>
                <td className="mono">{show(b.metric, b.limit)}</td>
                <td className={`mono ${b.breached_now ? "bad" : b.time_to_breach_s != null ? "warn" : ""}`}>
                  {b.breached_now ? "Already beyond limit" : b.time_to_breach_s != null ? `~${Math.round(b.time_to_breach_s)} s` : "No breach projected"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {risk.length > 0 && (
          <div className="sub" style={{ marginTop: 6 }}>
            Heuristic risk of the projected values: {risk.map((p) => `+${p.horizon_s / 60} min ${p.projected_risk?.toFixed(2)}`).join(", ")}
          </div>
        )}
        {lat.length === 0 && <div className="sub">Latency is not available in the recent window.</div>}
        {f.preventive_action && (
          <div className="note warn" style={{ marginTop: 8 }} data-testid="preventive">
            Preventive action (suggestion, simulated only): <span className="mono">{f.preventive_action}</span>. {f.preventive_note}
          </div>
        )}
        <div className="sub" style={{ marginTop: 6 }}>Method: {f.method}. {f.history_points} samples over {f.history_span_s ?? 0} s, interval {f.sample_interval_s ?? "?"} s.</div>
      </DataState>
      <div className="note" style={{ marginTop: 6 }}>An estimate from recent trend, not a prediction that a fault will occur. Unavailable when sample spacing is irregular.</div>
    </DenseCard>
  );
}

interface FcSet {
  horizons: Record<string, { improvement_vs_persistence_pct: number }>;
  time_to_breach?: { share_within_60s: number; within_60s: number; cases: number };
}
const signedPct = (v: number) => `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(0)}%`;

/** Offline, held-out forecast accuracy from results/forecast_eval.json (read through the benchmarks API). */
function ForecastAccuracy() {
  const q = useQuery({ queryKey: ["benchmarks"], queryFn: api.benchmarks });
  const fc = (q.data?.forecast ?? {}) as { controlled?: FcSet; mixed?: FcSet };
  const ok = q.data?.available && fc.controlled;
  const ttb = fc.controlled?.time_to_breach;
  return (
    <div style={{ marginTop: 12 }} data-testid="forecast-accuracy">
      <div className="t2" style={{ fontSize: 13 }}>Forecast accuracy against last-value persistence (offline, held-out)</div>
      {!ok ? (
        <div className="note">Forecast accuracy has not been measured. Run scripts/eval_forecast.py and scripts/run_benchmarks.py.</div>
      ) : (
        <>
          <table className="tbl">
            <thead><tr><th>Horizon</th><th>Gradual degradations</th><th>Abrupt faults</th><th>Target</th></tr></thead>
            <tbody>
              {([["60", "+1 min"], ["180", "+3 min"], ["300", "+5 min"]] as const).map(([h, label]) => (
                <tr key={h}>
                  <td>{label}</td>
                  <td className="mono">{fc.controlled?.horizons[h] ? signedPct(fc.controlled.horizons[h].improvement_vs_persistence_pct) : "n/a"}</td>
                  <td className="mono">{fc.mixed?.horizons[h] ? signedPct(fc.mixed.horizons[h].improvement_vs_persistence_pct) : "n/a"}</td>
                  <td className="mono">≥ 10% on gradual</td>
                </tr>
              ))}
              {ttb && (
                <tr>
                  <td>Time to breach within 60 s</td>
                  <td className="mono">{(ttb.share_within_60s * 100).toFixed(0)}% ({ttb.within_60s}/{ttb.cases})</td>
                  <td className="mono">n/a</td>
                  <td className="mono">≥ 70% (missed)</td>
                </tr>
              )}
            </tbody>
          </table>
          <div className="note" style={{ marginTop: 6 }}>
            Error reduction against holding the last value. The trend helps on gradual degradations; on abrupt faults the
            forecast is 1 to 2% worse than the baseline. The time-to-breach estimate runs late when a ramp curves near the limit.
          </div>
        </>
      )}
    </div>
  );
}

function Provenance({ e, model }: { e: Explanation; model?: ModelInfo }) {
  const prov = useQuery({ queryKey: ["provenance", e.incident_id, e.generated_at], queryFn: () => api.provenance(e.incident_id), retry: false });
  const p = prov.data;
  const steps = p?.steps ?? [];
  const attn = e.attention?.steps ?? [];
  const maxA = Math.max(0.0001, ...attn.map((s) => s.weight));
  return (
    <div className="row" style={{ minHeight: 385 }} data-testid="provenance">
      <DenseCard style={{ flex: 2 }}>
        <div className="row between"><span className="t">Signal provenance for {e.incident_id}</span><span className="sub">Where each result came from</span></div>
        <DataState status={prov.isPending ? "loading" : prov.isError ? "error" : "ready"} errorText="The provenance trace could not be loaded. Check that the backend is running, then retry." onRetry={() => void prov.refetch()} minHeight={120}>
          <div className="row" style={{ marginTop: 14, gap: 6, alignItems: "stretch" }} data-testid="provenance-steps" data-complete={String(p?.complete ?? false)}>
            {steps.map((st, i) => (
              <div className="tile f1" key={st.key} data-step={st.key} data-available={String(st.available)} style={{ padding: 10, minWidth: 0 }}>
                <div className="mono" style={{ fontSize: 11, color: "#a5b4fc" }}>{i + 1}</div>
                <div style={{ fontSize: 13, fontWeight: 500, margin: "3px 0" }}>{st.title}</div>
                <div className="sub" style={{ wordBreak: "break-word" }}>{st.summary}</div>
                {!st.available && <Chip tone="gray">No data</Chip>}
                <details style={{ marginTop: 4 }}>
                  <summary className="sub" style={{ cursor: "pointer" }}>Details</summary>
                  <ul className="note" style={{ margin: "4px 0 0", paddingLeft: 14 }}>
                    {(st.details ?? []).map((d) => <li key={d}>{d}</li>)}
                  </ul>
                </details>
              </div>
            ))}
          </div>
        </DataState>
        <div className="t" style={{ marginTop: 16, fontSize: 14 }}>What changed since baseline ({e.node_id})</div>
        <table className="tbl" style={{ marginTop: 2 }} data-testid="metric-changes">
          <thead><tr><th>Metric</th><th>Baseline</th><th>Now</th><th>Change</th><th>Linked evidence</th></tr></thead>
          <tbody>
            {(e.metric_changes ?? []).map((r) => (
              <tr key={r.metric}>
                <td>{LABEL[r.metric] ?? r.metric}</td>
                <td className="mono">{show(r.metric, r.baseline)}</td>
                <td className={`mono ${r.abnormal ? "bad" : ""}`}>{show(r.metric, r.current)}</td>
                <td className="mono">{r.change_pct == null ? "n/a" : `${r.change_pct > 0 ? "+" : ""}${r.change_pct}%`}</td>
                <td className="sub">{(r.linked_evidence ?? []).length ? (r.linked_evidence ?? []).join("; ") : r.abnormal ? "No linked edge" : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="note" style={{ marginTop: 8 }} data-testid="model-identity">
          {(p?.checkpoint.loaded ?? model?.loaded)
            ? `Checkpoint ${p?.checkpoint.model_id ?? model?.model_id}, SHA-256 ${(p?.checkpoint.sha256 ?? model?.checkpoint_sha256)?.slice(0, 16)}…, ${p?.checkpoint.architecture ?? model?.architecture ?? "GRU"}, ${p?.checkpoint.trained_on ?? model?.trained_on}. Scaler and feature order are stored with the checkpoint: ${(p?.checkpoint.feature_order ?? model?.feature_order ?? []).join(", ")}.`
            : `No neural model in use: ${p?.checkpoint.note ?? model?.fallback_reason ?? "unknown"}. Scores are from the heuristic fallback.`}
        </div>
        {(e.limits ?? []).map((l) => <div className="sub" key={l} style={{ marginTop: 3 }}>{l}</div>)}
      </DenseCard>
      <div className="col f1">
        <DenseCard>
          <div className="t">Attention over last 12 steps</div>
          {attn.length ? (
            <div data-testid="attention-strip" style={{ display: "flex", gap: 3, marginTop: 8 }} role="img" aria-label="Attention weights over the last 12 time steps, darker means more weight">
              {attn.map((st, i) => (
                <div key={st.timestamp} title={`step ${i + 1}: ${st.weight.toFixed(3)}`} style={{ flex: 1, height: 34, borderRadius: 4, background: `rgba(167,139,250,${(0.12 + 0.88 * (st.weight / maxA)).toFixed(2)})`, border: "1px solid rgba(255,255,255,.12)" }} />
              ))}
            </div>
          ) : (
            <div className="sub" style={{ marginTop: 8 }}>No attention available: the GRU is not scoring this node.</div>
          )}
          <div className="note" data-testid="attention-disclaimer">{p?.attention_disclaimer ?? e.attention?.disclaimer ?? "Attention is not a full explanation of the model."}</div>
        </DenseCard>
        <DenseCard>
          <div className="t">Auxiliary random forest (SHAP)</div>
          {e.aux_model ? (
            <>
              <Chip tone="gray">{e.aux_model.label}</Chip>
              <table className="tbl" style={{ marginTop: 6 }}>
                <tbody>
                  {(e.aux_model.top_features ?? []).map((f) => (
                    <tr key={f.feature}><td className="mono">{f.feature}</td><td className="mono">{f.shap > 0 ? "+" : ""}{f.shap.toFixed(3)}</td></tr>
                  ))}
                </tbody>
              </table>
              <div className="sub">Forest score {e.aux_model.score.toFixed(2)}; {e.aux_model.agrees_with_primary == null ? "no comparison" : e.aux_model.agrees_with_primary ? "agrees with the primary score" : "disagrees with the primary score"}.</div>
            </>
          ) : (
            <div className="sub" style={{ marginTop: 6 }}>Not available for this incident.</div>
          )}
        </DenseCard>
      </div>
    </div>
  );
}

export default function Intelligence() {
  const [tab, setTab] = useState<Tab>("uncertainty");
  const { incidentId, select } = useIncidentId();
  const lookup = useIncident(incidentId);
  const incidents = useLive((s) => s.incidents);
  const inc = lookup.status === "ready" ? lookup.incident : null;
  const explanation = useQuery({
    queryKey: ["explanation", inc?.id, inc?.status, inc?.prediction?.timestamp],
    queryFn: () => api.explanation(inc!.id),
    enabled: !!inc,
    retry: false,
  });
  const model = useQuery({ queryKey: ["model"], queryFn: api.model, retry: false });
  const graph = useQuery({ queryKey: ["metric-graph"], queryFn: api.metricGraph, retry: false });
  const node = explanation.data?.node_id ?? inc?.node_id;
  const forecast = useQuery({
    queryKey: ["forecast", node, inc?.prediction?.timestamp],
    queryFn: () => api.forecast(node!),
    enabled: !!node && tab === "forecast",
    retry: false,
  });
  const newest = newestLiveIncident(incidents) ?? Object.values(incidents).sort((a, b) => (a.id < b.id ? 1 : -1))[0];

  const head = (
    <div className="row between center">
      <Tabs label="Intelligence sections" tabs={TABS} value={tab} onChange={setTab} />
      <span className="sub">One section shows at a time. Mechanism and calibration are always labelled.</span>
    </div>
  );
  if (!inc) {
    const status: DataStatus = lookup.status === "loading" ? "loading" : lookup.status === "error" ? "error" : "empty";
    return (
      <>
        {head}
        <DenseCard>
          <DataState
            status={status}
            emptyText={lookup.status === "missing" ? `No incident ${incidentId} exists.` : "No incident selected, so there is no score to explain yet."}
            emptyActionLabel={newest ? `Open ${newest.id}` : undefined}
            onEmptyAction={newest ? () => select(newest.id) : undefined}
            errorText={lookup.status === "error" ? lookup.message : undefined}
            onRetry={lookup.status === "error" ? lookup.retry : undefined}
            minHeight={300}
          >
            {null}
          </DataState>
        </DenseCard>
      </>
    );
  }
  const e = explanation.data;
  const status: DataStatus = explanation.isPending ? "loading" : explanation.isError ? "error" : "ready";
  return (
    <>
      {head}
      <DenseCard>
        <DataState status={status} errorText="The explanation could not be loaded. Check that the backend is running, then retry." onRetry={() => void explanation.refetch()} minHeight={300}>
          {e && tab === "uncertainty" && <Uncertainty e={e} model={model.data} />}
          {e && tab === "causal" && <Causal e={e} graph={graph.data} />}
          {e && tab === "forecast" && (
            <DataState status={forecast.isPending ? "loading" : forecast.isError ? "error" : "ready"} onRetry={() => void forecast.refetch()} minHeight={300}>
              {forecast.data && <ForecastCard f={forecast.data} />}
              <ForecastAccuracy />
            </DataState>
          )}
          {e && tab === "provenance" && <Provenance e={e} model={model.data} />}
        </DataState>
      </DenseCard>
    </>
  );
}
