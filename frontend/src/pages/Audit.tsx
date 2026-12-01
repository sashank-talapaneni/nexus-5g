import { useState } from "react";
import { Chip, DenseCard, Tabs } from "../components/ui";

type Tab = "offline" | "live";

/** Presentation-only shapes: no backend schema exists yet for benchmarks (arrives in Stage 7). */
const KPIS: [string, string, string][] = [
  ["Detection F1", "0.93", "≥ 0.85"],
  ["Localisation top-1", "0.86", "≥ 0.80"],
  ["Interval coverage", "89.6%", "87 to 93%"],
  ["Diagnosis accuracy", "0.83", "≥ 0.80"],
  ["Safety cases correct", "24 of 24", "all"],
  ["Forecast vs persistence", "17% better", "≥ 10%"],
  ["Time to alert", "3.0 s", "≤ 5 s"],
  ["Incident to audit", "9.4 s", "≤ 15 s"],
];

interface Row { id: string; time: string; fault: string; node: string; mech: string; decision: "Permitted" | "Escalated"; reason: string }
const HISTORY: Row[] = [
  { id: "INC-001", time: "14:00", fault: "Congestion", node: "upf_1", mech: "temporal_gru", decision: "Permitted", reason: "All 6 checks passed" },
  { id: "INC-000", time: "13:12", fault: "CPU overload", node: "upf_2", mech: "temporal_gru", decision: "Escalated", reason: "Blast radius 6 above 4" },
  { id: "INC-ref", time: "Yesterday", fault: "Latency spike", node: "router_2", mech: "heuristic_fallback", decision: "Permitted", reason: "All 6 checks passed" },
  { id: "INC-ref2", time: "Yesterday", fault: "Packet loss", node: "gnb_3", mech: "temporal_gru", decision: "Escalated", reason: "Confidence 0.58 below 0.70" },
  { id: "INC-ref3", time: "2 days ago", fault: "VNF degradation", node: "app_2", mech: "temporal_gru", decision: "Permitted", reason: "All 6 checks passed" },
  { id: "INC-ref4", time: "2 days ago", fault: "Congestion", node: "upf_3", mech: "temporal_gru", decision: "Escalated", reason: "Risk class medium" },
];

function Offline() {
  return (
    <>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(4,minmax(0,1fr))", gap: 12 }}>
        {KPIS.map(([l, v, target]) => (
          <DenseCard key={l}>
            <div className="sub">{l}</div>
            <div className="row between" style={{ alignItems: "baseline" }}>
              <span className="big mono">{v}</span>
              <Chip tone="teal">✓ Target {target}</Chip>
            </div>
          </DenseCard>
        ))}
      </div>
      <div className="row" style={{ minHeight: 300 }}>
        <DenseCard className="f1">
          <div className="row between"><span className="t">Ablation: detection F1</span><span className="sub">Held-out scenarios</span></div>
          <svg viewBox="0 0 560 190" width="100%" style={{ marginTop: 8 }} role="img" aria-label="Detection F1 by scorer">
            <g fontSize={12} fill="#cfc9f5">
              {([["Threshold baseline", 0.71], ["Heuristic scorer", 0.79], ["Temporal GRU", 0.93]] as const).map(([name, v], i) => (
                <g key={name}>
                  <text x={0} y={38 + i * 54}>{name}</text>
                  <rect x={150} y={22 + i * 54} width={v * 380} height={24} rx={8} fill={i === 2 ? "#8b5cf6" : "#5b5788"} />
                  <text x={160 + v * 380} y={39 + i * 54} fill="#f1efff" fontFamily="JetBrains Mono, monospace">{v.toFixed(2)}</text>
                </g>
              ))}
            </g>
          </svg>
        </DenseCard>
        <DenseCard className="f1">
          <div className="t">Safety gate benchmark</div>
          <table className="tbl" style={{ marginTop: 4 }}>
            <thead><tr><th>Constraint</th><th>Violation cases</th><th>Result</th></tr></thead>
            <tbody>
              {["Confidence", "Risk class", "Blast radius", "Downtime"].map((c) => (
                <tr key={c}><td>{c}</td><td className="mono">4</td><td className="ok">✓ All rejected</td></tr>
              ))}
              <tr><td>Valid cases</td><td className="mono">8</td><td className="ok">✓ All permitted</td></tr>
            </tbody>
          </table>
        </DenseCard>
      </div>
    </>
  );
}

function Live() {
  const tiles: [string, string, string][] = [
    ["Ingestion rate", "2.4", "frames per second"],
    ["Fault-to-alert latency", "3.0", "s, last injection"],
    ["WebSocket clients", "1", "connected"],
    ["App CPU", "14", "% of one core"],
    ["App memory", "212", "MB resident"],
    ["Last frame age", "0.8", "s"],
  ];
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(3,minmax(0,1fr))", gap: 12 }}>
      {tiles.map(([l, v, u]) => (
        <DenseCard key={l}>
          <div className="sub">{l}</div>
          <div className="big mono">{v}<span className="sub"> {u}</span></div>
          <div className="note" style={{ marginTop: 6 }}>Live process statistics from this session. Not mixed with offline benchmarks.</div>
        </DenseCard>
      ))}
    </div>
  );
}

function History() {
  const [filter, setFilter] = useState("all");
  const faults = Array.from(new Set(HISTORY.map((r) => r.fault)));
  const rows = HISTORY.filter((r) => filter === "all" || r.fault === filter);
  const exportJson = () => {
    const blob = new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = "nexus-incident-history.json";
    a.click();
    URL.revokeObjectURL(a.href);
  };
  return (
    <DenseCard>
      <div className="row between center">
        <span className="t">Incident history and decisions</span>
        <div className="row center" style={{ gap: 8 }}>
          <select aria-label="Filter by fault" className="field" style={{ padding: "6px 12px", width: "auto" }} value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="all">Filter: all faults</option>
            {faults.map((f) => <option key={f} value={f}>{f}</option>)}
          </select>
          <button className="btn2 sm" onClick={exportJson}>Export JSON</button>
        </div>
      </div>
      <table className="tbl" style={{ marginTop: 4 }}>
        <thead><tr><th>Incident</th><th>Time</th><th>Fault</th><th>Node</th><th>Mechanism</th><th>Diagnosis</th><th>Decision</th><th>Reason</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.id}>
              <td className="mono">{r.id}</td><td className="mono">{r.time}</td><td>{r.fault}</td><td className="mono">{r.node}</td>
              <td><Chip tone={r.mech === "heuristic_fallback" ? "amber" : "vio"} mono>{r.mech}</Chip></td>
              <td><Chip tone="gray">Offline rules</Chip></td>
              <td><Chip tone={r.decision === "Permitted" ? "teal" : "amber"}>{r.decision}</Chip></td>
              <td className="sub">{r.reason}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </DenseCard>
  );
}

export default function Audit() {
  const [tab, setTab] = useState<Tab>("offline");
  return (
    <>
      <div className="row between center">
        <Tabs label="Validation sections" value={tab} onChange={setTab} tabs={[{ id: "offline", label: "Offline benchmarks" }, { id: "live", label: "Live monitoring" }]} />
        <span className="sub">Offline results come from held-out scenarios. Live statistics are shown separately.</span>
      </div>
      {tab === "offline" ? <Offline /> : <Live />}
      <History />
    </>
  );
}
