import { IncidentProgress } from "../components/IncidentProgress";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CartesianGrid,
  Line as RLine,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { api } from "../api/client";
import type { FaultType, RealVsInjected } from "../api/types";
import { Twin, useTwinView } from "../components/twin/Twin";
import { liveNodes } from "../mocks/nodes";
import { DataState, type DataStatus } from "../components/DataState";
import { Link } from "react-router-dom";
import { useIncidentId, useSelectedNode } from "../components/Layout";
import { CalibrationChip, Chip, DenseCard, GlassCard, Line, MetricTile, intervalText, riskTone } from "../components/ui";
import { InfoTip } from "../components/InfoTip";
import { termFor } from "../explain/glossary";
import { explainInterval, explainRisk } from "../explain/live";
import {
  METRIC_VIEW,
  NODE_IDS,
  STATUS_LABEL,
  maxScore,
  nodesOfSlice,
  statusOf,
  topOf,
  SLICES,
  fmt,
  hms,
  mean,
  nodeSeries,
  normalise,
  reporting,
  sliceSeries,
  type ChartMetric,
} from "../live/derive";
import { latestTick, newestLiveIncident, useLive } from "../live/store";

const FAULT_LABELS: Record<FaultType, string> = {
  congestion: "Congestion",
  cpu_overload: "CPU overload",
  packet_loss: "Packet loss",
  vnf_degradation: "VNF degradation",
  latency_spike: "Latency spike",
};

/** One status for every live component: loading, error, empty, disconnected, ready. */
function useDataStatus(): DataStatus {
  const { loaded, error, ticks, link } = useLive();
  if (!loaded) return error ? "error" : "loading";
  if (ticks.length === 0) return "empty";
  return link === "disconnected" ? "disconnected" : "ready";
}

function retryLoad() {
  window.location.reload();
}

const DURATIONS = [30, 60, 90, 120, 300, 600, 900];

/** Keeps the real-versus-injected record fresh; only the live lab has one. */
function useRealVsInjected(): RealVsInjected | undefined {
  const source = useLive((s) => s.source);
  const live = source === "open5gs_live";
  const q = useQuery({ queryKey: ["real-vs-injected"], queryFn: api.realVsInjected, refetchInterval: 3000, enabled: live });
  return live && q.data?.available && q.data.ground_truth ? q.data : undefined;
}

function FaultInjection() {
  const qc = useQueryClient();
  const source = useLive((s) => s.source);
  const sourceLabel = useLive((s) => s.sourceLabel);
  const seed = useLive((s) => s.seed);
  const simulation = source === "simulation";
  const live = source === "open5gs_live";
  const loaded = useLive((s) => s.loaded); // until then the source is only a default
  const enabled = loaded && (simulation || live);
  const [kind, setKind] = useState<FaultType>("congestion");
  const [node, setNode] = useState("upf_1");
  const [sev, setSev] = useState(0.7);
  const [chosen, setDuration] = useState<number | null>(null);
  const duration = chosen ?? (live ? 60 : 300);
  const [saved, setSaved] = useState<string | null>(null);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);
  const body = { fault_type: kind, node_id: node, severity: sev, duration_s: duration };
  const plan = useQuery({
    queryKey: ["fault-plan", source, kind, node, sev, duration],
    queryFn: () => api.faultPlan(body),
    retry: false,
  });

  const inject = useMutation({
    mutationFn: () => api.inject(body),
    onSuccess: (r) => {
      setSaved(r?.ground_truth?.scenario_id ?? null);
      setMessage({ ok: true, text: `Injected ${FAULT_LABELS[kind].toLowerCase()} on ${node}.` });
      void qc.invalidateQueries({ queryKey: ["real-vs-injected"] });
    },
    onError: (e: Error) => setMessage({ ok: false, text: e.message }),
  });
  const clear = useMutation({
    mutationFn: () => api.clear(),
    onSuccess: (r) => setMessage({ ok: true, text: `Cleared ${r.cleared} fault${r.cleared === 1 ? "" : "s"}.` }),
    onError: (e: Error) => setMessage({ ok: false, text: e.message }),
  });
  const actingOn = !loaded ? "waiting for the data source" : live ? "Open5GS live lab" : simulation ? "Simulation" : sourceLabel;

  return (
    <GlassCard className="f1 inject-card" style={{ flex: 2.2, padding: "14px 18px" }} data-testid="fault-injection">
      <div className="row between center">
        <span className="t">{live ? "Fault injection · real lab" : "Fault injection"}<InfoTip term="fault_type" /><InfoTip term="severity" /></span>
        {live ? <Chip tone="rose">Real faults, lab only</Chip> : loaded && !simulation ? <Chip tone="gray">Off for this source</Chip> : <Chip tone="amber">Simulation only</Chip>}
      </div>
      <div className="sub" style={{ marginTop: 6 }} data-testid="acting-on">
        Acting on: <b className={live ? "ok" : "t2"}>{actingOn}</b>.
        {live && " With the Simulation source selected this panel injects simulated faults instead."}
        {loaded && !enabled && " Injection is off for this source."}
      </div>
      <div className="row" style={{ marginTop: 8, gap: 10 }}>
        <div style={{ flex: 1.4, minWidth: 0 }}>
          <label className="lab" htmlFor="ft">Fault type</label>
          <select id="ft" className="field" style={{ fontSize: 12 }} value={kind} disabled={!enabled} onChange={(e) => setKind(e.target.value as FaultType)}>
            {(Object.keys(FAULT_LABELS) as FaultType[]).map((k) => (
              <option key={k} value={k}>{FAULT_LABELS[k]}</option>
            ))}
          </select>
        </div>
        <div className="f1">
          <label className="lab" htmlFor="fn">Node</label>
          <select id="fn" className="field mono" value={node} disabled={!enabled} onChange={(e) => setNode(e.target.value)}>
            {NODE_IDS.map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </div>
        <div className="f1">
          <label className="lab" htmlFor="fd">Duration</label>
          <select id="fd" className="field mono" value={duration} disabled={!enabled} onChange={(e) => setDuration(+e.target.value)}>
            {DURATIONS.map((d) => (
              <option key={d} value={d}>{d} s</option>
            ))}
          </select>
        </div>
        <div className="f1">
          <label className="lab" htmlFor="fs">Severity <span className="mono">{sev.toFixed(1)}</span></label>
          <input id="fs" type="range" min={0.1} max={1} step={0.1} value={sev} disabled={!enabled} onChange={(e) => setSev(+e.target.value)} style={{ width: "100%", accentColor: "#8b5cf6", marginTop: 8 }} />
        </div>
      </div>
      <div className="tile" style={{ marginTop: 8, padding: "8px 11px" }} data-testid="fault-plan">
        <div className="sub">{live ? "What will run in the lab" : "What will run"}</div>
        <div className="mono" style={{ fontSize: 11.5, marginTop: 2 }}>
          {plan.data?.description ?? (plan.isError ? "The plan could not be loaded. Check that the backend is running." : "Loading…")}
        </div>
      </div>
      <div className="row center" style={{ marginTop: 10, gap: 8, flexWrap: "wrap" }}>
        <button className="btn" disabled={!enabled || inject.isPending} onClick={() => inject.mutate()}>{live ? "Inject real fault" : "Inject fault"}</button>
        <button className="btn2" disabled={!enabled || clear.isPending} onClick={() => clear.mutate()}>Clear faults</button>
        <span className="sub" style={{ marginLeft: "auto" }} data-testid="ground-truth-id">
          {saved ? `Ground truth saved as ${saved}` : simulation ? `Seed ${seed ?? "n/a"} · reproducible` : live ? "No fault injected yet" : "Injection is off: recorded data is replayed as captured"}
        </span>
      </div>
      {inject.isPending && live && <div role="status" className="sub" style={{ marginTop: 6 }}>Starting the fault in the lab…</div>}
      {message && (
        <div role={message.ok ? "status" : "alert"} className={message.ok ? "sub" : "bad"} style={{ marginTop: 8 }}>
          {message.text}
        </div>
      )}
      {live && (
        <div className="note" style={{ marginTop: 8 }}>
          The fault clears on its own after the chosen duration, or at once with Clear faults. The system never acts on the lab; remediation stays simulated.
        </div>
      )}
    </GlassCard>
  );
}

const seconds = (v: number | null | undefined) => (v == null ? "not yet" : `${v.toFixed(v < 10 ? 1 : 0)} s`);

function RealVersusInjected({ data }: { data: RealVsInjected }) {
  const gt = data.ground_truth!;
  const rows: [string, string][] = [
    ["Injected node", gt.node_id],
    ["Ranked source", data.ranked_source ? `${data.ranked_source}${data.injected_rank ? ` (injected is rank ${data.injected_rank})` : ""}` : "not ranked yet"],
    ["Fault to alert", seconds(data.fault_to_alert_s)],
    ["Alert to audit", seconds(data.alert_to_audit_s)],
  ];
  return (
    <DenseCard className="rvi" data-testid="real-vs-injected">
      <span className="t">Real versus injected<InfoTip term="source_open5gs_live" /></span>
      <div className="sub">{FAULT_LABELS[gt.fault_type]} · {gt.scenario_id} · {data.active ? "running" : "over"}</div>
      <table className="tbl" style={{ marginTop: 6 }}>
        <thead><tr><th>Item</th><th>Value</th></tr></thead>
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k}><td>{k}</td><td className="mono">{v}</td></tr>
          ))}
          <tr><td>Source</td><td><Chip tone="teal">{data.source_label}</Chip></td></tr>
        </tbody>
      </table>
    </DenseCard>
  );
}

function AlertsTable() {
  const all = useLive((s) => s.alerts);
  const incidents = useLive((s) => s.incidents);
  const current = useLive((s) => s.source);
  // alerts of another source are never listed under this source's mechanism and time
  const alerts = all.filter((a) => {
    const of = a.incident_id ? incidents[a.incident_id]?.source : undefined;
    return of === undefined || of === current;
  });
  const loaded = useLive((s) => s.loaded);
  const engine = useLive((s) => s.engine);
  const source = useLive((s) => s.source);
  const status: DataStatus = !loaded ? "loading" : alerts.length === 0 ? "empty" : "ready";
  return (
    <DenseCard style={{ flex: 1.1 }} className="alerts-card">
      <div className="row between center">
        <span className="t">Recent alerts<InfoTip term="severity" label="alert severity" /></span>
        <span className="sub">Mechanism: {engine?.mechanism ?? "n/a"} · {source === "simulation" ? "simulated time" : source === "open5gs_live" ? "wall clock" : "replay time"}</span>
      </div>
      <DataState
        status={status}
        emptyText={
          engine?.warming_up
            ? "Scoring is warming up. Alerts start once nodes have a baseline."
            : "No alerts. Every node is within its normal range."
        }
        onRetry={retryLoad}
        minHeight={120}
      >
        <div style={{ overflowX: "auto" }}>
        <table className="tbl" style={{ marginTop: 4 }} data-testid="alerts-table">
          <thead>
            <tr>
              <th>Time</th>
              <th>Node</th>
              <th>Severity</th>
              <th>Score</th>
              <th>Mechanism</th>
              <th>Incident</th>
            </tr>
          </thead>
          <tbody>
            {alerts.slice(0, 8).map((a) => (
              <tr key={a.id} data-alert={a.id}>
                <td className="mono">{hms(a.timestamp)}</td>
                <td className="mono">{a.node_id}</td>
                <td>
                  <Chip tone={a.severity === "fault" ? "rose" : "amber"}>
                    {a.severity === "fault" ? "Fault" : "Warning"}
                  </Chip>
                  {a.active === false && <span className="sub"> cleared</span>}
                </td>
                <td className="mono">{a.score.toFixed(2)}</td>
                <td>
                  <Chip tone="vio" mono>
                    {a.mechanism}
                  </Chip>
                </td>
                <td className="mono">
                  {a.incident_id ? (
                    <Link to={`/topology?incident=${a.incident_id}&node=${a.node_id}`}>{a.incident_id}</Link>
                  ) : (
                    "none"
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        </div>
      </DataState>
    </DenseCard>
  );
}

function TelemetryChart() {
  const ticks = useLive((s) => s.ticks);
  const label = useLive((s) => s.sourceLabel);
  const source = useLive((s) => s.source);
  const faults = useLive((s) => s.activeFaults);
  const status = useDataStatus();
  const [node, setNode] = useState("upf_1");
  const [metric, setMetric] = useState<ChartMetric>("latency_ms");
  const view = METRIC_VIEW[metric];
  const data = nodeSeries(ticks, node, metric);
  const minutes = Math.round((ticks.length * 5) / 60);
  const markers = faults.filter((f) => f.node_id === node && data.some((d) => d.ts === f.injected_at));

  return (
    <DenseCard style={{ flex: 1.6 }}>
      <div className="row between center">
        <span className="t">Live telemetry · <span className="mono">{node}</span><InfoTip term="data_source" /></span>
        <span className="sub">
          Source: {label}{source === "open5gs_live" ? " · Prometheus" : ""} · {view.label} in {view.unit} · 5 s interval · last {minutes || "<1"} min
        </span>
      </div>
      <div className="row center" style={{ marginTop: 8, gap: 8 }}>
        <label className="sr-only" htmlFor="cn">Chart node</label>
        <select id="cn" className="field mono" style={{ width: 110 }} value={node} onChange={(e) => setNode(e.target.value)}>
          {NODE_IDS.map((n) => (
            <option key={n}>{n}</option>
          ))}
        </select>
        <div className="tabs" role="tablist" aria-label="Chart metric">
          {(Object.keys(METRIC_VIEW) as ChartMetric[]).map((m) => (
            <button key={m} role="tab" aria-selected={metric === m} className={`tab${metric === m ? " on" : ""}`} onClick={() => setMetric(m)}>
              {METRIC_VIEW[m].label}
            </button>
          ))}
        </div>
      </div>
      <DataState status={status} emptyText="No telemetry yet. Waiting for the first frame." errorText="Telemetry could not be loaded. Check that the backend is running, then retry." onRetry={retryLoad} minHeight={230}>
        <div data-testid="telemetry-chart" style={{ width: "100%", height: 230, marginTop: 8 }}>
          <ResponsiveContainer width="100%" height="100%" minWidth={200} minHeight={200}>
            <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
              <CartesianGrid stroke="rgba(255,255,255,.08)" vertical={false} />
              <XAxis dataKey="ts" tickFormatter={hms} stroke="#b6b1d9" tick={{ fontSize: 11, fontFamily: "JetBrains Mono, monospace" }} minTickGap={48} />
              <YAxis stroke="#b6b1d9" tick={{ fontSize: 11, fontFamily: "JetBrains Mono, monospace" }} width={52} unit={` ${view.unit}`} domain={[0, "auto"]} />
              <Tooltip
                contentStyle={{ background: "#1a1638", border: "1px solid rgba(255,255,255,.12)", borderRadius: 8, fontSize: 12 }}
                labelFormatter={(l) => hms(String(l))}
                formatter={(v) => [`${Number(v).toFixed(view.digits)} ${view.unit}`, view.label]}
              />
              {markers.map((f) => (
                <ReferenceLine key={f.id ?? f.injected_at} x={f.injected_at} stroke="#fb7185" strokeDasharray="4 4" label={{ value: "injected", fill: "#fb7185", fontSize: 11 }} />
              ))}
              <RLine type="monotone" dataKey="value" stroke="#a78bfa" strokeWidth={2.2} dot={false} isAnimationActive={false} connectNulls={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      </DataState>
    </DenseCard>
  );
}

export default function Dashboard() {
  const ticks = useLive((s) => s.ticks);
  const faults = useLive((s) => s.activeFaults);
  const predictions = useLive((s) => s.predictions);
  const engine = useLive((s) => s.engine);
  const incidents = useLive((s) => s.incidents);
  const status = useDataStatus();
  const { incidentId } = useIncidentId();
  const tick = latestTick(ticks);
  const frames = tick?.frames ?? [];
  const nodesReporting = reporting(frames);

  const incident = incidents[incidentId ?? ""] ?? newestLiveIncident(incidents);
  const isLive = !!incident && incident.status !== "resolved" && incident.status !== "closed";
  const topNode = isLive ? (topOf(incident!.localisation) ?? incident!.node_id) : null;
  const topPred = topNode ? predictions[topNode] : undefined;
  // During an incident the hero tiles show the ranked source node, as on PDF page 1; healthy, the mean of all nodes.
  // A source node that is not reporting shows n/a under its own name, never another node's values.
  const tileNode = topNode;
  const tileFrames = tileNode ? frames.filter((f) => f.node_id === tileNode) : frames;
  const overall = maxScore(predictions, NODE_IDS);
  const heroScore = isLive
    ? (topPred?.score ?? incident!.prediction?.score ?? overall?.score ?? null)
    : (overall?.score ?? null);
  const heroPred = isLive ? (topPred ?? incident!.prediction) : undefined;
  // the prediction behind the number on screen, which on a healthy network is the highest node
  const shownPred = heroPred ?? (overall ? predictions[overall.node] : undefined);
  const mechanism = shownPred?.mechanism ?? engine?.mechanism; // unknown until the backend says
  const warming = !!engine?.warming_up && Object.keys(predictions).length === 0;
  const heroSlice = topNode ? (frames.find((f) => f.node_id === topNode)?.slice_id ?? "eMBB") : "eMBB";
  const sliceIds = new Set(nodesOfSlice(heroSlice));
  const twinNodes = liveNodes(predictions).filter((n) => sliceIds.has(n.id));
  const twin = useTwinView("3d");
  const { node: selectedNode, select: selectNode } = useSelectedNode(topNode ?? "upf_1");
  const versus = useRealVsInjected();
  const riskColour =
    heroScore == null ? "#b6b1d9" : heroScore >= 0.6 ? "#fb7185" : heroScore >= 0.35 ? "#fcd34d" : "#f1efff";

  return (
    <>
      <div className="row" style={{ minHeight: 392 }}>
        <section className="f1 col" style={{ padding: "6px 4px", gap: 12 }} aria-label="Summary" data-latest-frame={tick?.ts ?? ""}>
          <div className="row" style={{ gap: 8 }}>
            {isLive ? (
              <Chip tone="rose">{`Incident ${incident!.id} · ${incident!.status}`}</Chip>
            ) : warming ? (
              <Chip tone="gray">Scoring warming up</Chip>
            ) : (
              <Chip tone="teal">No active incident</Chip>
            )}
            {versus && <Chip tone="teal">Real lab fault</Chip>}
            {faults.length > 0 && (
              <Chip tone="amber">{`Injected fault running on ${faults.map((f) => f.node_id).join(", ")}`}</Chip>
            )}
          </div>
          {incident && <IncidentProgress incident={incident} />}
          <h1
            style={{ fontSize: 42, lineHeight: 1.08, fontWeight: 500, letterSpacing: "-.02em", margin: 0 }}
            data-testid="hero-title"
          >
            {isLive ? incident!.title : warming ? "Learning normal behaviour" : "All systems nominal"}
            <br />
            <span style={{ fontWeight: 300, color: "#cfc9f5" }}>
              {status === "ready" || status === "disconnected"
                ? `${nodesReporting} of 12 nodes reporting`
                : "Waiting for telemetry"}
            </span>
          </h1>
          <div style={{ display: "flex", alignItems: "flex-end", gap: 14 }}>
            <div
              data-testid="risk"
              style={{ fontSize: 92, lineHeight: 0.9, fontWeight: 700, letterSpacing: "-.04em", color: riskColour }}
            >
              {heroScore == null ? "n/a" : heroScore.toFixed(2)}
            </div>
            <div className="note" style={{ paddingBottom: 8 }}>
              <div className="row" style={{ gap: 6, marginBottom: 6 }}>
                {mechanism ? (
                  <span>
                    <Chip tone="vio" mono>
                      {mechanism}
                    </Chip>
                    <InfoTip term={termFor(mechanism, "mechanism")} />
                  </span>
                ) : (
                  <Chip tone="gray">Mechanism not reported yet</Chip>
                )}
                <CalibrationChip pred={shownPred} />
                <InfoTip term="risk" live={explainRisk(heroScore, isLive ? topNode : overall?.node, mechanism)} />
              </div>
              {intervalText(heroPred) && (
                <div className="mono" data-testid="interval" style={{ marginBottom: 6 }}>
                  {intervalText(heroPred)}
                  <InfoTip term="conformal_interval" live={explainInterval(heroPred)} />
                </div>
              )}
              {heroScore == null
                ? warming
                  ? `Fault risk: warming up (${engine?.scored_nodes ?? 0} of ${engine?.total_nodes ?? 12} nodes scored).`
                  : "Fault risk: not scored."
                : isLive
                  ? topPred
                    ? `Fault-classification risk of ${topNode}, the top ranked source. Not a forecast.`
                    : `Last fault-classification risk recorded for this incident. ${topNode} is not being scored right now. Not a forecast.`
                  : `Highest node risk right now${overall ? ` (${overall.node})` : ""}. Not a forecast.`}
            </div>
          </div>
          <DataState
            status={status}
            emptyText="No telemetry yet. Waiting for the first frame."
            errorText="Telemetry could not be loaded. Check that the backend is running, then retry."
            onRetry={retryLoad}
            minHeight={90}
          >
            <div className="row" style={{ gap: 10 }} data-testid="hero-tiles" data-node={tileNode ?? "mean"}>
              <div className="f1">
                <MetricTile
                  label={tileNode ? `Latency · ${tileNode}` : "Latency, mean of nodes"}
                  info={<InfoTip term="latency_ms" />}
                  value={fmt(mean(tileFrames, "latency_ms"), "latency_ms")}
                  unit="ms"
                />
              </div>
              <div className="f1">
                <MetricTile
                  label={tileNode ? `Packet loss · ${tileNode}` : "Packet loss, mean"}
                  info={<InfoTip term="packet_loss" />}
                  value={fmt(mean(tileFrames, "packet_loss"), "packet_loss")}
                  unit="%"
                />
              </div>
              <div className="f1">
                <MetricTile
                  label={tileNode ? `Throughput · ${tileNode}` : "Throughput, mean per node"}
                  info={<InfoTip term="throughput_mbps" />}
                  value={fmt(mean(tileFrames, "throughput_mbps"), "throughput_mbps")}
                  unit="Mbps"
                />
              </div>
            </div>
          </DataState>
        </section>
        <GlassCard className="f1" style={{ flex: 1.25 }}>
          <div className="row between">
            <span className="t">Digital twin · {heroSlice} slice<InfoTip term="digital_twin" /></span>
            <span className="sub">Visual state, not a protocol simulator</span>
          </div>
          <Twin view={twin.view} notice={twin.notice} onFallback={twin.fallback} nodes={twinNodes} selected={selectedNode} onSelect={selectNode} overlay={{ source: isLive ? topNode : null }} variant="slice" />
          <div className="sub">Click a node to select it. <Link to={`/topology${incidentId ? `?incident=${incidentId}` : ""}`}>Open full twin</Link></div>
        </GlassCard>
      </div>

      <div className="row">
        {SLICES.map((name) => {
          const sliceFrames = frames.filter((f) => f.slice_id === name);
          const lat = mean(sliceFrames, "latency_ms");
          const spark = normalise(sliceSeries(ticks, name, "latency_ms"));
          const risk = maxScore(predictions, nodesOfSlice(name));
          const st = statusOf(risk?.score);
          return (
            <DenseCard key={name} className="f1">
              <div className="row between">
                <span className="t">{name}<InfoTip term="slice" label={`${name} slice`} /></span>
                {risk ? (
                  <Chip tone={riskTone(risk.score)}>{`${STATUS_LABEL[st]} · risk ${risk.score.toFixed(2)}`}</Chip>
                ) : (
                  <Chip tone="gray">{warming ? "Risk not scored yet" : "No prediction"}</Chip>
                )}
              </div>
              <DataState status={status} emptyText="No frames for this slice yet." onRetry={retryLoad} minHeight={90}>
                <div className="big mono" style={{ marginTop: 8 }}>
                  {fmt(lat, "latency_ms")}
                  <span className="sub"> ms mean latency</span>
                </div>
                <div className="sub">
                  {reporting(sliceFrames)} of 4 nodes reporting{risk ? ` · highest risk ${risk.node} · ${predictions[risk.node].mechanism}` : ""}
                </div>
                <svg viewBox="0 0 200 40" width="100%" style={{ marginTop: 10 }} aria-hidden="true">
                  {spark.length > 1 && (
                    <Line
                      values={spark}
                      w={200}
                      h={34}
                      color={st === "fault" ? "#fb7185" : st === "warn" ? "#fcd34d" : "#a78bfa"}
                    />
                  )}
                </svg>
              </DataState>
            </DenseCard>
          );
        })}
        <FaultInjection />
      </div>

      <div className={`row bottom-row${versus ? " three" : ""}`} style={{ minHeight: 330 }}>
        <AlertsTable />
        <TelemetryChart />
        {versus && <RealVersusInjected data={versus} />}
      </div>
    </>
  );
}
