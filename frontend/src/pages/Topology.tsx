import { useMemo } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Incident, Localisation, NodeDetail } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import type { Overlay } from "../components/IsoTwin";
import { Twin, useTwinView } from "../components/twin/Twin";
import { useIncidentId, useSelectedNode } from "../components/Layout";
import { CalibrationChip, Chip, DenseCard, GlassCard, MetricTile, QualityChip, Tabs, riskTone } from "../components/ui";
import { InfoTip } from "../components/InfoTip";
import { STATUS_LABEL, hms, statusOf, topOf } from "../live/derive";
import { latestTick, newestLiveIncident, useLive } from "../live/store";
import { liveNodes, SLICE_NAME, TYPE_LABEL } from "../mocks/nodes";

const pct = (v: number | null | undefined) => (v == null ? "n/a" : String(Math.round(v * 100)));
const num = (v: number | null | undefined, digits = 1) => (v == null ? "n/a" : v.toFixed(digits));

type Metrics = NonNullable<NodeDetail["metrics"]>;

function Detail({ detail, status, onRetry }: { detail: NodeDetail | undefined; status: DataStatus; onRetry: () => void }) {
  const incidents = useLive((s) => s.incidents);
  const sliceIdx = detail ? ["eMBB", "URLLC", "mMTC"].indexOf(detail.slice_id) : -1;
  const score = detail?.prediction?.score ?? null;
  const st = statusOf(score);
  const chip =
    score == null ? (
      <Chip tone="gray">Not scored</Chip>
    ) : st === "fault" ? (
      <Chip tone="rose">Fault</Chip>
    ) : st === "warn" ? (
      <Chip tone="amber">Warning</Chip>
    ) : (
      <Chip tone="teal">Healthy</Chip>
    );
  const m: Metrics | null | undefined = detail?.metrics;
  const tone = (v: number | null | undefined, bad: number, warn: number) =>
    v == null ? undefined : v >= bad ? ("bad" as const) : v >= warn ? ("warn" as const) : undefined;
  const activeInc = detail?.active_incident_id ? incidents[detail.active_incident_id] : undefined;
  return (
    <DenseCard className="f1" style={{ padding: "16px 18px" }}>
      <DataState status={status} emptyText="Select a node to see its details." onRetry={onRetry} errorText="Node details could not be loaded. Check that the backend is running, then retry." minHeight={300}>
        {detail && (
          <div data-testid="node-detail" data-node={detail.node_id}>
            <div className="row between center">
              <div>
                <div className="t mono" style={{ fontSize: 18 }}>{detail.node_id}</div>
                <div className="sub">
                  {TYPE_LABEL[detail.node_type]} · slice {sliceIdx >= 0 ? sliceIdx + 1 : "?"} · {sliceIdx >= 0 ? SLICE_NAME[sliceIdx] : detail.slice_id}
                </div>
              </div>
              {chip}
            </div>
            {m ? (
              <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10, marginTop: 14 }}>
                <MetricTile label="CPU" info={<InfoTip term="cpu" />} value={pct(m.cpu.value)} unit={m.cpu.value == null ? undefined : "%"} badge={<QualityChip quality={m.cpu.quality} />} tone={tone(m.cpu.value, 0.8, 0.6)} />
                <MetricTile label="Memory" info={<InfoTip term="memory" />} value={pct(m.memory.value)} unit={m.memory.value == null ? undefined : "%"} badge={<QualityChip quality={m.memory.quality} />} />
                <MetricTile label="Latency" info={<InfoTip term="latency_ms" />} value={num(m.latency_ms.value)} unit={m.latency_ms.value == null ? undefined : "ms"} badge={<QualityChip quality={m.latency_ms.quality} />} />
                <MetricTile label="Packet loss" info={<InfoTip term="packet_loss" />} value={num(m.packet_loss.value == null ? null : m.packet_loss.value * 100, 2)} unit={m.packet_loss.value == null ? undefined : "%"} badge={<QualityChip quality={m.packet_loss.quality} />} tone={tone(m.packet_loss.value, 0.05, 0.02)} />
                <MetricTile label="Throughput" info={<InfoTip term="throughput_mbps" />} value={num(m.throughput_mbps.value, 0)} unit={m.throughput_mbps.value == null ? undefined : "Mbps"} badge={<QualityChip quality={m.throughput_mbps.quality} />} />
                <MetricTile label="PRB use" info={<InfoTip term="prb_utilization" />} value={pct(m.prb_utilization.value)} unit={m.prb_utilization.value == null ? undefined : "%"} badge={<QualityChip quality={m.prb_utilization.quality} />} />
              </div>
            ) : (
              <div className="note" style={{ marginTop: 14 }}>No telemetry received from this node yet.</div>
            )}
            <div className="row between center" style={{ marginTop: 14 }}>
              <span className="sub" style={{ whiteSpace: "nowrap" }}>Risk score</span>
              {detail.prediction ? (
                <span className="row" style={{ gap: 6, flexWrap: "wrap", justifyContent: "flex-end" }}>
                  <Chip tone="vio" mono>{`${detail.prediction.mechanism} · ${detail.prediction.score.toFixed(2)}`}</Chip>
                  <CalibrationChip pred={detail.prediction} />
                </span>
              ) : (
                <Chip tone="gray">n/a</Chip>
              )}
            </div>
            {!detail.prediction && detail.status_note && <div className="note" style={{ marginTop: 6 }}>{detail.status_note}</div>}
            {detail.prediction && (detail.prediction.features ?? []).length > 0 && (
              <div className="sub" style={{ marginTop: 6 }}>
                Driven by {(detail.prediction.features ?? []).slice(0, 3).map((f) => `${f.metric} ${f.direction}`).join(", ")}
              </div>
            )}
            <div className="t" style={{ marginTop: 14 }}>Active incident</div>
            {detail.active_incident_id ? (
              <div className="row between center" style={{ marginTop: 6 }}>
                <span className="mono" data-testid="node-active-incident">
                  {detail.active_incident_id}
                  {detail.ranked_source_in_incident ? " · ranked source" : " · affected"}
                  {activeInc ? ` · ${activeInc.status}` : ""}
                </span>
                <Link className="btn2 sm" to={`/diagnosis?incident=${detail.active_incident_id}`}>Open diagnosis</Link>
              </div>
            ) : (
              <div className="note" style={{ marginTop: 4 }}>No active incident on this node.</div>
            )}
            <div className="t" style={{ marginTop: 14 }}>Investigation history</div>
            {(detail.incidents ?? []).length ? (
              <ul className="note" style={{ margin: "4px 0 0", paddingLeft: 16 }}>
                {(detail.incidents ?? []).slice(0, 5).map((i) => (
                  <li key={i.id}>
                    <span className="mono">{i.id}</span> · {hms(i.opened_at)} · {i.status}
                  </li>
                ))}
              </ul>
            ) : (
              <div className="note" style={{ marginTop: 4 }}>No earlier incidents on this node.</div>
            )}
          </div>
        )}
      </DataState>
    </DenseCard>
  );
}

const COMPONENT_LABEL: Record<string, string> = {
  onset: "Earliest onset",
  magnitude: "Peak risk",
  position: "Graph position",
  local_resource: "Local resource signal",
};

function WhyThisNode({
  node,
  incident,
  onSelect,
}: {
  node: string;
  incident: Incident | undefined;
  onSelect: (id: string) => void;
}) {
  const loc: Localisation | null | undefined = incident?.localisation;
  const ranked = loc?.ranked ?? [];
  const cand = ranked.find((c) => c.node_id === node);
  return (
    <DenseCard className="f1" style={{ minWidth: 0 }}>
      <div className="row between center">
        <span className="t">Why this node<InfoTip term="localisation" /></span>
        <span className="sub">Ranked hypothesis, not proof</span>
      </div>
      {!incident || !loc || ranked.length === 0 ? (
        <div className="note" style={{ marginTop: 8 }}>
          No incident is being investigated. Localisation ranks candidate source nodes once an alert opens an incident.
        </div>
      ) : (
        <div data-testid="why-node">
          <div className="sub" style={{ marginTop: 6 }}>
            Detected at <span className="mono">{loc.detected_node}</span> · ranked source{" "}
            <span className="mono">{topOf(loc)}</span> · {incident.id}
          </div>
          {cand ? (
            <>
              <div style={{ marginTop: 8 }}>
                <Chip tone={cand.rank === 1 ? "rose" : "gray"}>{`Rank ${cand.rank} of ${ranked.length}`}</Chip>{" "}
                <Chip tone="gray">{`Ranking score ${cand.score.toFixed(2)}`}</Chip>{" "}
                <Chip tone="gray">{`Peak risk ${cand.peak_risk.toFixed(2)}`}</Chip>
              </div>
              <div style={{ marginTop: 8 }}>
                {Object.entries(cand.components ?? {}).map(([k, v]) => (
                  <div key={k} className="row center" style={{ gap: 8, margin: "2px 0" }}>
                    <span className="sub" style={{ width: 140 }}>{COMPONENT_LABEL[k] ?? k}</span>
                    <div style={{ flex: 1, height: 6, borderRadius: 3, background: "rgba(255,255,255,.1)" }}>
                      <div style={{ width: `${Math.round(v * 100)}%`, height: 6, borderRadius: 3, background: "#a78bfa" }} />
                    </div>
                    <span className="mono sub" style={{ width: 34, textAlign: "right" }}>{v.toFixed(2)}</span>
                  </div>
                ))}
              </div>
              <ul className="note" style={{ margin: "8px 0 0", paddingLeft: 16 }}>
                {(cand.evidence ?? []).map((e) => (
                  <li key={e}>{e}</li>
                ))}
              </ul>
            </>
          ) : (
            <div className="note" style={{ marginTop: 8 }}>
              <span className="mono">{node}</span> is not a candidate: it did not show anomalous behaviour in this incident.
            </div>
          )}
          <table className="tbl" style={{ marginTop: 10 }}>
            <thead>
              <tr><th>Rank</th><th>Node</th><th>Score</th><th>Onset lag</th></tr>
            </thead>
            <tbody>
              {ranked.slice(0, 5).map((c) => (
                <tr key={c.node_id} onClick={() => onSelect(c.node_id)} style={{ cursor: "pointer", fontWeight: c.node_id === node ? 700 : 400 }}>
                  <td className="mono">{c.rank}</td>
                  <td className="mono">{c.node_id}</td>
                  <td className="mono">{c.score.toFixed(2)}</td>
                  <td className="mono">{c.onset_lag_s == null ? "n/a" : `${c.onset_lag_s.toFixed(0)} s`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </DenseCard>
  );
}

export default function Topology() {
  const { node: urlNode, explicit, select } = useSelectedNode();
  const { incidentId } = useIncidentId();
  const predictions = useLive((s) => s.predictions);
  const incidents = useLive((s) => s.incidents);
  const ticks = useLive((s) => s.ticks);
  const sourceLabel = useLive((s) => s.sourceLabel);
  const loaded = useLive((s) => s.loaded);
  const twin = useTwinView("3d");

  const incident = incidents[incidentId ?? ""] ?? newestLiveIncident(incidents);
  const rankedSource = topOf(incident?.localisation);
  const live = !!incident && incident.status !== "resolved" && incident.status !== "closed";
  // With no explicit ?node=, open on the ranked source of the live incident.
  const node = explicit ? urlNode : live && rankedSource ? rankedSource : urlNode;

  const nodes = useMemo(() => liveNodes(predictions), [predictions]);
  const stamp = latestTick(ticks)?.ts ?? "none";

  const topo = useQuery({ queryKey: ["topology"], queryFn: api.topology, staleTime: Infinity });
  const detailQ = useQuery({ queryKey: ["node", node, stamp], queryFn: () => api.node(node), placeholderData: keepPreviousData, enabled: loaded });
  const nbQ = useQuery({ queryKey: ["neighbourhood", node, stamp], queryFn: () => api.neighbourhood(node, 2), placeholderData: keepPreviousData, enabled: loaded });

  const neighbours = nbQ.data?.neighbours ?? [];
  const overlay: Overlay = {
    source: live ? rankedSource : null,
    neighbours: Object.fromEntries(neighbours.filter((n) => n.hops === 1).map((n) => [n.node_id, n.relationship])),
  };
  const faults = nodes.filter((n) => n.status === "fault").length;
  const warns = nodes.filter((n) => n.status === "warn").length;
  const detailStatus: DataStatus = detailQ.data ? "ready" : detailQ.isError ? "error" : !loaded || detailQ.isLoading ? "loading" : "empty";
  const scored = Object.keys(predictions).length;

  return (
    <>
      <div className="row" style={{ minHeight: 640 }}>
        <GlassCard className="f2" style={{ flex: 2.1 }}>
          <div className="row between center">
            <span className="t">Network twin · 12 nodes<InfoTip term="digital_twin" /></span>
            <Tabs label="Twin view" value={twin.view} onChange={twin.choose} tabs={[{ id: "3d", label: "3D isometric" }, { id: "2d", label: "2D graph" }]} />
          </div>
          <div className="row" style={{ gap: 8, margin: "8px 0 0" }}>
            <Chip tone="gray">Nominal</Chip>
            <Chip tone="amber">Warning</Chip>
            <Chip tone="rose">Fault</Chip>
            {nodes.some((n) => n.status === "none") && <Chip tone="gray">Grey cube: not scored</Chip>}
            <span className="chip gray" style={{ borderStyle: "dashed" }}>Dependency neighbour</span>
            <span className="sub" style={{ marginLeft: "auto" }}>Click a node to select it</span>
          </div>
          <Twin view={twin.view} notice={twin.notice} onFallback={twin.fallback} nodes={nodes} selected={node} onSelect={select} overlay={overlay} edges={topo.data?.edges} variant="full" />
          <div className="row center" style={{ gap: 8, marginTop: 6 }}>
            <Chip tone="gray">12 nodes</Chip>
            <Chip tone={faults ? "rose" : "gray"}>{`${faults} ${faults === 1 ? "fault" : "faults"}`}</Chip>
            <Chip tone={warns ? "amber" : "gray"}>{`${warns} ${warns === 1 ? "warning" : "warnings"}`}</Chip>
            {scored === 0 && loaded && <Chip tone="gray">Scoring warming up</Chip>}
            <span className="sub" style={{ marginLeft: "auto" }}>
              Source: {sourceLabel} · drag to pan, scroll to zoom (0.6x to 1.6x)
            </span>
          </div>
        </GlassCard>
        <Detail detail={detailQ.data} status={detailStatus} onRetry={() => void detailQ.refetch()} />
      </div>
      <div className="row">
        <DenseCard style={{ flex: 2 }}>
          <div className="row between">
            <span className="t">Dependency neighbourhood of <span className="mono">{node}</span><InfoTip term="blast_radius" /></span>
            <span className="sub">Within 2 hops · detected node and ranked source can differ</span>
          </div>
          {neighbours.length > 0 ? (
            <table className="tbl" style={{ marginTop: 4 }} data-testid="neighbour-table">
              <thead>
                <tr><th>Component</th><th>Type</th><th>Risk</th><th>Relationship to {node}</th><th>Hops</th><th>Dependency path</th></tr>
              </thead>
              <tbody>
                {neighbours.map((n) => (
                  <tr key={n.node_id} data-neighbour={n.node_id} onClick={() => select(n.node_id)} style={{ cursor: "pointer" }}>
                    <td className="mono">{n.node_id}</td>
                    <td>{TYPE_LABEL[n.node_type]}</td>
                    <td>
                      <Chip tone={riskTone(n.risk)}>
                        {n.risk == null ? "n/a" : `${STATUS_LABEL[statusOf(n.risk)]} · ${n.risk.toFixed(2)}`}
                      </Chip>
                      {n.risk != null && predictions[n.node_id] && <div className="sub mono">{predictions[n.node_id].mechanism}</div>}
                    </td>
                    <td>{n.relationship}</td>
                    <td className="mono">{n.hops}</td>
                    <td className="mono sub">{(n.path ?? []).join(" > ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <DataState
              status={nbQ.isError ? "error" : loaded && !nbQ.isLoading ? "empty" : "loading"}
              emptyText="No neighbours found for this node."
              onRetry={() => void nbQ.refetch()}
              minHeight={90}
            >
              <div />
            </DataState>
          )}
        </DenseCard>
        <WhyThisNode node={node} incident={incident} onSelect={select} />
      </div>
    </>
  );
}
