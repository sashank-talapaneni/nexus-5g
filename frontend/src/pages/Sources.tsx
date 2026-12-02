import { useRef, useState, type DragEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, uploadFile } from "../api/client";
import type { MetricDistribution, Observatory, SourceStatus, UploadResult } from "../api/types";
import { DataState, type DataStatus } from "../components/DataState";
import { Chip, DenseCard, GlassCard } from "../components/ui";
import { hms } from "../live/derive";

const HEALTH: Record<SourceStatus["health"], { tone: "teal" | "gray" | "amber" | "rose"; text: string }> = {
  ok: { tone: "teal", text: "Available" },
  degraded: { tone: "amber", text: "Degraded" },
  down: { tone: "rose", text: "Down" },
  not_configured: { tone: "gray", text: "Not connected" },
};
const QUALITY_TONE = { measured: "teal", derived: "vio", substituted: "amber", unavailable: "gray" } as const;
const KIND_LABEL = { simulated: "Simulated", real: "Real Open5GS data", uploaded: "Uploaded file" } as const;
const KIND_TONE = { simulated: "gray", real: "teal", uploaded: "vio" } as const;
const LEVEL_TONE = { low: "teal", moderate: "amber", high: "rose", unavailable: "gray" } as const;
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
      <div className="row between center">
        <span className="t">Observatory</span>
        <Chip tone={LEVEL_TONE[o.level]}>
          {o.divergence == null ? "No divergence score" : `${o.level[0].toUpperCase()}${o.level.slice(1)} divergence ${o.divergence.toFixed(2)}`}
        </Chip>
      </div>
      <div className="sub">Active: {o.active_label} · Shadow: {o.shadow_label ?? "none"}</div>
      <div className="row" style={{ gap: 6, marginTop: 6, flexWrap: "wrap" }}>
        <Chip tone={KIND_TONE[o.active_kind]}>{`Active: ${KIND_LABEL[o.active_kind]}`}</Chip>
        {o.shadow_kind && <Chip tone={KIND_TONE[o.shadow_kind]}>{`Shadow: ${KIND_LABEL[o.shadow_kind]}`}</Chip>}
      </div>
      <div className="note" style={{ marginTop: 6 }} data-testid="kind-note">{o.kind_note}</div>
      {d ? (
        <>
          <div className="row" style={{ gap: 6, margin: "8px 0 0", flexWrap: "wrap" }}>
            {o.distributions.map((x) => (
              <button key={x.metric} className={`btn2 sm${x.metric === d.metric ? " active" : ""}`} aria-pressed={x.metric === d.metric} onClick={() => setMetric(x.metric)} style={x.metric === d.metric ? { background: "rgba(139,92,246,.35)" } : undefined}>
                {x.metric}
              </button>
            ))}
          </div>
          <div className="sub" style={{ marginTop: 6 }}>
            {d.metric} ({d.unit}): active n={fmt(d.active_n)}, shadow n={fmt(d.shadow_n)} · divergence {d.divergence == null ? "n/a (too few values)" : d.divergence.toFixed(3)}
          </div>
          <Histogram d={d} />
          <div className="row" style={{ gap: 14 }}>
            <span className="sub"><b style={{ color: "#a78bfa" }}>■</b> Active</span>
            <span className="sub"><b className="warn">■</b> Shadow</span>
          </div>
        </>
      ) : (
        <div className="note" style={{ marginTop: 10 }} data-testid="observatory-empty">{o.unavailable_reason}</div>
      )}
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
      <div className="note" style={{ marginTop: 8 }} data-testid="observatory-disclaimer">{o.disclaimer}</div>
    </div>
  );
}

export default function Sources() {
  const qc = useQueryClient();
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources, refetchInterval: 5000 });
  const monitoring = useQuery({ queryKey: ["monitoring"], queryFn: api.monitoring, refetchInterval: 5000 });
  const availability = useQuery({ queryKey: ["availability"], queryFn: api.availability, refetchInterval: 10000 });
  const observatory = useQuery({ queryKey: ["observatory"], queryFn: api.observatory, refetchInterval: 15000 });
  const uploads = useQuery({ queryKey: ["uploads"], queryFn: api.uploads });
  const llm = useQuery({ queryKey: ["llm"], queryFn: api.llm });
  const [metric, setMetric] = useState("latency_ms");
  const switchTo = useMutation({
    mutationFn: (v: { source: SourceStatus["source"]; fallback?: boolean }) => api.switchSource(v.source, v.fallback ?? false),
    onSuccess: (r) => {
      qc.setQueryData(["sources"], r);
      void qc.invalidateQueries();
    },
  });
  const choose = useMutation({
    mutationFn: (p: "offline" | "anthropic" | "openai" | "ollama") => api.selectLlm(p),
    onSuccess: (r) => qc.setQueryData(["llm"], r),
  });
  const st = (q: { data: unknown; isError: boolean }): DataStatus => (q.data ? "ready" : q.isError ? "error" : "loading");
  const mon = monitoring.data;

  return (
    <>
      <DataState status={st(sources)} errorText="Source status could not be loaded. Check that the backend is running, then retry." onRetry={() => void sources.refetch()} minHeight={110}>
        <div className="row" data-testid="source-cards">
          {(sources.data ?? []).map((s) => {
            const bad = s.active && s.source !== "simulation" && s.health !== "ok";
            const h = bad ? HEALTH[s.health] : s.active ? { tone: "teal" as const, text: "Active" } : HEALTH[s.health];
            const Card = s.active ? GlassCard : DenseCard;
            return (
              <Card key={s.source} className="f1" style={s.active ? { borderColor: bad || s.fallback_active ? "rgba(251,191,36,.7)" : "rgba(167,139,250,.6)" } : undefined}>
                <div data-source={s.source} data-health={s.health} data-active={String(s.active)}>
                  <div className="row between"><span className="t">{s.label.replace(" data", "").replace(" session", "")}</span><Chip tone={s.source === "open5gs_recorded" && !s.active && s.health === "not_configured" ? "vio" : h.tone}>{h.text}</Chip></div>
                  <div className="note" style={{ marginTop: 8 }}>{s.detail ?? ""}</div>
                  {s.last_frame_at && <div className="sub mono" style={{ marginTop: 4 }}>Last frame {hms(s.last_frame_at)}</div>}
                  <div className="row" style={{ marginTop: 6, gap: 6, flexWrap: "wrap" }}>
                    {s.fallback_active && <Chip tone="amber">Fallback: not live telemetry</Chip>}
                    {s.placeholder && <Chip tone="amber">Placeholder, not a real capture</Chip>}
                    {s.source === "open5gs_recorded" && !s.placeholder && !s.fallback_active && <Chip tone="vio">Recorded, never live</Chip>}
                  </div>
                  <div className="row" style={{ marginTop: 8, gap: 6 }}>
                    {s.offer_fallback && (
                      <button className="btn2 sm" data-testid="switch-fallback" disabled={switchTo.isPending} onClick={() => switchTo.mutate({ source: "simulation", fallback: true })}>
                        Switch to simulation (not live)
                      </button>
                    )}
                    {s.selectable && !s.active && (
                      <button className="btn2 sm" data-testid={`use-${s.source}`} disabled={switchTo.isPending} onClick={() => switchTo.mutate({ source: s.source })}>
                        Use this source
                      </button>
                    )}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      </DataState>
      <div className="row" style={{ minHeight: 290 }}>
        <UploadZone kind="telemetry" title="Upload telemetry" hint="Drop a CSV or JSON file" kinds={["csv", "json"]} note="Up to 10 MB. Checked for timestamps, node IDs, numeric values and units before anything is stored. Fractions 0-1, ms, Mbps. A file with any problem stores nothing. Stored as Uploaded data, never mixed into the live stream." />
        <UploadZone kind="topology" title="Upload topology" hint="Drop a topology JSON" kinds={["json"]} note="Optional. The built-in 12-node blueprint stays live; an uploaded topology only validates telemetry uploads." />
        <DenseCard className="f1">
          <div className="row between"><span className="t">Source health</span><span className="sub">This app, now</span></div>
          <DataState status={st(monitoring)} onRetry={() => void monitoring.refetch()} minHeight={160}>
            {mon && (
              <table className="tbl" style={{ marginTop: 4 }} data-testid="source-health">
                <tbody>
                  <tr><td>Source</td><td>{mon.source_label}</td></tr>
                  <tr><td>Frames stored this run</td><td className="mono">{fmt(mon.frames_accepted)}</td></tr>
                  <tr><td>Invalid frames rejected</td><td className="mono">{fmt(mon.frames_rejected)}</td></tr>
                  <tr><td>Last frame</td><td className="mono">{mon.last_frame_at ? hms(mon.last_frame_at) : "none yet"}</td></tr>
                  <tr><td>WebSocket clients</td><td className="mono">{mon.websocket_clients}</td></tr>
                  <tr><td>Uploads stored</td><td className="mono">{uploads.data ? uploads.data.uploads.length : "…"}</td></tr>
                </tbody>
              </table>
            )}
          </DataState>
          {availability.data && Object.keys(availability.data.reject_reasons ?? {}).length > 0 && (
            <div className="note" style={{ marginTop: 6 }}>Top reject reasons: {Object.entries(availability.data.reject_reasons ?? {}).map(([r, n]) => `${r} (${n})`).join("; ")}</div>
          )}
        </DenseCard>
      </div>
      <div className="row" style={{ minHeight: 540 }}>
        <div className="col" style={{ flex: 1.5 }}>
          <DenseCard>
            <div className="row between"><span className="t">Metric availability</span><span className="sub">Latest tick, {availability.data?.source_label ?? "…"} · nothing is hidden or invented</span></div>
            <DataState status={st(availability)} onRetry={() => void availability.refetch()} minHeight={200}>
              <table className="tbl" style={{ marginTop: 4 }} data-testid="availability">
                <thead><tr><th>Metric</th><th>Source or derivation</th><th>Unit</th><th>Quality</th></tr></thead>
                <tbody>
                  {(availability.data?.rows ?? []).map((r) => (
                    <tr key={r.metric} data-metric={r.metric}>
                      <td>{r.label}</td>
                      <td className="sub">{r.source_or_derivation}</td>
                      <td className="mono">{r.unit}</td>
                      <td>
                        <Chip tone={QUALITY_TONE[r.quality]}>{r.quality[0].toUpperCase() + r.quality.slice(1)}</Chip>
                        {Object.keys(r.counts ?? {}).length > 1 && <span className="sub"> {Object.entries(r.counts ?? {}).map(([k, v]) => `${v} ${k}`).join(", ")}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </DataState>
          </DenseCard>
          <DenseCard data-testid="llm-card">
            <div className="row between center">
              <span className="t">Diagnosis provider</span>
              {llm.data && <Chip tone={llm.data.active_label === "LLM" ? "vio" : "gray"}>{llm.data.active_label}</Chip>}
            </div>
            <DataState status={st(llm)} onRetry={() => void llm.refetch()} minHeight={100}>
              <div role="radiogroup" aria-label="Diagnosis provider" style={{ marginTop: 6 }}>
                {(llm.data?.options ?? []).map((o) => (
                  <label key={o.name} className="row center" style={{ gap: 8, margin: "5px 0", opacity: o.enabled ? 1 : 0.6 }}>
                    <input type="radio" name="llm" value={o.name} checked={llm.data?.selected === o.name} disabled={!o.enabled || choose.isPending} onChange={() => choose.mutate(o.name)} />
                    <span>{o.label}{o.model && o.name !== "offline" ? ` (${o.model})` : ""}</span>
                    {!o.enabled && <span className="sub">{o.reason}</span>}
                  </label>
                ))}
              </div>
              {choose.isError && <div role="alert" className="bad">{(choose.error as Error).message}</div>}
              <div className="note" style={{ marginTop: 6 }}>{llm.data?.note}</div>
            </DataState>
          </DenseCard>
        </div>
        <DenseCard className="f1">
          <DataState status={st(observatory)} errorText="The Observatory could not be loaded. Check that the backend is running, then retry." onRetry={() => void observatory.refetch()} minHeight={300}>
            {observatory.data && <ObservatoryCard o={observatory.data} metric={metric} setMetric={setMetric} />}
          </DataState>
        </DenseCard>
      </div>
    </>
  );
}
