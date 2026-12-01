import { useEffect } from "react";
import { NavLink, Outlet, useLocation, useSearchParams } from "react-router-dom";
import { useLive } from "../live/store";
import { useLiveConnection } from "../live/useLive";
import { elapsed, getIncident } from "../mocks";
import { useUi } from "../store/ui";
import { Chip, riskTone } from "./ui";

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
  const select = (id: string | null) => {
    setStored(id);
    const next = new URLSearchParams(params);
    if (id) next.set("incident", id);
    else next.delete("incident");
    setParams(next, { replace: true });
  };
  return { incidentId: fromUrl ?? null, select };
}


export function Header() {
  const sourceLabel = useLive((s) => s.sourceLabel);
  const fallback = useLive((s) => s.fallbackActive);
  const link = useLive((s) => s.link);
  const { incidentId } = useIncidentId();
  const reduce = useUi((s) => s.reduceMotion);
  const setReduce = useUi((s) => s.setReduceMotion);
  const search = incidentId ? `?incident=${encodeURIComponent(incidentId)}` : "";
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
      <span className={`src-pill ${fallback ? "amber" : "sim"}`} style={{ marginLeft: 0 }} aria-label="Data source">
        {sourceLabel}
      </span>
    </header>
  );
}

export function IncidentBar() {
  const sourceLabel = useLive((s) => s.sourceLabel);
  const { incidentId, select } = useIncidentId();
  if (!incidentId) return null; // hidden when no incident is selected
  const inc = getIncident(incidentId);
  if (!inc) {
    return (
      <div className="inc-bar amber" role="alert">
        <span className="dot amber" />
        <span className="mono" style={{ fontWeight: 500 }}>{incidentId}</span>
        <span>Incident not found. Pick another incident or clear the selection.</span>
        <button className="btn2 sm" style={{ marginLeft: "auto" }} onClick={() => select(null)}>
          Clear incident
        </button>
      </div>
    );
  }
  const score = inc.prediction?.score;
  return (
    <div className={`inc-bar${inc.status === "escalated" ? " amber" : ""}`} aria-label="Selected incident">
      <span className={`dot${inc.status === "escalated" ? " amber" : ""}`} />
      <span className="mono" style={{ fontWeight: 500 }}>{inc.id}</span>
      <span style={{ fontWeight: 500 }}>{inc.title}</span>
      {score != null && <Chip tone={riskTone(score)}>Risk {score.toFixed(2)}</Chip>}
      {inc.prediction && <Chip tone="vio" mono>{inc.prediction.mechanism}</Chip>}
      <span className="sub" style={{ marginLeft: "auto" }}>
        {inc.slice_id} · open {elapsed(inc.opened_at)} · {sourceLabel}
      </span>
      <button className="btn2 sm" onClick={() => select(null)} aria-label="Clear incident">
        Clear
      </button>
    </div>
  );
}

export function Layout() {
  useLiveConnection();
  const onDashboard = useLocation().pathname === "/";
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
        {!onDashboard && (
          <div className="note" role="note" data-testid="sample-notice">
            Sample values from the Stage 0 interface mock. Only the Dashboard is connected to live simulation data so far.
          </div>
        )}
        <main style={{ display: "flex", flexDirection: "column", gap: 16 }}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}
