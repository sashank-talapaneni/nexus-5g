import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { NavLink, Outlet, useSearchParams } from "react-router-dom";
import { elapsedBetween } from "../live/derive";
import { latestTick, newestLiveIncident, useLive } from "../live/store";
import { useLiveConnection } from "../live/useLive";
import { useIncident } from "../live/useIncident";
import type { Incident } from "../api/types";
import { useUi } from "../store/ui";
import { CalibrationChip, Chip, intervalText, riskTone } from "./ui";
import { InfoTip } from "./InfoTip";
import { termFor } from "../explain/glossary";

export const NAV = [
  { to: "/", label: "Dashboard", end: true },
  { to: "/topology", label: "Topology and twin" },
  { to: "/diagnosis", label: "Diagnosis" },
  { to: "/intelligence", label: "Intelligence" },
  { to: "/sources", label: "Data sources" },
  { to: "/audit", label: "Validation and audit" },
];

/** The selected incident lives in ?incident= (source of truth on load) and is mirrored in the store. */
export function useIncidentId() {
  const [params, setParams] = useSearchParams();
  const stored = useUi((s) => s.incidentId);
  const setStored = useUi((s) => s.setIncidentId);
  const fromUrl = params.get("incident");
  useEffect(() => {
    if (fromUrl && fromUrl !== stored) setStored(fromUrl);
  }, [fromUrl, stored, setStored]);
  const dismiss = useUi((s) => s.dismiss);
  const select = (id: string | null) => {
    if (id === null && fromUrl) dismiss(fromUrl);
    setStored(id);
    const next = new URLSearchParams(params);
    if (id) next.set("incident", id);
    else next.delete("incident");
    setParams(next, { replace: true });
  };
  return { incidentId: fromUrl ?? null, select };
}


/** The selected node lives in ?node= (source of truth) and is mirrored in the store. */
export function useSelectedNode(fallback = "upf_1") {
  const [params, setParams] = useSearchParams();
  const stored = useUi((s) => s.selectedNode);
  const setStored = useUi((s) => s.setSelectedNode);
  const fromUrl = params.get("node");
  const node = fromUrl ?? stored ?? fallback;
  useEffect(() => {
    if (fromUrl && fromUrl !== stored) setStored(fromUrl);
  }, [fromUrl, stored, setStored]);
  const select = (id: string) => {
    setStored(id);
    const next = new URLSearchParams(params);
    next.set("node", id);
    setParams(next, { replace: true });
  };
  return { node, explicit: !!fromUrl, select };
}

/** Brings the newest live incident into the bar when none is selected (and not dismissed). */
function useAutoSelectIncident() {
  const incidents = useLive((s) => s.incidents);
  const loaded = useLive((s) => s.loaded);
  const dismissed = useUi((s) => s.dismissed);
  const { incidentId, select } = useIncidentId();
  const live = newestLiveIncident(incidents);
  const seen = useRef<string | null | undefined>(undefined);
  useEffect(() => {
    if (!loaded) return;
    const first = seen.current === undefined;
    const isNew = !first && live?.id !== seen.current;
    seen.current = live?.id ?? null;
    if (!live || dismissed.includes(live.id)) return;
    if (!incidentId) {
      select(live.id);
      return;
    }
    // A new incident opened while the selected one is over: follow the new one.
    const current = incidents[incidentId];
    const over = !current || current.status === "resolved" || current.status === "closed";
    if (isNew && over && current) select(live.id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, incidentId, live?.id, dismissed.length]);
}


export function Header() {
  const sourceLabel = useLive((s) => s.sourceLabel);
  const fallback = useLive((s) => s.fallbackActive);
  const link = useLive((s) => s.link);
  // the pill follows the real source status: amber for fallback, placeholder or a source that is down (T62)
  const sources = useQuery({ queryKey: ["sources"], queryFn: api.sources, refetchInterval: 5000 });
  const active = Array.isArray(sources.data) ? sources.data.find((x) => x.active) : undefined;
  const amber = fallback || !!active?.fallback_active || !!active?.placeholder || (!!active && active.source !== "simulation" && active.health !== "ok");
  const loaded = useLive((s) => s.loaded);
  const pillLabel = active?.label ?? (loaded ? sourceLabel : "Source loading");
  const connectedLive = !amber && active?.source === "open5gs_live";
  const { incidentId } = useIncidentId();
  const reduce = useUi((s) => s.reduceMotion);
  const setReduce = useUi((s) => s.setReduceMotion);
  const chosenNode = useUi((s) => (s.nodeChosen ? s.selectedNode : null));
  const carried = new URLSearchParams();
  if (incidentId) carried.set("incident", incidentId);
  if (chosenNode) carried.set("node", chosenNode);
  const search = carried.size ? `?${carried}` : "";
  return (
    <header className="hdr">
      <div className="logo" style={{ display: "flex", alignItems: "center", gap: 10, fontWeight: 700, fontSize: 17 }}>
        <svg width="26" height="26" viewBox="0 0 26 26" aria-hidden="true">
          <rect x="2" y="2" width="22" height="22" rx="7" fill="#8b5cf6" />
          <path d="M8 18V8l10 10V8" stroke="#fff" strokeWidth="2.2" fill="none" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
        NEXUS-5G
      </div>
      <nav aria-label="Sections" style={{ display: "flex", gap: 4, marginLeft: 8 }}>
        {NAV.map((n) => (
          <NavLink
            key={n.to}
            to={{ pathname: n.to, search }}
            end={n.end}
            className={({ isActive }) => `nav-pill${isActive ? " on" : ""}`}
          >
            {n.label}
          </NavLink>
        ))}
      </nav>
      <label className="sub" style={{ marginLeft: "auto", display: "flex", gap: 6, alignItems: "center", cursor: "pointer" }}>
        <input type="checkbox" checked={reduce} onChange={(e) => setReduce(e.target.checked)} />
        Reduce motion
      </label>
      <span className="sub" data-testid="link-status" role="status">
        {link === "live" ? "Live" : link === "connecting" ? "Connecting..." : "Reconnecting..."}
      </span>
      <span className={`src-pill ${amber ? "amber" : connectedLive ? "live" : "sim"}`} style={{ marginLeft: 0 }} aria-label="Data source">
        {pillLabel}
      </span>
      <InfoTip term={termFor(active?.source, "data_source")} label="data source" />
    </header>
  );
}

/** The bar names the source of the incident itself, so it is right before the stream has loaded and
 * an earlier incident is never relabelled by switching the source. */
const SOURCE_NAME: Record<Incident["source"], string> = {
  simulation: "Simulation data",
  open5gs_live: "Open5GS live",
  open5gs_recorded: "Open5GS recorded session",
  upload: "Uploaded data",
};

export function IncidentBar() {
  const ticks = useLive((s) => s.ticks);
  const { incidentId, select } = useIncidentId();
  const lookup = useIncident(incidentId);
  if (!incidentId) return null; // hidden when no incident is selected
  const inc: Incident | undefined = lookup.status === "ready" ? lookup.incident : undefined;
  if (!inc) {
    return (
      <div className="inc-bar amber" role="alert">
        <span className="dot amber" />
        <span className="mono" style={{ fontWeight: 500 }}>{incidentId}</span>
        <span>{lookup.status === "loading" ? "Loading incident..." : lookup.status === "error" ? "The incident could not be loaded. Check that the backend is running." : "Incident not found. Pick another incident or clear the selection."}</span>
        <button className="btn2 sm" style={{ marginLeft: "auto" }} onClick={() => select(null)}>
          Clear incident
        </button>
      </div>
    );
  }
  const score = inc.prediction?.score ?? inc.peak_score ?? null;
  const resolved = inc.status === "resolved" || inc.status === "closed";
  const amber = inc.status === "escalated";
  const nowTs = (resolved ? inc.closed_at : latestTick(ticks)?.ts) ?? inc.opened_at;
  const age = elapsedBetween(inc.opened_at, nowTs);
  return (
    <div className={`inc-bar${amber ? " amber" : ""}`} aria-label="Selected incident" data-testid="incident-bar">
      <span className={`dot${amber ? " amber" : ""}`} />
      <span className="mono" style={{ fontWeight: 500 }}>{inc.id}</span>
      <span style={{ fontWeight: 500 }}>{inc.title}</span>
      {score != null && <Chip tone={riskTone(score)}>{`Risk ${score.toFixed(2)}`}</Chip>}
      {inc.prediction && <Chip tone="vio" mono>{inc.prediction.mechanism}</Chip>}
      {inc.prediction && <CalibrationChip pred={inc.prediction} />}
      {intervalText(inc.prediction) && <span className="mono sub">{intervalText(inc.prediction)}</span>}
      <Chip tone={resolved ? "gray" : "amber"}>{inc.status.charAt(0).toUpperCase() + inc.status.slice(1)}</Chip>
      <span className="sub" style={{ marginLeft: "auto" }}>
        {inc.slice_id} · {resolved ? "lasted" : "open"} {age} · {SOURCE_NAME[inc.source]}
      </span>
      <button className="btn2 sm" onClick={() => select(null)} aria-label="Clear incident">
        Clear
      </button>
    </div>
  );
}

export function Layout() {
  useLiveConnection();
  useAutoSelectIncident();
  return (
    <div style={{ position: "relative", minHeight: "100vh", overflow: "hidden" }}>
      <div className="blobs" aria-hidden="true">
        <div className="blob" style={{ left: -160, top: -180, width: 720, height: 720, background: "radial-gradient(circle,rgba(139,92,246,.5),transparent 65%)" }} />
        <div className="blob" style={{ right: -200, top: 200, width: 760, height: 760, background: "radial-gradient(circle,rgba(244,63,94,.28),transparent 65%)" }} />
        <div className="blob" style={{ left: "25%", bottom: -320, width: 800, height: 640, background: "radial-gradient(circle,rgba(56,189,248,.24),transparent 65%)" }} />
      </div>
      <div className="narrow-notice" role="note">
        NEXUS-5G is best on a laptop or larger. Open it in a window at least 1024 px wide.
      </div>
      <div className="app-wrap" style={{ position: "relative", zIndex: 1, maxWidth: 1440, margin: "0 auto", padding: "22px 32px", display: "flex", flexDirection: "column", gap: 16 }}>
        <Header />
        <IncidentBar />
        <main style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
