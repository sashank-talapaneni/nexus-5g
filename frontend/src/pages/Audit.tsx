import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AuditDecision } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import { useIncidentId } from "../components/Layout";
import { Chip, DenseCard, Pass, Tabs } from "../components/ui";
import { InfoTip } from "../components/InfoTip";
import { useLive } from "../live/store";
import { AblationsTab } from "./AuditAblations";
import { Offline } from "./AuditOffline";
import { PerformanceCard } from "./AuditPerformance";

type Tab = "offline" | "ablations" | "live" | "audit";

const FAULT_LABEL: Record<string, string> = {
  congestion: "Congestion",
  cpu_overload: "CPU overload",
  packet_loss: "Packet loss",
  vnf_degradation: "VNF degradation",
  latency_spike: "Latency spike",
};
const clock = (iso: string) => new Date(iso).toLocaleTimeString([], { hour12: false });

const SOURCE_NAME: Record<string, string> = {
  simulation: "Simulation",
  open5gs_live: "Open5GS live",
  open5gs_recorded: "Open5GS recorded",
  upload: "Uploaded data",
};
const sourceName = (s: string) => SOURCE_NAME[s] ?? s;

interface Row {
  key: string;
  incident: string;
  time: string;
  fault: string;
  node: string;
  mech: string;
  label: string;
  source: string;
  decision: "permitted" | "escalated" | "pending" | "provisional";
  reason: string;
  link?: string;
}

const DECISION_CHIP = {
  permitted: { tone: "teal", text: "Permitted" },
  escalated: { tone: "amber", text: "Escalated" },
  pending: { tone: "gray", text: "Pending" },
  provisional: { tone: "vio", text: "Provisional, no action" },
} as const;

const gateText = (d: AuditDecision) => (d.decision === "permitted" ? "permitted" : "escalated to human review");

function downloadJson(name: string, data: unknown) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

function Live() {
  const q = useQuery({ queryKey: ["monitoring"], queryFn: api.monitoring, refetchInterval: 3000 });
  const m = q.data;
  const age = m?.last_frame_at ? Math.max(0, Math.round((Date.now() - Date.parse(m.last_frame_at)) / 1000)) : null;
  const num = (v: number | null | undefined, d = 1) => (v == null ? "n/a" : v.toFixed(d));
  const tiles: [string, string, string, string][] = [
    ["Ingestion rate", num(m?.ingestion_rate_fps, 2), "frames per second", m ? `${m.frames_accepted.toLocaleString("en-US")} accepted, ${m.frames_rejected} rejected since start` : ""],
    ["Fault-to-alert latency", num(m?.fault_to_alert_latency_s), "s, simulation time", m?.fault_to_alert_samples ? `Median of ${m.fault_to_alert_samples} injected fault${m.fault_to_alert_samples === 1 ? "" : "s"}` : "No injected fault has raised an alert yet"],
    ["WebSocket clients", m ? String(m.websocket_clients) : "n/a", "connected", "Browsers listening to the live stream"],
    ["App CPU", num(m?.process_cpu_percent), "% of one core", "This backend process only"],
    ["App memory", num(m?.process_memory_mb, 0), "MB resident", "This backend process only"],
    ["Last frame age", age == null ? "n/a" : String(age), "s", m?.last_frame_at ? `Source: ${m.source_label}` : "No frames yet"],
  ];
  return (
    <DataState status={q.data ? "ready" : q.isError ? "error" : "loading"} errorText="Live statistics could not be loaded. Check that the backend is running, then retry." onRetry={() => void q.refetch()} minHeight={200}>
      <div style={{ display: "grid", gridTemplateColumns: "repeat(3,minmax(0,1fr))", gap: 12 }} data-testid="live-monitoring">
        {tiles.map(([l, v, u, note]) => (
          <DenseCard key={l}>
            <div className="sub">{l}</div>
            <div className="big mono" data-testid={`live-${l.toLowerCase().replace(/[^a-z]+/g, "-")}`}>{v}<span className="sub"> {u}</span></div>
            <div className="note" style={{ marginTop: 6 }}>{note}</div>
          </DenseCard>
        ))}
      </div>
      <div className="note" style={{ marginTop: 8 }}>{m?.note} Uptime {m ? Math.round(m.uptime_s) : "n/a"} s.</div>
    </DataState>
  );
}

function LiveTab() {
  return (
    <>
      <Live />
      <PerformanceCard />
    </>
  );
}

/** The early diagnosis and the re-check that followed it, oldest first (T95). */
function DiagnosisEntries({ records }: { records: AuditDecision[] }) {
  const unconfirmed = records.every((d) => d.stage === "provisional");
  return (
    <div style={{ marginTop: 8 }} data-testid="diagnosis-entries">
      <table className="tbl">
        <thead><tr><th>Record</th><th>Diagnosis entry</th><th>Time</th><th>Cause and action</th><th>What happened</th></tr></thead>
        <tbody>
          {records.map((d) => (
            <tr key={d.id} data-stage={d.stage}>
              <td className="mono">{d.id}</td>
              <td>
                <Chip tone={d.stage === "provisional" ? "vio" : "teal"}>{d.stage === "provisional" ? "Provisional" : d.stage === "confirmed" ? "Confirmed" : "Re-run"}</Chip>
                {d.amends && <div className="sub">amends {d.amends}</div>}
              </td>
              <td className="mono">{clock(d.timestamp)}</td>
              <td>{d.diagnosis.root_cause} · <span className="mono">{d.action}</span></td>
              <td className="sub">
                {d.stage === "provisional"
                  ? `Nothing was executed. The safety gate at that moment: ${gateText(d)}.`
                  : `Safety gate: ${gateText(d)}.${d.changes ? ` Against the provisional entry: ${d.changes}.` : ""}`}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {unconfirmed && <div className="note warn" style={{ marginTop: 6 }}>Not confirmed by a re-check, so no action has been taken.</div>}
    </div>
  );
}

/** One stored decision with its six checks and the audit events behind it. */
function AuditRecord({ decision, records }: { decision: AuditDecision; records: AuditDecision[] }) {
  const events = useQuery({
    queryKey: ["audit-events", decision.incident_id, decision.id],
    queryFn: () => api.auditEvents(decision.incident_id),
  });
  const permitted = decision.decision === "permitted";
  const provisional = decision.stage === "provisional";
  return (
    <DenseCard data-testid="audit-record">
      <div className="row between center">
        <span className="t">Audit record {decision.id} · {decision.incident_id}<InfoTip term="audit_entry" />{provisional && <InfoTip term="provisional" />}{decision.stage === "confirmed" && <InfoTip term="confirmed" />}</span>
        <Chip tone={provisional ? "vio" : permitted ? "teal" : "amber"}>
          {provisional ? "Provisional, no action taken" : permitted ? "Permitted for simulation" : "Escalated to human review"}
        </Chip>
      </div>
      <div className="note" style={{ marginTop: 6 }}>
        {decision.diagnosis.root_cause} · {decision.diagnosis_label} · action <span className="mono">{decision.action}</span> · {decision.reason}
      </div>
      {records.some((d) => d.stage === "provisional") && <DiagnosisEntries records={records} />}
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
    source: sourceName(d.source),
    decision: d.stage === "provisional" ? "provisional" : d.decision,
    reason: d.stage === "provisional" ? `Early diagnosis before the re-check; gate at that moment ${gateText(d)}` : d.reason,
    link: d.amends ? `Confirmed, amends ${d.amends}` : undefined,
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
      source: sourceName(inc.source),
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
  const records = decided.filter((d) => d.incident_id === incidentId).sort((a, b) => a.id.localeCompare(b.id));
  const selected = [...records].reverse().find((d) => d.stage !== "provisional") ?? records[records.length - 1];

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
          <span className="t">Incident history and decisions<InfoTip term="audit_entry" /></span>
          <div className="row center" style={{ gap: 8 }}>
            <select aria-label="Filter by fault" className="field" style={{ padding: "6px 12px", width: "auto" }} value={fault} onChange={(e) => setFault(e.target.value)}>
              <option value="all">Filter: all faults</option>
              {faults.map((f) => <option key={f} value={f}>{f}</option>)}
            </select>
            <select aria-label="Filter by decision" className="field" style={{ padding: "6px 12px", width: "auto" }} value={decision} onChange={(e) => setDecision(e.target.value)}>
              <option value="all">All decisions</option>
              <option value="permitted">Permitted</option>
              <option value="escalated">Escalated</option>
              <option value="provisional">Provisional</option>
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
            <thead><tr><th>Incident</th><th>Time</th><th>Fault</th><th>Node</th><th>Mechanism</th><th>Reasoner</th><th>Source</th><th>Decision</th><th>Reason</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key} data-incident={r.incident} data-decision={r.decision} style={r.incident === incidentId ? { background: "rgba(139,92,246,.12)" } : undefined}>
                  <td className="mono"><Link to={`/audit?incident=${r.incident}`}>{r.incident}</Link></td>
                  <td className="mono">{r.time}</td>
                  <td>{r.fault}</td>
                  <td className="mono">{r.node}</td>
                  <td><Chip tone={r.mech === "heuristic_fallback" ? "amber" : "vio"} mono>{r.mech}</Chip></td>
                  <td><Chip tone="gray">{r.label}</Chip></td>
                  <td><Chip tone={r.source === "Simulation" ? "gray" : "vio"}>{r.source}</Chip></td>
                  <td>
                    <Chip tone={DECISION_CHIP[r.decision].tone}>{DECISION_CHIP[r.decision].text}</Chip>
                    {r.link && <div className="sub">{r.link}</div>}
                  </td>
                  <td className="sub">{r.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {shown.length === 0 && <div className="note" style={{ marginTop: 6 }}>No rows match this filter.</div>}
        </DataState>
      </DenseCard>
      {selected && <AuditRecord decision={selected} records={records} />}
    </>
  );
}

export default function Audit() {
  const { incidentId } = useIncidentId();
  const [tab, setTab] = useState<Tab>(incidentId ? "audit" : "offline");
  return (
    <>
      <div className="row between center">
        <Tabs
          label="Validation sections"
          value={tab}
          onChange={setTab}
          tabs={[
            { id: "offline", label: "Offline benchmarks" },
            { id: "ablations", label: "Ablations" },
            { id: "live", label: "Live monitoring" },
            { id: "audit", label: "Incident audit" },
          ]}
        />
        <span className="sub">Offline results come from held-out scenarios. Live statistics are shown separately.</span>
      </div>
      {tab === "offline" && <Offline />}
      {tab === "ablations" && <AblationsTab />}
      {tab === "live" && <LiveTab />}
      {tab === "audit" && <History />}
    </>
  );
}
