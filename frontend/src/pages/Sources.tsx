import { useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, uploadFile } from "../api/client";
import type { LabAction, LabStatus, LlmSetting, MetricDistribution, Observatory, SourceStatus, UploadResult } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import { Chip, DenseCard, GlassCard, QualityChip } from "../components/ui";
import { InfoTip } from "../components/InfoTip";
import { termFor } from "../explain/glossary";
import { SLICES, hms } from "../live/derive";

const KIND_LABEL = { simulated: "Simulated", real: "Real Open5GS data", uploaded: "Uploaded file" } as const;
const KIND_TONE = { simulated: "gray", real: "teal", uploaded: "vio" } as const;
const LEVEL_TONE = { low: "teal", moderate: "amber", high: "rose", unavailable: "gray" } as const;
const KPI_ORDER = ["cpu", "memory", "latency_ms", "packet_loss", "throughput_mbps", "prb_utilization"];
const MAX_BYTES = 10 * 1024 * 1024;

const fmt = (n: number) => n.toLocaleString("en-US");

/** Client-side checks that save a round trip. The server repeats every check (T28). */
export function precheck(file: Pick<File, "name" | "size">, kinds: string[]): string | null {
  if (file.size > MAX_BYTES) return "The file is larger than 10 MB.";
  const ext = file.name.includes(".") ? file.name.split(".").pop()!.toLowerCase() : "";
  if (!kinds.includes(ext)) return `Unsupported file type. Use ${kinds.map((k) => "." + k).join(" or ")}.`;
  return null;
}

function UploadZone({ kind, title, hint, note, kinds }: { kind: "telemetry" | "topology"; title: string; hint: string; note: string; kinds: string[] }) {
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [result, setResult] = useState<UploadResult | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const m = useMutation({
    mutationFn: async (file: File) => {
      const local = precheck(file, kinds);
      if (local) return { accepted: false, errors: [{ where: "file", message: local }], error_count: 1, stored_nothing: true, message: "The file was rejected and nothing was stored." } as UploadResult;
      return uploadFile(kind, file);
    },
    onSuccess: (r) => {
      setFailure(null);
      setResult(r);
      if (r.accepted) for (const k of ["uploads", "sources", "observatory", "availability"]) void qc.invalidateQueries({ queryKey: [k] });
    },
    onError: (e: Error) => {
      setResult(null);
      setFailure(e.message);
    },
  });
  const pick = (f: File | undefined | null) => {
    if (f) m.mutate(f);
  };
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setOver(false);
    pick(e.dataTransfer.files?.[0]);
  };
  return (
    <DenseCard className="f1" style={{ borderStyle: "dashed" }} >
      <div className="t">{title}</div>
      <div
        className="drop"
        data-testid={`drop-${kind}`}
        style={{ marginTop: 10, borderColor: over ? "#a78bfa" : undefined }}
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={onDrop}
      >
        <span className="t2">{m.isPending ? "Checking file…" : hint}</span>
        <button className="btn2 sm" disabled={m.isPending} onClick={() => input.current?.click()}>Choose file</button>
        <input
          ref={input}
          type="file"
          hidden
          data-testid={`file-${kind}`}
          accept={kinds.map((k) => "." + k).join(",")}
          onChange={(e) => {
            pick(e.target.files?.[0]);
            e.target.value = "";
          }}
        />
      </div>
      <div className="note" style={{ marginTop: 8 }}>{note}</div>
      {failure && <div role="alert" className="bad" style={{ marginTop: 8 }}>{failure}</div>}
      {result && (
        <div role="status" data-testid={`result-${kind}`} data-accepted={String(result.accepted)} style={{ marginTop: 8 }}>
          <Chip tone={result.accepted ? "teal" : "rose"}>{result.accepted ? "Accepted" : "Rejected"}</Chip>{" "}
          <span className="sub">{result.message}</span>
          {!result.accepted && (
            <ul className="note" style={{ margin: "6px 0 0", paddingLeft: 16, maxHeight: 130, overflow: "auto" }}>
              {(result.errors ?? []).map((er, i) => (
                <li key={i}><span className="mono">{er.where}</span>: {er.message}</li>
              ))}
              {(result.error_count ?? 0) > (result.errors ?? []).length && <li>and {(result.error_count ?? 0) - (result.errors ?? []).length} more problems</li>}
            </ul>
          )}
        </div>
      )}
    </DenseCard>
  );
}

function Histogram({ d }: { d: MetricDistribution }) {
  const n = d.bin_edges.length - 1;
  const w = 330 / n;
  const max = Math.max(0.0001, ...d.active, ...d.shadow);
  const bar = (p: number) => (p / max) * 140;
  return (
    <svg viewBox="0 0 330 170" width="100%" style={{ marginTop: 8 }} role="img" aria-label={`Histogram of active versus shadow ${d.metric}`}>
      <g fill="#a78bfa" opacity={0.65}>{d.active.map((p, i) => <rect key={i} x={i * w + 1} y={150 - bar(p)} width={w - 3} height={bar(p)} />)}</g>
      <g fill="#fcd34d" opacity={0.5}>{d.shadow.map((p, i) => <rect key={i} x={i * w + 3} y={150 - bar(p)} width={w - 7} height={bar(p)} />)}</g>
      <text x={0} y={165} fontSize={10} fill="#b6b1d9">{d.bin_edges[0]?.toPrecision(3)} {d.unit}</text>
      <text x={330} y={165} fontSize={10} fill="#b6b1d9" textAnchor="end">{d.bin_edges[n]?.toPrecision(3)} {d.unit}</text>
    </svg>
  );
}

export function ObservatoryCard({ o, metric, setMetric }: { o: Observatory; metric: string; setMetric: (m: string) => void }) {
  const d = o.distributions.find((x) => x.metric === metric) ?? o.distributions[0];
  return (
    <div data-testid="observatory" data-level={o.level}>
      <div className="row between center" style={{ flexWrap: "wrap", gap: 8 }}>
        <span className="t">Observatory · active {o.active_label} vs shadow {o.shadow_label ?? "none"}<InfoTip term="observatory" /></span>
        <div className="row" style={{ gap: 6 }}>
          <Chip tone="gray">{`Active: ${o.active_label}`}</Chip>
          <Chip tone="gray">{`Shadow: ${o.shadow_label ?? "none"}`}</Chip>
          <Chip tone={LEVEL_TONE[o.level]}>
            {o.divergence == null ? "No divergence score" : `${o.level[0].toUpperCase()}${o.level.slice(1)} divergence ${o.divergence.toFixed(2)}`}
          </Chip>
        </div>
      </div>
      {d ? (
        <div className="obs-bars" data-testid="divergence-bars">
          {[...o.distributions].sort((x, y) => KPI_ORDER.indexOf(x.metric) - KPI_ORDER.indexOf(y.metric)).map((x) => (
            <button key={x.metric} className={`obs-bar${x.metric === d.metric ? " on" : ""}`} aria-label={x.metric} aria-pressed={x.metric === d.metric} onClick={() => setMetric(x.metric)}>
              <span className="row between mono sub"><span>{x.metric}</span><span>{x.divergence == null ? "n/a" : x.divergence.toFixed(2)}</span></span>
              <span className="track"><span className="fill" style={{ width: `${(x.divergence ?? 0) * 100}%` }} /></span>
            </button>
          ))}
        </div>
      ) : (
        <div className="note" style={{ marginTop: 10 }} data-testid="observatory-empty">{o.unavailable_reason}</div>
      )}
      <div className="note" style={{ marginTop: 8 }}>Jensen-Shannon divergence per KPI between the active and the shadow telemetry.</div>
      <div className="note" data-testid="observatory-disclaimer">{o.disclaimer}</div>
      <div className="row" style={{ marginTop: 10, flexWrap: "wrap" }}>
        {d && (
          <div className="f1" style={{ minWidth: 320 }}>
            <div className="sub">
              {d.metric} ({d.unit}): active n={fmt(d.active_n)}, shadow n={fmt(d.shadow_n)} · divergence {d.divergence == null ? "n/a (too few values)" : d.divergence.toFixed(3)}
            </div>
            <div style={{ maxWidth: 420 }}><Histogram d={d} /></div>
            <div className="row" style={{ gap: 14 }}>
              <span className="sub"><b style={{ color: "#a78bfa" }}>■</b> Active</span>
              <span className="sub"><b className="warn">■</b> Shadow</span>
            </div>
          </div>
        )}
        <div className="f1" style={{ minWidth: 320 }}>
          <div className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            <Chip tone={KIND_TONE[o.active_kind]}>{`Active: ${KIND_LABEL[o.active_kind]}`}</Chip>
            {o.shadow_kind && <Chip tone={KIND_TONE[o.shadow_kind]}>{`Shadow: ${KIND_LABEL[o.shadow_kind]}`}</Chip>}
          </div>
          <div className="note" style={{ marginTop: 6 }} data-testid="kind-note">{o.kind_note}</div>
          {d && o.unavailable_reason && <div className="note" style={{ marginTop: 6 }}>{o.unavailable_reason}</div>}
          <div className="t" style={{ marginTop: 10, fontSize: 13 }}>Source composition</div>
          <table className="tbl" style={{ marginTop: 2 }} data-testid="composition">
            <tbody>
              {o.composition.map((c) => (
                <tr key={c.source}>
                  <td>{c.label}</td>
                  <td><Chip tone={KIND_TONE[c.kind]}>{c.role}</Chip></td>
                  <td className="mono">{fmt(c.frames)}</td>
                  <td className="mono">{(c.share * 100).toFixed(1)}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

const CARD_TITLE: Record<SourceStatus["source"], string> = {
  simulation: "Simulation",
  open5gs_live: "Open5GS live",
  open5gs_recorded: "Open5GS recorded session",
  upload: "Uploaded data",
};

export function sourceChip(s: SourceStatus): { tone: "teal" | "gray" | "amber" | "rose" | "vio"; text: string } {
  if (s.source === "open5gs_recorded" && !s.placeholder && s.health !== "down") {
    return { tone: "vio", text: "Real capture" };
  }
  if (s.active) {
    if (s.health === "down") return { tone: "rose", text: "Disconnected" };
    if (s.health === "degraded") return { tone: "amber", text: "Degraded · selected" };
    if (s.fallback_active) return { tone: "amber", text: "Selected" };
    return { tone: "teal", text: s.source === "open5gs_live" ? "Connected · selected" : "Selected" };
  }
  if (s.health === "down") return { tone: "rose", text: "Down" };
  if (s.source === "upload") return s.health === "ok" ? { tone: "gray", text: "Ready" } : { tone: "gray", text: "No file yet" };
  if (s.source === "open5gs_live") return { tone: "gray", text: "Not selected" };
  return { tone: "gray", text: "Available" };
}

/** The four source cards are the source selector: clicking a card selects that source. */
function SourceCards({ sources, busy, onSwitch }: { sources: SourceStatus[]; busy: boolean; onSwitch: (v: { source: SourceStatus["source"]; fallback?: boolean }) => void }) {
  return (
    <div className="row source-cards" data-testid="source-cards">
      {sources.map((s) => {
        const bad = s.active && s.source !== "simulation" && s.health !== "ok";
        const chip = sourceChip(s);
        const Card = s.active ? GlassCard : DenseCard;
        const canUse = !!s.selectable && !s.active;
        return (
          <Card key={s.source} className={`f1 source-card${canUse ? " pick" : ""}`} style={s.active ? { borderColor: bad || s.fallback_active ? "rgba(251,191,36,.7)" : "var(--accent-2)", borderWidth: 2 } : undefined}>
            <div data-source={s.source} data-health={s.health} data-active={String(s.active)}>
              <div className="row between" style={{ gap: 8, alignItems: "flex-start" }}>
                <span className="row center" style={{ gap: 0, minWidth: 0 }}>
                {canUse ? (
                  <button className="card-pick t" data-testid={`use-${s.source}`} disabled={busy} aria-label={`Use ${CARD_TITLE[s.source]}`} onClick={() => onSwitch({ source: s.source })}>
                    {CARD_TITLE[s.source]}{s.placeholder ? " (placeholder)" : ""}
                  </button>
                ) : (
                  <span className="t">{CARD_TITLE[s.source]}{s.placeholder ? " (placeholder)" : ""}</span>
                )}
                <InfoTip term={termFor(s.source, "data_source")} label={CARD_TITLE[s.source]} />
                </span>
                <Chip tone={chip.tone}>{chip.text}</Chip>
              </div>
              <div className="note" style={{ marginTop: 8 }}>{s.detail ?? ""}</div>
              {s.last_frame_at && <div className="sub mono" style={{ marginTop: 4 }}>Last frame {hms(s.last_frame_at)}</div>}
              <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: "wrap" }}>
                {s.fallback_active && <Chip tone="amber">Fallback: not live telemetry</Chip>}
                {s.placeholder && <Chip tone="amber">Placeholder, not a real capture</Chip>}
                {s.source === "open5gs_recorded" && !s.placeholder && !s.fallback_active && <Chip tone="vio">Recorded, never live</Chip>}
              </div>
              {s.offer_fallback && (
                <button className="btn2 sm above" style={{ marginTop: 8 }} data-testid="switch-fallback" disabled={busy} onClick={() => onSwitch({ source: "simulation", fallback: true })}>
                  Switch to simulation (not live)
                </button>
              )}
            </div>
          </Card>
        );
      })}
    </div>
  );
}

const ACTION_LABEL: Record<LabAction, string> = { start: "Start lab", stop: "Stop lab", check: "Check lab" };

export function LabCard({ lab, activeSource, busy, error, onAction, onFallback }: {
  lab: LabStatus;
  activeSource: SourceStatus["source"] | undefined;
  busy: boolean;
  error: string | null;
  onAction: (a: LabAction) => void;
  onFallback: () => void;
}) {
  const job = lab.job;
  const running = !!job?.running;
  const yes = (ok: boolean, good: string, bad: string) => <span className={ok ? "ok" : "bad"}>{ok ? good : bad}</span>;
  return (
    <div data-testid="lab-status" data-up={String(lab.up)}>
      <div className="row between center" style={{ flexWrap: "wrap", gap: 8 }}>
        <span className="t">Lab status · Open5GS + UERANSIM<InfoTip term="source_open5gs_live" label="Open5GS lab" /></span>
        <div className="row" style={{ gap: 8 }}>
          {(["start", "stop", "check"] as const).map((a) => (
            <button key={a} className={a === "start" ? "btn sm" : "btn2 sm"} disabled={busy || running} onClick={() => onAction(a)}>
              {ACTION_LABEL[a]}
            </button>
          ))}
        </div>
      </div>
      {!lab.up && (
        <div role="alert" className="lab-down">
          <div className="bad">The lab is down. {lab.detail}</div>
          <div className="note">No frames are stored from it. Start lab brings it up.</div>
          {activeSource !== "simulation" && (
            <button className="btn2 sm" style={{ marginTop: 6 }} data-testid="lab-fallback" onClick={onFallback}>
              Use Simulation (not live)
            </button>
          )}
        </div>
      )}
      {(lab.slices ?? []).length > 0 && (
        <table className="tbl" style={{ marginTop: 8 }} data-testid="lab-slices">
          <thead>
            <tr><th>Slice</th><th>S-NSSAI</th><th>gNB</th><th>UE registered</th><th>PDU session</th><th>Tunnel</th><th>Traffic</th></tr>
          </thead>
          <tbody>
            {(lab.slices ?? []).map((x) => (
              <tr key={x.slice} data-slice={x.slice}>
                <td>{x.slice} · {SLICES[x.slice - 1] ?? x.name}</td>
                <td className="mono">{x.snssai}</td>
                <td><Chip tone={x.gnb_up ? "teal" : "rose"}>{x.gnb_up ? "up" : "down"}</Chip></td>
                <td>{yes(x.registered, "Yes", "No")}</td>
                <td>{yes(x.pdu_session, "Established", "None")}</td>
                <td className="mono" title={x.ue_address ?? undefined}>{x.tunnel ?? "none"}</td>
                <td className="mono">{x.traffic_mbps == null ? "n/a" : `${x.traffic_mbps.toFixed(x.traffic_mbps < 10 ? 1 : 0)} Mbps`}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {(lab.services ?? []).length > 0 && (
        <>
          <div className="sub" style={{ marginTop: 10 }}>Services</div>
          <div className="row" style={{ gap: 6, marginTop: 4, flexWrap: "wrap" }} data-testid="lab-services">
            {(lab.services ?? []).map((v) => (
              <Chip key={v.name} tone={v.up ? "teal" : "rose"}>{v.up ? v.name : `${v.name}: down`}</Chip>
            ))}
          </div>
        </>
      )}
      {job && (
        <div role="status" data-testid="lab-job" style={{ marginTop: 8 }}>
          <div className="sub">
            {ACTION_LABEL[job.action]}: {running ? "running…" : job.exit_code === 0 ? "finished" : `failed (exit code ${job.exit_code})`}
          </div>
          {(job.output ?? []).length > 0 && <pre className="job-log mono">{(job.output ?? []).join("\n")}</pre>}
        </div>
      )}
      {error && <div role="alert" className="bad" style={{ marginTop: 8 }}>{error}</div>}
      <div className="note" style={{ marginTop: 8 }}>
        Shows real registration and session state read from the lab. If the lab is down this card turns red, no frames are stored, and the app offers Simulation labelled "not live".
      </div>
    </div>
  );
}

function ReasonerCard({ llm, pending, error, onChoose }: { llm: LlmSetting; pending: boolean; error: string | null; onChoose: (p: LlmSetting["selected"]) => void }) {
  const current = llm.options.find((o) => o.name === llm.selected);
  return (
    <>
      <label className="lab" htmlFor="llm-provider" style={{ display: "block", marginTop: 8 }}>Provider</label>
      <select id="llm-provider" className="field" value={llm.selected} disabled={pending} onChange={(e) => onChoose(e.target.value as LlmSetting["selected"])}>
        {llm.options.map((o) => (
          <option key={o.name} value={o.name} disabled={!o.enabled}>{o.label}{o.enabled ? "" : " (not configured)"}</option>
        ))}
      </select>
      <label className="lab" htmlFor="llm-model" style={{ display: "block", marginTop: 8 }}>Model</label>
      <select id="llm-model" className="field mono" disabled value={current?.model ?? ""} onChange={() => undefined}>
        <option value={current?.model ?? ""}>{llm.selected === "offline" ? "built-in rules" : (current?.model ?? "n/a")}</option>
      </select>
      {error && <div role="alert" className="bad" style={{ marginTop: 6 }}>{error}</div>}
      <div className={`note${llm.available === false ? " warn" : ""}`} style={{ marginTop: 8 }} data-testid="llm-status">
        {llm.available === false
          ? `${current?.label ?? llm.selected} is not answering, so the offline rules will be used. ${current?.reason ?? ""}`
          : llm.selected === "offline"
            ? "Built-in rules answer; no model is called."
            : `Ready. A diagnosis waits at most ${llm.budget_s ?? "?"} s for the model.${llm.automatic ? " Chosen automatically." : ""}`}
      </div>
      <div className="note" style={{ marginTop: 8 }}>{llm.note}</div>
      {llm.options.some((o) => !o.enabled) && (
        <details className="note" style={{ marginTop: 6 }} data-testid="llm-keys">
          <summary style={{ cursor: "pointer" }}>{llm.options.filter((o) => !o.enabled).length} providers not configured</summary>
          <ul style={{ margin: "4px 0 0", paddingLeft: 16 }}>
            {llm.options.filter((o) => !o.enabled).map((o) => (
              <li key={o.name}>{o.label}: {o.reason}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  );
}

export default function Sources() {
  const qc = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources, refetchInterval: 5000 });
  const lab = useQuery({ queryKey: ["lab"], queryFn: api.labStatus, refetchInterval: 5000 });
  const health = useQuery({ queryKey: ["source-health"], queryFn: api.sourceHealth, refetchInterval: 5000 });
  const availability = useQuery({ queryKey: ["availability"], queryFn: api.availability, refetchInterval: 10000 });
  const observatory = useQuery({ queryKey: ["observatory"], queryFn: api.observatory, refetchInterval: 15000 });
  const llm = useQuery({ queryKey: ["llm"], queryFn: api.llm });
  const [metric, setMetric] = useState("latency_ms");
  const switchTo = useMutation({
    mutationFn: (v: { source: SourceStatus["source"]; fallback?: boolean }) => api.switchSource(v.source, v.fallback ?? false),
    onSuccess: (r) => {
      qc.setQueryData(["sources"], r);
      void qc.invalidateQueries();
    },
  });
  const labAction = useMutation({
    mutationFn: (a: LabAction) => api.labAction(a),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["lab"] }),
  });
  const choose = useMutation({
    mutationFn: (p: LlmSetting["selected"]) => api.selectLlm(p),
    onSuccess: (r) => qc.setQueryData(["llm"], r),
  });
  const st = (q: { data: unknown; isError: boolean }): DataStatus => (q.data ? (q.isError ? "disconnected" : "ready") : q.isError ? "error" : "loading");
  const active = (Array.isArray(sources.data) ? sources.data : []).find((x) => x.active)?.source;
  const nodeRows = availability.data?.nodes ?? [];
  const healthRows = Array.isArray(health.data) ? health.data : [];
  const reasons = Object.entries(availability.data?.reject_reasons ?? {});

  return (
    <>
      {switchTo.isError && <div role="alert" className="bad">{(switchTo.error as Error).message}</div>}
      <DataState status={st(sources)} errorText="Source status could not be loaded. Check that the backend is running, then retry." onRetry={() => void sources.refetch()} minHeight={110}>
        <SourceCards sources={sources.data ?? []} busy={switchTo.isPending} onSwitch={(v) => switchTo.mutate(v)} />
      </DataState>

      <div className="row" style={{ alignItems: "stretch" }}>
        <DenseCard className="f1" style={lab.data && !lab.data.up ? { borderColor: "rgba(251,113,133,.7)" } : undefined}>
          <DataState status={st(lab)} errorText="Lab status could not be loaded. Check that the backend is running, then retry." onRetry={() => void lab.refetch()} minHeight={260}>
            {lab.data && (
              <LabCard lab={lab.data} activeSource={active} busy={labAction.isPending} error={labAction.isError ? (labAction.error as Error).message : null} onAction={(a) => labAction.mutate(a)} onFallback={() => switchTo.mutate({ source: "simulation", fallback: true })} />
            )}
          </DataState>
        </DenseCard>
        <DenseCard className="f1">
          <span className="t">Metric availability · quality per KPI<InfoTip term="metric_quality" /></span>
          <div className="sub">Latest tick, {availability.data?.source_label ?? "…"} · hover a row for the method</div>
          <DataState status={availability.data && nodeRows.length === 0 ? "empty" : st(availability)} emptyText="No frames stored for this source yet, so there is no quality to report." onRetry={() => void availability.refetch()} minHeight={220}>
            <div className="scroll" style={{ maxHeight: 320, marginTop: 6 }}>
              <table className="tbl" data-testid="availability">
                <thead><tr><th>Node</th><th>KPI</th><th>Quality</th></tr></thead>
                <tbody>
                  {nodeRows.map((r) => (
                    <tr key={`${r.node_id}-${r.metric}`} data-node={r.node_id} data-metric={r.metric} title={r.method}>
                      <td className="mono">{r.node_id}</td>
                      <td className="mono">{r.metric}</td>
                      <td><QualityChip quality={r.quality} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </DataState>
          <div className="note" style={{ marginTop: 8 }}>Every value says how it was obtained. Nothing derived or substituted is ever shown as measured.</div>
        </DenseCard>
      </div>

      <DenseCard>
        <DataState status={st(observatory)} errorText="The Observatory could not be loaded. Check that the backend is running, then retry." onRetry={() => void observatory.refetch()} minHeight={140}>
          {observatory.data && <ObservatoryCard o={observatory.data} metric={metric} setMetric={setMetric} />}
        </DataState>
      </DenseCard>

      <div className="row" style={{ alignItems: "stretch" }}>
        <UploadZone kind="telemetry" title="Upload telemetry" hint="Drop a CSV or JSON file" kinds={["csv", "json"]} note="Up to 10 MB. Checks timestamps, IDs, units and missing values. Invalid files are rejected and nothing is stored." />
        <UploadZone kind="topology" title="Upload topology" hint="Drop a topology JSON file" kinds={["json"]} note="Nodes, edges and slice IDs are validated. The built-in 12-node blueprint stays live; an uploaded topology only validates telemetry uploads." />
        <DenseCard className="f1">
          <span className="t">Source health<InfoTip term="data_source" /></span>
          <DataState status={healthRows.length ? st(health) : health.isError ? "error" : "loading"} onRetry={() => void health.refetch()} minHeight={120}>
            <table className="tbl" style={{ marginTop: 6 }} data-testid="source-health">
              <thead><tr><th>Source</th><th>Frames / min</th><th>Rejected</th></tr></thead>
              <tbody>
                {healthRows.map((r) => (
                  <tr key={r.source} data-row={r.source}>
                    <td>{r.label}</td>
                    <td className="mono">{fmt(r.frames_per_min)}</td>
                    <td className="mono">{fmt(r.rejected)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </DataState>
          <div className="note" style={{ marginTop: 8 }}>Rejected frames are stored with their reason and never shown as data.</div>
          {reasons.length > 0 && <div className="note">Top reject reasons: {reasons.map(([r, n]) => `${r} (${n})`).join("; ")}</div>}
        </DenseCard>
        <DenseCard className="f1" data-testid="llm-card">
          <div className="row between center">
            <span className="t">Diagnosis reasoner<InfoTip term="llm_reasoner" /><InfoTip term="offline_rules" /></span>
            {llm.data && <Chip tone={llm.data.active_label.startsWith("LLM") ? "vio" : "gray"}>{llm.data.active_label}</Chip>}
          </div>
          <DataState status={st(llm)} onRetry={() => void llm.refetch()} minHeight={100}>
            {llm.data && <ReasonerCard llm={llm.data} pending={choose.isPending} error={choose.isError ? (choose.error as Error).message : null} onChoose={(p) => choose.mutate(p)} />}
          </DataState>
        </DenseCard>
      </div>
    </>
  );
}
