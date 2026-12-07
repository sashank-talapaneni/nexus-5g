import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { LiveConnection } from "../live/connection";
import { mergeAlerts, newestLiveIncident, useLive } from "../live/store";
import { hms, statusOf } from "../live/derive";
import { useUi } from "../store/ui";
import {
  FakeSocket,
  alertOf,
  incidentOf,
  installNetwork,
  neighbourhoodOf,
  nodeDetailOf,
  prediction,
  routes,
  stateOf,
  tsAt,
} from "./fakes";

function Where() {
  const l = useLocation();
  return <div data-testid="loc">{l.pathname + l.search}</div>;
}

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

/** Scores for a congested eMBB slice: upf_1 loudest, neighbours following, the rest quiet. */
const NODES = ["gnb_1", "router_1", "upf_1", "app_1", "gnb_2", "router_2", "upf_2", "app_2", "gnb_3", "router_3", "upf_3", "app_3"];
const SCORES: Record<string, number> = { upf_1: 0.95, app_1: 0.8, router_1: 0.5 };
const predictionsOf = () => NODES.map((n) => prediction(n, SCORES[n] ?? 0.04));

function faultState() {
  return stateOf([0, 1, 2], {
    predictions: predictionsOf(),
    engine: { warming_up: false, scored_nodes: 12, total_nodes: 12, mechanism: "heuristic_fallback" },
  });
}

const faultNetwork = (overrides = {}) =>
  installNetwork(
    routes({
      state: faultState(),
      incidents: [incidentOf()],
      alerts: [alertOf("ALT-00002", "upf_1", 0.95), alertOf("ALT-00001", "app_1", 0.9)],
      ...overrides,
    }),
  );

beforeEach(() => {
  useUi.setState({ incidentId: null, selectedNode: "upf_1", dismissed: [] });
});

describe("live store, Stage 2", () => {
  it("merges alerts newest first, de-duplicated by id and capped", () => {
    const a = alertOf("ALT-00001", "upf_1", 0.7);
    const b = { ...alertOf("ALT-00002", "app_1", 0.5), timestamp: tsAt(9) };
    const merged = mergeAlerts([a], [b, { ...a, severity: "fault" as const, score: 0.9 }]);
    expect(merged.map((x) => x.id)).toEqual(["ALT-00002", "ALT-00001"]);
    expect(merged[1].score).toBe(0.9); // same id replaces, never duplicates
    const many = Array.from({ length: 80 }, (_, i) => ({ ...alertOf(`ALT-${String(i).padStart(5, "0")}`, "upf_1", 0.7), timestamp: tsAt(i) }));
    expect(mergeAlerts([], many)).toHaveLength(50);
  });

  it("finds the newest live incident and ignores resolved ones", () => {
    const resolved = incidentOf({ id: "INC-002", status: "resolved" });
    const live = incidentOf({ id: "INC-001" });
    expect(newestLiveIncident({ "INC-001": live, "INC-002": resolved })?.id).toBe("INC-001");
    expect(newestLiveIncident({ "INC-002": resolved })).toBeUndefined();
  });

  it("maps scores to the same status bands as config/scoring.yaml", () => {
    expect([0.1, 0.35, 0.6, null].map(statusOf)).toEqual(["nom", "warn", "fault", "nom"]);
  });

  it("predictions arriving over the stream replace the previous ones and end warm-up", () => {
    useLive.getState().applyState(stateOf([0]));
    expect(useLive.getState().engine?.warming_up).toBe(true);
    useLive.getState().setPredictions(predictionsOf(), { scored_nodes: 12, total_nodes: 12 });
    expect(useLive.getState().engine?.warming_up).toBe(false);
    expect(useLive.getState().predictions.upf_1.score).toBe(0.95);
  });
});

describe("mechanism label, Stage 2", () => {
  it("claims no mechanism until the backend reports one", async () => {
    useLive.setState({ engine: null, predictions: {}, incidents: {} });
    installNetwork(routes({ state: stateOf([0], { engine: undefined }) }));
    renderAt("/");
    const summary = screen.getByRole("region", { name: "Summary" });
    expect(await within(summary).findByText("Mechanism not reported yet")).toBeInTheDocument();
    expect(within(summary).queryByText("heuristic_fallback")).not.toBeInTheDocument();
  });
});

describe("calibration label on a healthy network", () => {
  it("shows the calibration of the score on screen, not 'unavailable' for want of an incident", async () => {
    useLive.setState({ engine: null, predictions: {}, incidents: {} });
    const calibrated = { ...prediction("upf_1", 0.02), calibration_status: "calibrated" as const };
    installNetwork(routes({ state: stateOf([0], { predictions: [calibrated] }) }));
    renderAt("/");
    const summary = screen.getByRole("region", { name: "Summary" });
    expect(await within(summary).findByText("Calibrated")).toBeInTheDocument();
    expect(within(summary).queryByText("Calibration unavailable")).not.toBeInTheDocument();
  });
});

describe("connection, Stage 2", () => {
  it("follows predictions, alerts and incidents on the WebSocket and recovers them over HTTP", async () => {
    installNetwork(routes({ incidents: [incidentOf({ id: "INC-001" })], alerts: [alertOf("ALT-00001", "upf_1", 0.9)] }));
    const conn = new LiveConnection({ createSocket: (u) => new FakeSocket(u) as unknown as WebSocket, fetchState: async () => stateOf([0, 1]), url: "ws://x" });
    await act(async () => {
      await conn.start();
      FakeSocket.last.open();
    });
    expect(Object.keys(useLive.getState().incidents)).toEqual(["INC-001"]); // loaded over HTTP
    expect(useLive.getState().alerts.map((a) => a.id)).toEqual(["ALT-00001"]);
    act(() => {
      FakeSocket.last.message({ type: "predictions", seq: 3, timestamp: tsAt(3), predictions: predictionsOf(), scored_nodes: 12, total_nodes: 12 });
      FakeSocket.last.message({ type: "alert", event: "raised", alert: alertOf("ALT-00002", "app_1", 0.8) });
      FakeSocket.last.message({ type: "incident", event: "opened", incident: incidentOf({ id: "INC-002", status: "open" }) });
    });
    const st = useLive.getState();
    expect(st.predictions.upf_1.score).toBe(0.95);
    expect(st.alerts[0].id).toBe("ALT-00002");
    expect(st.incidents["INC-002"].status).toBe("open");
    conn.stop();
  });
});

describe("dashboard on real detection", () => {
  it("shows the risk, mechanism badge, calibration label, incident and alerts table", async () => {
    faultNetwork();
    renderAt("/");
    expect(await screen.findByText("Anomaly localised at upf_1 (eMBB)", { selector: "h1" })).toBeInTheDocument();
    expect(screen.getByTestId("risk")).toHaveTextContent("0.95");
    expect(screen.getAllByText("heuristic_fallback").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Calibration unavailable")[0]).toBeInTheDocument();
    expect(screen.getByText(/Incident INC-001 · open/)).toBeInTheDocument();
    const table = await screen.findByTestId("alerts-table");
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(3); // header and two alerts
    expect(within(table).getAllByText("upf_1").length).toBeGreaterThan(0);
    expect(within(table).getAllByText("Fault").length).toBeGreaterThan(0);
    expect(within(table).getAllByRole("link", { name: "INC-001" })[0]).toHaveAttribute("href", "/topology?incident=INC-001&node=upf_1");
  });

  it("shows the ranked source node's own metrics in the hero tiles during an incident (PDF page 1)", async () => {
    faultNetwork();
    renderAt("/");
    const tiles = await screen.findByTestId("hero-tiles");
    await waitFor(() => expect(tiles).toHaveAttribute("data-node", "upf_1"));
    expect(within(tiles).getByText("Latency · upf_1")).toBeInTheDocument();
    expect(within(tiles).getByText("Packet loss · upf_1")).toBeInTheDocument();
    expect(within(tiles).getByText("Throughput · upf_1")).toBeInTheDocument();
    expect(within(tiles).queryByText(/mean/)).not.toBeInTheDocument();
  });

  it("labels each slice with its highest node risk in words", async () => {
    faultNetwork();
    renderAt("/");
    expect(await screen.findByText("Fault · risk 0.95")).toBeInTheDocument();
    expect(screen.getAllByText("Healthy · risk 0.04")).toHaveLength(2);
  });

  it("names the mechanism beside each slice risk and neighbour risk", async () => {
    faultNetwork();
    renderAt("/");
    expect(await screen.findByText(/highest risk upf_1 · heuristic_fallback/)).toBeInTheDocument();
  });

  it("shows UTC timestamps in local time (T30)", () => {
    vi.stubEnv("TZ", "Asia/Kolkata");
    expect(hms("2026-12-02T14:00:12Z")).toBe("19:30:12");
    vi.unstubAllEnvs();
  });

  it("has an honest empty alerts state", async () => {
    const quiet = stateOf([0, 1, 2], {
      predictions: NODES.map((n) => prediction(n, 0.04)),
      engine: { warming_up: false, scored_nodes: 12, total_nodes: 12, mechanism: "heuristic_fallback" },
    });
    installNetwork(routes({ state: quiet }));
    renderAt("/");
    expect(await screen.findByText(/No alerts\. Every node is within its normal range/)).toBeInTheDocument();
    expect(screen.getByText("No active incident")).toBeInTheDocument();
    expect(screen.getByTestId("risk")).toHaveTextContent("0.04");
  });

  it("explains warm-up in the alerts card instead of showing an empty table", async () => {
    renderAt("/");
    expect(await screen.findByText(/Scoring is warming up/)).toBeInTheDocument();
  });
});

describe("incident bar on live incidents", () => {
  it("selects the newest live incident by itself and shows risk, mechanism and status", async () => {
    faultNetwork();
    renderAt("/");
    const bar = await screen.findByTestId("incident-bar");
    expect(bar).toHaveTextContent("INC-001");
    expect(bar).toHaveTextContent("Anomaly localised at upf_1 (eMBB)");
    expect(bar).toHaveTextContent("Risk 0.95");
    expect(bar).toHaveTextContent("heuristic_fallback");
    expect(bar).toHaveTextContent("Open");
    expect(bar).toHaveTextContent("Simulation data");
    await waitFor(() => expect(screen.getByTestId("loc")).toHaveTextContent("incident=INC-001"));
  });

  it("does not bring a cleared incident back", async () => {
    faultNetwork();
    const user = userEvent.setup();
    renderAt("/");
    await screen.findByTestId("incident-bar");
    await user.click(screen.getByRole("button", { name: "Clear incident" }));
    expect(screen.queryByTestId("incident-bar")).toBeNull();
    await act(async () => {
      useLive.getState().upsertIncident(incidentOf({ title: "Anomaly localised at upf_1 (eMBB)" }));
    });
    expect(screen.queryByTestId("incident-bar")).toBeNull();
  });

  it("shows a resolved incident as resolved with its duration", async () => {
    installNetwork(routes({ state: faultState(), incidents: [incidentOf({ status: "resolved", closed_at: tsAt(15) })] }));
    renderAt("/?incident=INC-001");
    const bar = await screen.findByTestId("incident-bar");
    expect(bar).toHaveTextContent("Resolved");
    expect(bar).toHaveTextContent("lasted 01:00");
  });
});

describe("topology page on live data", () => {
  it("opens on the ranked source, with metrics, quality, mechanism and incident link", async () => {
    faultNetwork({ node: (id: string) => nodeDetailOf(id, 0.95, { active_incident_id: "INC-001", ranked_source_in_incident: true, incidents: [{ id: "INC-001", status: "open", title: "t", opened_at: tsAt(3), closed_at: null }] }) });
    renderAt("/topology");
    const detail = await screen.findByTestId("node-detail");
    expect(detail).toHaveAttribute("data-node", "upf_1");
    expect(within(detail).getByText("Fault")).toBeInTheDocument();
    expect(within(detail).getByText("heuristic_fallback · 0.95")).toBeInTheDocument();
    expect(within(detail).getByText("Calibration unavailable")).toBeInTheDocument();
    expect(within(detail).getByText("unavailable")).toBeInTheDocument(); // PRB is null, quality unavailable
    expect(within(detail).getByTestId("node-active-incident")).toHaveTextContent("INC-001 · ranked source");
    expect(within(detail).getByRole("link", { name: "Open diagnosis" })).toHaveAttribute("href", "/diagnosis?incident=INC-001");
    expect(within(detail).getByRole("list")).toHaveTextContent("INC-001");
  });

  it("lists the dependency neighbourhood with risk and relationship", async () => {
    faultNetwork({ neighbourhood: (id: string) => neighbourhoodOf(id, { router_1: 0.5, app_1: 0.8 }) });
    renderAt("/topology?node=upf_1");
    const table = await screen.findByTestId("neighbour-table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    const app = within(table).getByText("app_1").closest("tr")!;
    expect(app).toHaveTextContent("downstream");
    expect(app).toHaveTextContent("Fault · 0.80");
    expect(app).toHaveTextContent("heuristic_fallback");
    const router = within(table).getByText("router_1").closest("tr")!;
    expect(router).toHaveTextContent("upstream");
    expect(router).toHaveTextContent("Warning · 0.50");
    expect(within(table).getByText("upf_1 > router_1 > gnb_1")).toBeInTheDocument();
  });

  it("explains the ranking: detected node and ranked source stay separate, with evidence", async () => {
    faultNetwork();
    renderAt("/topology?node=upf_1");
    const why = await screen.findByTestId("why-node");
    expect(why).toHaveTextContent("Detected at app_1");
    expect(why).toHaveTextContent("ranked source upf_1");
    expect(why).toHaveTextContent("Rank 1 of 2");
    expect(why).toHaveTextContent("Earliest onset among the anomalous nodes");
    expect(within(why).getByText("Local resource signal")).toBeInTheDocument();
  });

  it("says when the selected node is not a candidate", async () => {
    faultNetwork();
    renderAt("/topology?node=gnb_3");
    expect(await screen.findByText(/is not a candidate/)).toBeInTheDocument();
  });

  it("selecting a node updates ?node= in the URL and reloads its details", async () => {
    faultNetwork();
    const user = userEvent.setup();
    renderAt("/topology?node=upf_1");
    await screen.findByTestId("node-detail");
    await user.click(screen.getByRole("button", { name: /^gnb_2, nominal/ }));
    await waitFor(() => expect(screen.getByTestId("loc")).toHaveTextContent("node=gnb_2"));
    await waitFor(() => expect(screen.getByTestId("node-detail")).toHaveAttribute("data-node", "gnb_2"));
  });

  it("2D graph marks the ranked source and the dependency neighbours of the selected node", async () => {
    faultNetwork();
    const user = userEvent.setup();
    renderAt("/topology?node=upf_1");
    await screen.findByTestId("neighbour-table");
    await user.click(screen.getByRole("tab", { name: "2D graph" }));
    const graph = screen.getByTestId("graph2d");
    await waitFor(() => expect(graph.querySelector('[data-node="router_1"]')).toHaveAttribute("data-ring", "neighbour"));
    expect(graph.querySelector('[data-node="app_1"]')).toHaveAttribute("data-ring", "neighbour");
    expect(graph.querySelector('[data-node="upf_1"]')).toHaveAttribute("data-ring", "source");
    expect(graph.querySelector('[data-node="gnb_3"]')).not.toHaveAttribute("data-ring");
    expect(graph.querySelector('[data-node="upf_1"]')).toHaveAttribute("data-status", "fault");
    expect(graph.querySelector('[data-node="router_1"]')).toHaveAttribute("data-status", "warn");
    expect(screen.getByRole("button", { name: /^upf_1, fault, selected, ranked source/ })).toBeInTheDocument();
  });

  it("shows a warm-up note instead of a score when the node is not scored", async () => {
    installNetwork(routes({ node: (id: string) => nodeDetailOf(id, null) }));
    renderAt("/topology?node=upf_1");
    expect(await screen.findByText("Warming up (baseline 3 of 20)")).toBeInTheDocument();
    expect(screen.getAllByText("n/a").length).toBeGreaterThan(0);
    expect(screen.getByText("Scoring warming up")).toBeInTheDocument();
    expect(screen.getByText(/No incident is being investigated/)).toBeInTheDocument();
  });

  it("shows an error with a retry when node details cannot be loaded", async () => {
    installNetwork((url: string) => {
      if (url.includes("/api/nodes/")) return new Response("{}", { status: 500 });
      return routes()(url);
    });
    renderAt("/topology?node=upf_1");
    expect(await screen.findByText(/Node details could not be loaded/)).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Retry" }).length).toBeGreaterThan(0);
  });
});
