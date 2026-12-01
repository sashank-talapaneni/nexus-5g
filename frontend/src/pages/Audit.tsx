import { useState } from "react";
import { Chip, DenseCard, Tabs } from "../components/ui";

type Tab = "offline" | "live";

/** Targets from DECISIONS.md Part 4. No benchmark has been run yet (Stage 7), so no result is shown. */
const KPIS: [string, string][] = [
  ["Detection F1", "≥ 0.85"],
  ["Localisation top-1", "≥ 0.80"],
  ["Interval coverage", "87 to 93%"],
  ["Diagnosis accuracy", "≥ 0.80"],
  ["Safety cases correct", "all"],
  ["Forecast vs persistence", "≥ 10% better"],
  ["Time to alert", "≤ 5 s"],
  ["Incident to audit", "≤ 15 s"],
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
        {KPIS.map(([l, target]) => (
          <DenseCard key={l}>
            <div className="sub">{l}</div>
            <div className="row between" style={{ alignItems: "baseline" }}>
              <span className="big mono">n/a</span>
              <Chip tone="gray">Not measured · target {target}</Chip>
            </div>
          </DenseCard>
        ))}
      </div>
      <div className="row" style={{ minHeight: 160 }}>
        <DenseCard className="f1">
          <div className="t">Ablation: detection F1</div>
          <p className="note" style={{ marginTop: 8 }}>No benchmark has been run yet. Results from held-out scenarios appear here after Stage 7.</p>
        </DenseCard>
        <DenseCard className="f1">
          <div className="t">Safety gate benchmark</div>
          <p className="note" style={{ marginTop: 8 }}>Not run yet. Planned: at least 4 violation cases per constraint and 8 valid cases.</p>
        </DenseCard>
      </div>
    </>
  );
}

function Live() {
  const tiles: [string, string][] = [
    ["Ingestion rate", "frames per second"],
    ["Fault-to-alert latency", "s, last injection"],
    ["WebSocket clients", "connected"],
    ["App CPU", "% of one core"],
    ["App memory", "MB resident"],
    ["Last frame age", "s"],
  ];
  return (
    <div style={{ display: "grid", gridTemplateColumns: "repeat(3,minmax(0,1fr))", gap: 12 }}>
      {tiles.map(([l, u]) => (
        <DenseCard key={l}>
          <div className="sub">{l}</div>
          <div className="big mono">n/a<span className="sub"> {u}</span></div>
          <div className="note" style={{ marginTop: 6 }}>Not connected yet. Live process statistics arrive with the data pipeline (Stage 1) and are never mixed with offline benchmarks.</div>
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
