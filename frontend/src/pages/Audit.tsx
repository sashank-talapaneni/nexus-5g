import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AuditDecision } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import { useIncidentId } from "../components/Layout";
import { Chip, DenseCard, Pass, Tabs } from "../components/ui";
import { useLive } from "../live/store";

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

const FAULT_LABEL: Record<string, string> = {
  congestion: "Congestion",
  cpu_overload: "CPU overload",
  packet_loss: "Packet loss",
  vnf_degradation: "VNF degradation",
  latency_spike: "Latency spike",
};
const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false });

interface Row {
  key: string;
  incident: string;
  time: string;
  fault: string;
  node: string;
  mech: string;
  label: string;
  decision: "permitted" | "escalated" | "pending";
  reason: string;
}

function downloadJson(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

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

/** One stored decision with its six checks and the audit events behind it. */
function AuditRecord({ decision }: { decision: AuditDecision }) {
  const events = useQuery({
    queryKey: ["audit-events", decision.incident_id, decision.id],
    queryFn: () => api.auditEvents(decision.incident_id),
  });
  const permitted = decision.decision === "permitted";
  return (
    <DenseCard data-testid="audit-record">
      <div className="row between center">
        <span className="t">Audit record {decision.id} · {decision.incident_id}</span>
        <Chip tone={permitted ? "teal" : "amber"}>{permitted ? "Permitted for simulation" : "Escalated to human review"}</Chip>
      </div>
      <div className="note" style={{ marginTop: 6 }}>
        {decision.diagnosis.root_cause} · {decision.diagnosis_label} · action <span className="mono">{decision.action}</span> · {decision.reason}
      </div>
      <div className="row" style={{ marginTop: 8, alignItems: "flex-start" }}>
        <table className="tbl f1">
          <thead><tr><th>Check</th><th>Value</th><th>Limit</th><th></th></tr></thead>
          <tbody>
            {decision.constraints.map((c) => (
              <tr key={c.name}>
                <td title={c.reason}>{c.name}</td>
                <td className="mono">{String(c.value)}</td>
                <td className="mono">{String(c.limit)}</td>
                <td><Pass ok={c.passed} /></td>
              </tr>
            ))}
          </tbody>
        </table>
        <div className="f1">
          <div className="sub">Events, oldest first</div>
          <ul className="note" style={{ margin: "4px 0 0", paddingLeft: 16 }}>
            {[...(events.data?.events ?? [])].reverse().map((e) => (
              <li key={e.id}>
                <span className="mono">{clock(e.timestamp)}</span> {e.event_type.replace(/_/g, " ")}: {e.summary}
              </li>
            ))}
          </ul>
        </div>
      </div>
    </DenseCard>
  );
}

function History() {
  const [fault, setFault] = useState("all");
  const [decision, setDecision] = useState("all");
  const [exportError, setExportError] = useState<string | null>(null);
  const { incidentId } = useIncidentId();
  const incidents = useLive((s) => s.incidents);
  const q = useQuery({ queryKey: ["decisions"], queryFn: () => api.decisions(), refetchInterval: 4000 });

  const decided = q.data?.decisions ?? [];
  const rows: Row[] = decided.map((d) => ({
    key: d.id,
    incident: d.incident_id,
    time: clock(d.timestamp),
    fault: d.fault_type ? FAULT_LABEL[d.fault_type] : "Unknown",
    node: d.node_id,
    mech: d.mechanism ?? "n/a",
    label: d.diagnosis_label,
    decision: d.decision,
    reason: d.reason,
  }));
  const decidedIds = new Set(decided.map((d) => d.incident_id));
  for (const inc of Object.values(incidents)) {
    if (decidedIds.has(inc.id)) continue;
    rows.push({
      key: inc.id,
      incident: inc.id,
      time: clock(inc.opened_at),
      fault: "Not diagnosed yet",
      node: inc.node_id,
      mech: inc.prediction?.mechanism ?? "n/a",
      label: "n/a",
      decision: "pending",
      reason: inc.status === "resolved" ? "Cleared before diagnosis" : "Waiting for the diagnosis",
    });
  }
  rows.sort((a, b) => (a.key < b.key ? 1 : -1));
  const faults = Array.from(new Set(rows.map((r) => r.fault)));
  const shown = rows.filter(
    (r) => (fault === "all" || r.fault === fault) && (decision === "all" || r.decision === decision),
  );
  const status: DataStatus = q.isPending
    ? "loading"
    : q.isError && rows.length === 0
      ? "error"
      : rows.length === 0
        ? "empty"
        : "ready";
  const selected = decided.find((d) => d.incident_id === incidentId);

  const exportJson = async () => {
    setExportError(null);
    try {
      downloadJson("nexus-audit-export.json", await api.auditExport());
    } catch (e) {
      setExportError((e as Error).message);
    }
  };
  return (
    <>
      <DenseCard>
        <div className="row between center">
          <span className="t">Incident history and decisions</span>
          <div className="row center" style={{ gap: 8 }}>
            <select aria-label="Filter by fault" className="field" style={{ padding: "6px 12px", width: "auto" }} value={fault} onChange={(e) => setFault(e.target.value)}>
              <option value="all">Filter: all faults</option>
              {faults.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <select aria-label="Filter by decision" className="field" style={{ padding: "6px 12px", width: "auto" }} value={decision} onChange={(e) => setDecision(e.target.value)}>
              <option value="all">All decisions</option>
              <option value="permitted">Permitted</option>
              <option value="escalated">Escalated</option>
            </select>
            <button className="btn2 sm" onClick={exportJson}>Export JSON</button>
          </div>
        </div>
        {exportError && <div className="bad" role="alert">{exportError}</div>}
        <DataState
          status={status}
          emptyText="No incidents yet. Inject a fault on the Dashboard to create one."
          errorText="The audit trail could not be loaded. Check that the backend is running, then retry."
          onRetry={() => void q.refetch()}
          minHeight={120}
        >
          <table className="tbl" style={{ marginTop: 4 }} data-testid="audit-table">
            <thead><tr><th>Incident</th><th>Time</th><th>Fault</th><th>Node</th><th>Mechanism</th><th>Diagnosis</th><th>Decision</th><th>Reason</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key} data-incident={r.incident} data-decision={r.decision} style={r.incident === incidentId ? { background: "rgba(139,92,246,.12)" } : undefined}>
                  <td className="mono"><Link to={`/audit?incident=${r.incident}`}>{r.incident}</Link></td>
                  <td className="mono">{r.time}</td>
                  <td>{r.fault}</td>
                  <td className="mono">{r.node}</td>
                  <td><Chip tone={r.mech === "heuristic_fallback" ? "amber" : "vio"} mono>{r.mech}</Chip></td>
                  <td><Chip tone="gray">{r.label}</Chip></td>
                  <td>
                    <Chip tone={r.decision === "permitted" ? "teal" : r.decision === "escalated" ? "amber" : "gray"}>
                      {r.decision === "permitted" ? "Permitted" : r.decision === "escalated" ? "Escalated" : "Pending"}
                    </Chip>
                  </td>
                  <td className="sub">{r.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <div className="note" style={{ marginTop: 6 }}>No rows match this filter.</div>}
        </DataState>
      </DenseCard>
      {selected && <AuditRecord decision={selected} />}
    </>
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
