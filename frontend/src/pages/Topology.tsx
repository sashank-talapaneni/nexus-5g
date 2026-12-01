import { useState } from "react";
import { Graph2D, IsoGrid } from "../components/IsoTwin";
import { Chip, DenseCard, GlassCard, MetricTile, Tabs, riskTone } from "../components/ui";
import { useIncidentId } from "../components/Layout";
import { getIncident } from "../mocks";
import { buildNodes, nodeMetrics, SLICE_NAME, TYPE_LABEL, type TwinNode } from "../mocks/nodes";
import { useUi } from "../store/ui";
import { Link } from "react-router-dom";

const pct = (v: number | null) => (v == null ? "n/a" : String(Math.round(v * 100)));

function Detail({ node, incidentId }: { node: TwinNode; incidentId: string | null }) {
  const m = nodeMetrics(node);
  const hasInc = !!incidentId && node.status !== "nom";
  const tone = (v: number | null, bad: number, warn: number) => (v == null ? undefined : v >= bad ? ("bad" as const) : v >= warn ? ("warn" as const) : undefined);
  const chip = node.status === "fault" ? <Chip tone="rose">Fault</Chip> : node.status === "warn" ? <Chip tone="amber">Warning</Chip> : <Chip tone="teal">Healthy</Chip>;
  return (
    <DenseCard className="f1" style={{ padding: "16px 18px" }}>
      <div className="row between center">
        <div>
          <div className="t mono" style={{ fontSize: 18 }}>{node.id}</div>
          <div className="sub">{TYPE_LABEL[node.type]} · slice_{node.slice} · {SLICE_NAME[node.slice - 1]}</div>
        </div>
        {chip}
      </div>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 14 }}>
        <MetricTile label="CPU" value={pct(m.cpu.value)} unit="%" tone={tone(m.cpu.value, 0.8, 0.6)} />
        <MetricTile label="Memory" value={pct(m.memory.value)} unit="%" />
        <MetricTile label="Latency" value={String(m.latency_ms.value)} unit="ms" tone={tone(m.latency_ms.value, 80, 50)} />
        <MetricTile label="Packet loss" value={String(Math.round((m.packet_loss.value ?? 0) * 100 * 10) / 10)} unit="%" tone={tone(m.packet_loss.value, 0.1, 0.03)} />
        <MetricTile label="Throughput" value={String(m.throughput_mbps.value)} unit="Mbps" tone={node.status === "fault" ? "bad" : undefined} />
        <MetricTile label="PRB use" value={pct(m.prb_utilization.value)} unit={m.prb_utilization.quality === "unavailable" ? "unavailable" : m.prb_utilization.quality} />
      </div>
      <div className="row between" style={{ marginTop: 14 }}>
        <span className="sub">Risk score</span>
        <Chip tone="vio" mono>temporal_gru · {node.risk.toFixed(2)}</Chip>
      </div>
      <div className="t" style={{ marginTop: 14 }}>Active incident</div>
      {hasInc ? (
        <div className="row between center" style={{ marginTop: 6 }}>
          <span className="mono">{incidentId} · congestion</span>
          <Link className="btn2 sm" to={`/diagnosis?incident=${incidentId}`}>Open diagnosis</Link>
        </div>
      ) : (
        <div className="note" style={{ marginTop: 4 }}>No active incident on this node.</div>
      )}
      <div className="t" style={{ marginTop: 14 }}>Investigation history</div>
      <div className="note" style={{ marginTop: 4 }}>
        13:12 · INC-000 · CPU overload · escalated
        <br />
        Yesterday · INC-ref · congestion · simulated reroute
      </div>
    </DenseCard>
  );
}

export default function Topology() {
  const { incidentId } = useIncidentId();
  const inc = getIncident(incidentId);
  const nodes = buildNodes(!!inc);
  const selectedId = useUi((s) => s.selectedNode);
  const setSelected = useUi((s) => s.setSelectedNode);
  const [view, setView] = useState<"3d" | "2d">("3d");
  const node = nodes.find((n) => n.id === selectedId) ?? nodes[2];
  const faults = nodes.filter((n) => n.status === "fault").length;
  const warns = nodes.filter((n) => n.status === "warn").length;
  const neighbours = inc?.graph_context?.neighbours ?? [];
  return (
    <>
      <div className="row" style={{ minHeight: 640 }}>
        <GlassCard className="f2" style={{ flex: 2.1 }}>
          <div className="row between center">
            <span className="t">Network twin · 12 nodes</span>
            <Tabs label="Twin view" value={view} onChange={setView} tabs={[{ id: "3d", label: "3D isometric" }, { id: "2d", label: "2D graph" }]} />
          </div>
          <div className="row" style={{ gap: 8, margin: "8px 0 0" }}>
            <Chip tone="gray">Nominal</Chip><Chip tone="amber">Warning</Chip><Chip tone="rose">Fault</Chip>
            <span className="sub" style={{ marginLeft: "auto" }}>Click a node to select · scroll to zoom · drag to pan</span>
          </div>
          {view === "3d" ? <IsoGrid nodes={nodes} selected={node.id} onSelect={setSelected} /> : <Graph2D nodes={nodes} selected={node.id} onSelect={setSelected} />}
          <div className="row center" style={{ gap: 8, marginTop: 6 }}>
            <Chip tone="gray">12 nodes</Chip>
            <Chip tone={faults ? "rose" : "gray"}>{faults} {faults === 1 ? "fault" : "faults"}</Chip>
            <Chip tone={warns ? "amber" : "gray"}>{warns} {warns === 1 ? "warning" : "warnings"}</Chip>
            <span className="sub" style={{ marginLeft: "auto" }}>Camera locked to isometric. If 3D cannot start, the 2D graph opens automatically.</span>
          </div>
        </GlassCard>
        <Detail node={node} incidentId={incidentId} />
      </div>
      <div className="row">
        <DenseCard style={{ flex: 2 }}>
          <div className="row between"><span className="t">Dependency neighbourhood of {node.id}</span><span className="sub">Detected node and initiating source can differ</span></div>
          {node.id === inc?.node_id && neighbours.length > 0 ? (
            <table className="tbl" style={{ marginTop: 4 }}>
              <thead><tr><th>Component</th><th>Type</th><th>Risk</th><th>Relationship to {node.id}</th></tr></thead>
              <tbody>
                {neighbours.map((n) => (
                  <tr key={n.node_id}>
                    <td className="mono">{n.node_id}</td>
                    <td>{TYPE_LABEL[n.node_type]}</td>
                    <td><Chip tone={riskTone(n.risk)}>{n.risk?.toFixed(2) ?? "n/a"}</Chip></td>
                    <td>{n.relationship}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="note" style={{ marginTop: 10 }}>
              {inc ? `Select ${inc.node_id} to see its neighbourhood.` : "No incident selected. Neighbourhood appears once a node is under investigation."}
            </div>
          )}
        </DenseCard>
        <DenseCard className="f1">
          <div className="t">Why this node</div>
          <div className="note" style={{ marginTop: 6 }}>
            {node.status === "fault"
              ? "Highest risk in slice_1, with latency and loss rising first on upf_1, before router_1 and app_1 followed. Localisation is a ranked hypothesis, shown with its evidence."
              : "This node is within normal range. Localisation ranks nodes by risk and shows the evidence only when a node is flagged."}
          </div>
          <div style={{ marginTop: 10 }}>
            <Chip tone="gray">Rank {node.status === "fault" ? 1 : node.status === "warn" ? 2 : "n/a"} of 12</Chip>{" "}
            <Chip tone="gray">Evidence: {node.status === "fault" ? "3 metrics" : "none"}</Chip>
          </div>
        </DenseCard>
      </div>
    </>
  );
}
