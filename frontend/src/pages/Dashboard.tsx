import { useState } from "react";
import { useIncidentId } from "../components/Layout";
import { IsoSlice } from "../components/IsoTwin";
import { Chip, DenseCard, GlassCard, Line, MetricTile, riskTone } from "../components/ui";
import { DataState } from "../components/DataState";
import { ALERTS_HEALTHY, getIncident, SLICES, SLICES_HEALTHY } from "../mocks";
import type { Alert } from "../api/types";

const hms = (iso: string) => iso.slice(11, 19);

function FaultInjection({ onInject, onClear }: { onInject: () => void; onClear: () => void }) {
  const [sev, setSev] = useState(0.7);
  return (
    <GlassCard className="f1" style={{ flex: 1.5, padding: "14px 18px" }}>
      <div className="row between center">
        <span className="t">Fault injection</span>
        <Chip tone="amber">Simulation only</Chip>
      </div>
      <div className="row" style={{ marginTop: 10 }}>
        <div style={{ flex: 1.5, minWidth: 0 }}>
          <label className="lab" htmlFor="ft">Fault type</label>
          <select id="ft" className="field" style={{ fontSize: 12 }} defaultValue="upf_congestion">
            <option value="upf_congestion">UPF congestion</option>
            <option value="router_overload">Router overload</option>
            <option value="gnb_radio_degradation">gNB radio degradation</option>
            <option value="app_service_overload">App service overload</option>
            <option value="link_degradation">Link degradation</option>
          </select>
        </div>
        <div className="f1">
          <label className="lab" htmlFor="fn">Node</label>
          <select id="fn" className="field mono" defaultValue="upf_1">
            {["gnb_1", "router_1", "upf_1", "app_1", "upf_2", "upf_3"].map((n) => (
              <option key={n}>{n}</option>
            ))}
          </select>
        </div>
        <div className="f1">
          <label className="lab" htmlFor="fs">Severity <span className="mono">{sev.toFixed(1)}</span></label>
          <input id="fs" type="range" min={0.1} max={1} step={0.1} value={sev} onChange={(e) => setSev(+e.target.value)} style={{ width: "100%", accentColor: "#8b5cf6", marginTop: 8 }} />
        </div>
      </div>
      <div className="row center" style={{ marginTop: 12 }}>
        <button className="btn" onClick={onInject}>Inject fault</button>
        <button className="btn2" onClick={onClear}>Clear faults</button>
        <span className="sub" style={{ marginLeft: "auto" }}>Seed 42 · reproducible</span>
      </div>
    </GlassCard>
  );
}

function AlertsTable({ alerts }: { alerts: Alert[] }) {
  return (
    <DenseCard style={{ flex: 1.1 }}>
      <div className="t">Recent alerts</div>
      <DataState status={alerts.length ? "ready" : "empty"} emptyText="No alerts yet. Inject a fault to see one." minHeight={80}>
        <table className="tbl" style={{ marginTop: 6 }}>
          <thead><tr><th>Time</th><th>Node</th><th>Alert</th><th>Risk</th></tr></thead>
          <tbody>
            {alerts.map((a) => (
              <tr key={a.id}>
                <td className="mono">{hms(a.timestamp)}</td>
                <td className="mono">{a.node_id}</td>
                <td>{a.message}</td>
                <td><Chip tone={riskTone(a.score)}>{a.score.toFixed(2)}</Chip></td>
              </tr>
            ))}
          </tbody>
        </table>
      </DataState>
    </DenseCard>
  );
}

function TelemetryChart({ healthy }: { healthy: boolean }) {
  const flat = (v: number) => Array.from({ length: 14 }, (_, i) => v + ((i * 7) % 5) / 200);
  const lat = healthy ? flat(0.15) : [0.15, 0.16, 0.15, 0.17, 0.16, 0.2, 0.3, 0.5, 0.75, 0.9, 0.95, 0.94, 0.93, 0.95];
  const loss = healthy ? flat(0.08) : [0.1, 0.1, 0.11, 0.1, 0.12, 0.14, 0.2, 0.3, 0.45, 0.55, 0.6, 0.62, 0.6, 0.62];
  const tput = healthy ? flat(0.8) : [0.8, 0.8, 0.82, 0.8, 0.78, 0.74, 0.62, 0.45, 0.3, 0.22, 0.2, 0.2, 0.21, 0.2];
  return (
    <DenseCard style={{ flex: 1.6 }}>
      <div className="row between"><span className="t">Live telemetry · {healthy ? "slice_1 average" : "upf_1"}</span><span className="sub">Source: simulation · 5 s interval · last 10 min</span></div>
      <svg viewBox="0 0 700 230" width="100%" style={{ marginTop: 8 }} role="img" aria-label="Telemetry chart: latency, packet loss, throughput">
        <g stroke="rgba(255,255,255,.08)">
          {[20, 75, 130, 185].map((y) => <line key={y} x1={40} y1={y} x2={690} y2={y} />)}
        </g>
        <g transform="translate(40,20)">
          <Line values={lat} w={650} h={165} color="#fb7185" />
          <Line values={loss} w={650} h={165} color="#fcd34d" />
          <Line values={tput} w={650} h={165} color="#5eead4" />
        </g>
        <g fill="#b6b1d9" fontSize={11} fontFamily="JetBrains Mono, monospace">
          <text x={0} y={24}>100</text><text x={8} y={79}>75</text><text x={8} y={134}>50</text><text x={8} y={189}>25</text>
          <text x={40} y={214}>13:51</text><text x={330} y={214}>13:56</text><text x={640} y={214}>14:00</text>
        </g>
      </svg>
      <div className="row" style={{ gap: 18, marginTop: 2 }}>
        <span className="sub"><b className="bad">━</b> Latency (ms)</span>
        <span className="sub"><b className="warn">━</b> Packet loss (%)</span>
        <span className="sub"><b className="ok">━</b> Throughput (Mbps, scaled)</span>
      </div>
    </DenseCard>
  );
}

export default function Dashboard() {
  const { incidentId, select } = useIncidentId();
  const inc = getIncident(incidentId);
  const healthy = !inc;
  const slices = healthy ? SLICES_HEALTHY : SLICES;
  const p = inc?.prediction;
  const twinNodes = [
    { id: "gnb_1", status: "nom" as const },
    { id: "router_1", status: "nom" as const },
    { id: "upf_1", status: healthy ? ("nom" as const) : ("fault" as const) },
    { id: "app_1", status: healthy ? ("nom" as const) : ("warn" as const) },
  ];
  return (
    <>
      <div className="row" style={{ minHeight: 392 }}>
        <section className="f1 col" style={{ padding: "6px 4px", gap: 12 }} aria-label="Summary">
          {healthy ? (
            <>
              <div><Chip tone="teal">No active incident</Chip></div>
              <h1 style={{ fontSize: 42, lineHeight: 1.08, fontWeight: 500, letterSpacing: "-.02em", margin: 0 }}>
                All systems nominal
                <br />
                <span style={{ fontWeight: 300, color: "#cfc9f5" }}>12 of 12 nodes reporting</span>
              </h1>
              <div style={{ display: "flex", alignItems: "flex-end", gap: 14 }}>
                <div style={{ fontSize: 92, lineHeight: 0.9, fontWeight: 700, letterSpacing: "-.04em", color: "#5eead4" }}>0.08</div>
                <div className="note" style={{ paddingBottom: 8 }}>Highest fault risk<br />No node above threshold<br /><span style={{ color: "#a5b4fc" }}>temporal_gru</span></div>
              </div>
              <div className="row" style={{ gap: 10 }}>
                <div className="f1"><MetricTile label="Latency" value="18" unit="ms" tone="ok" /></div>
                <div className="f1"><MetricTile label="Packet loss" value="0.5" unit="%" tone="ok" /></div>
                <div className="f1"><MetricTile label="Throughput" value="80" unit="Mbps" tone="ok" /></div>
              </div>
            </>
          ) : (
            <>
              <div><Chip tone="rose">Active incident {inc.id}</Chip></div>
              <h1 style={{ fontSize: 42, lineHeight: 1.08, fontWeight: 500, letterSpacing: "-.02em", margin: 0 }}>
                UPF congestion
                <br />
                <span style={{ fontWeight: 300, color: "#cfc9f5" }}>on {inc.node_id}, slice 1</span>
              </h1>
              <div style={{ display: "flex", alignItems: "flex-end", gap: 14 }}>
                <div data-testid="risk" style={{ fontSize: 92, lineHeight: 0.9, fontWeight: 700, letterSpacing: "-.04em", background: "linear-gradient(120deg,#fb7185,#fcd34d)", WebkitBackgroundClip: "text", color: "transparent" }}>
                  {p?.score.toFixed(2)}
                </div>
                <div className="note" style={{ paddingBottom: 8 }}>
                  Fault risk<br />
                  {p?.interval ? `90% interval ${p.interval.lower.toFixed(2)} to ${p.interval.upper.toFixed(2)}` : "Calibration unavailable"}
                  <br />
                  <span style={{ color: "#a5b4fc" }}>{p?.mechanism} · {p?.calibration_status}</span>
                </div>
              </div>
              <div className="row" style={{ gap: 10 }}>
                <div className="f1"><MetricTile label="Latency" value="94" unit="ms" tone="bad" /></div>
                <div className="f1"><MetricTile label="Packet loss" value="8" unit="%" tone="warn" /></div>
                <div className="f1"><MetricTile label="Throughput" value="38" unit="Mbps" tone="bad" /></div>
              </div>
            </>
          )}
        </section>
        <GlassCard className="f1" style={{ flex: 1.25 }}>
          <div className="row between"><span className="t">Digital twin · slice_1</span><span className="sub">Visual state, not a protocol simulator</span></div>
          <IsoSlice nodes={twinNodes} />
        </GlassCard>
      </div>

      <div className="row">
        {slices.map((s) => (
          <DenseCard key={s.id} className="f1">
            <div className="row between"><span className="t">{s.name}</span><Chip tone={s.tone}>{s.label}</Chip></div>
            <div className="big mono" style={{ marginTop: 8 }}>{s.risk.toFixed(2)}<span className="sub"> risk</span></div>
            <div className="sub">{s.latency} ms · 4 of 4 nodes reporting</div>
            <svg viewBox="0 0 200 40" width="100%" style={{ marginTop: 10 }} aria-hidden="true"><Line values={s.spark} w={200} h={34} color={s.color} /></svg>
          </DenseCard>
        ))}
        <FaultInjection onInject={() => select("INC-001")} onClear={() => select(null)} />
      </div>

      <div className="row" style={{ minHeight: 330 }}>
        <AlertsTable alerts={healthy ? ALERTS_HEALTHY : (inc.alerts ?? [])} />
        <TelemetryChart healthy={healthy} />
      </div>
    </>
  );
}
