import { render, renderHook, screen, waitFor, within, act } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { FALLBACK_MESSAGE, FpsMonitor, forced2d, webglAvailable } from "../components/twin/fallback";
import { chainEdges, place, sliceRange, SPACING } from "../components/twin/layout";
import { useTwinView } from "../components/twin/Twin";
import { ZOOM_MAX, ZOOM_MIN } from "../components/twin/ThreeScene";
import { buildNodes } from "../mocks/nodes";
import { precheck } from "../pages/Sources";
import { useLive } from "../live/store";
import { useUi } from "../store/ui";
import {
  incidentOf,
  installNetwork,
  llmOf,
  monitoringOf,
  nodeDetailOf,
  observatoryOf,
  prediction,
  provenanceOf,
  routes,
  stateOf,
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
beforeEach(() => useUi.setState({ incidentId: null, selectedNode: "upf_1", nodeChosen: false, dismissed: [] }));

describe("WebGL fallback logic", () => {
  it("does not trip at 60 fps", () => {
    const m = new FpsMonitor();
    let t = 0;
    for (let i = 0; i < 60 * 8; i++) {
      t += 1000 / 60;
      expect(m.tick(t)).toBe(false);
    }
    expect(m.fps).toBeGreaterThan(50);
  });

  it("trips only after fps stays under 20 for 3 seconds, ignoring the first second", () => {
    const m = new FpsMonitor();
    let t = 0;
    let trippedAt: number | null = null;
    for (let i = 0; i < 400 && trippedAt === null; i++) {
      t += 100; // 10 fps
      if (m.tick(t)) trippedAt = t;
    }
    expect(trippedAt).not.toBeNull();
    expect(trippedAt!).toBeGreaterThanOrEqual(1000 + 3000);
    expect(trippedAt!).toBeLessThan(1000 + 3000 + 1500);
    expect(m.tick(t + 10)).toBe(true); // stays tripped
  });

  it("a short dip below 20 fps recovers and never trips", () => {
    const m = new FpsMonitor();
    let t = 0;
    const step = (ms: number, frames: number) => {
      for (let i = 0; i < frames; i++) {
        t += ms;
        expect(m.tick(t)).toBe(false);
      }
    };
    step(16, 120); // warm up and settle at 60 fps
    step(100, 20); // 2 s at 10 fps
    step(16, 200); // recovers
    step(100, 20); // another 2 s dip, separate from the first
    step(16, 200);
    expect(m.tripped).toBe(false);
  });

  it("treats a long gap (hidden tab) as a pause, not as slowness", () => {
    const m = new FpsMonitor();
    let t = 0;
    for (let i = 0; i < 100; i++) m.tick((t += 16));
    t += 60_000;
    for (let i = 0; i < 100; i++) expect(m.tick((t += 16))).toBe(false);
  });

  it("webglAvailable is false without a context and true with one", () => {
    expect(webglAvailable()).toBe(false); // jsdom: the test setup returns no context
    const doc = { createElement: () => ({ getContext: (k: string) => (k === "webgl2" ? {} : null) }) } as unknown as Document;
    expect(webglAvailable(doc)).toBe(true);
    const throwing = { createElement: () => ({ getContext: () => { throw new Error("blocked"); } }) } as unknown as Document;
    expect(webglAvailable(throwing)).toBe(false);
    expect(webglAvailable(undefined)).toBe(false);
  });

  it("?twin=2d forces the 2D view", () => {
    expect(forced2d("?twin=2d&node=upf_1")).toBe(true);
    expect(forced2d("?node=upf_1")).toBe(false);
  });

  it("useTwinView starts in 2D with the message when WebGL is missing, and can be asked again", () => {
    const { result } = renderHook(() => useTwinView("3d"));
    expect(result.current.view).toBe("2d");
    expect(result.current.notice).toBe(FALLBACK_MESSAGE);
    expect(FALLBACK_MESSAGE).toBe("3D unavailable, showing 2D view");
    act(() => result.current.choose("3d")); // user asks for 3D again: still unavailable, so back to 2D
    expect(result.current.view).toBe("2d");
    expect(result.current.notice).toBe(FALLBACK_MESSAGE);
  });

  it("useTwinView switches to 2D when the scene reports a failure", () => {
    const ctx = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = (() => ({})) as never; // pretend WebGL exists
    const { result } = renderHook(() => useTwinView("3d"));
    expect(result.current.view).toBe("3d");
    expect(result.current.notice).toBeNull();
    act(() => result.current.fallback("Frame rate stayed under 20 fps for 3 seconds"));
    expect(result.current.view).toBe("2d");
    expect(result.current.notice).toBe(FALLBACK_MESSAGE);
    HTMLCanvasElement.prototype.getContext = ctx;
  });
});

describe("twin layout and camera limits", () => {
  it("zoom is limited to 0.6x to 1.6x", () => {
    expect(ZOOM_MIN).toBe(0.6);
    expect(ZOOM_MAX).toBe(1.6);
  });

  it("places 12 nodes on a grid with no overlaps and links each chain", () => {
    const nodes = buildNodes(false);
    const [lo, hi] = sliceRange(nodes);
    const spots = nodes.map((n) => place(n, lo, hi));
    const keys = new Set(spots.map((s) => `${s.x.toFixed(2)},${s.z.toFixed(2)}`));
    expect(keys.size).toBe(12);
    const xs = spots.map((s) => s.x);
    expect(Math.min(...xs) + Math.max(...xs)).toBeCloseTo(0, 6); // centred
    expect(chainEdges(nodes)).toHaveLength(9);
    const gnb1 = place({ col: 0, slice: 1 }, lo, hi);
    const router1 = place({ col: 1, slice: 1 }, lo, hi);
    expect(router1.x - gnb1.x).toBeCloseTo(SPACING, 6);
  });

  it("a single slice is centred on its own", () => {
    const slice = buildNodes(false).filter((n) => n.slice === 2);
    const [lo, hi] = sliceRange(slice);
    expect(slice.map((n) => place(n, lo, hi).z)).toEqual([0, 0, 0, 0]);
  });
});

function twinNetwork(extra: Parameters<typeof routes>[0] = {}) {
  const inc = incidentOf({ id: "INC-001" });
  installNetwork(
    routes({
      incidents: [inc],
      state: stateOf([0, 1, 2], { predictions: [prediction("upf_1", 0.95), prediction("router_1", 0.5)] }),
      node: (id: string) => nodeDetailOf(id, 0.05, id === "upf_1" ? { active_incident_id: "INC-001", ranked_source_in_incident: true } : {}),
      ...extra,
    }),
  );
}

describe("twin on the pages (jsdom has no WebGL, so the 2D view takes over)", () => {
  it("Topology shows the fallback message and a working 2D graph", async () => {
    twinNetwork();
    renderAt("/topology?node=upf_1&incident=INC-001");
    expect(await screen.findByTestId("twin-notice")).toHaveTextContent("3D unavailable, showing 2D view");
    expect(screen.getByTestId("twin")).toHaveAttribute("data-view", "2d");
    expect(screen.getByTestId("graph2d")).toBeInTheDocument();
    expect(screen.queryByTestId("twin-3d")).toBeNull();
  });

  it("selection syncs: clicking a node updates ?node=, the detail panel and the neighbourhood", async () => {
    twinNetwork();
    const user = userEvent.setup();
    renderAt("/topology?node=upf_1&incident=INC-001");
    await screen.findByTestId("node-detail");
    await user.click(screen.getByRole("button", { name: /^gnb_2, not scored/ }));
    await waitFor(() => expect(screen.getByTestId("loc")).toHaveTextContent("node=gnb_2"));
    await waitFor(() => expect(screen.getByTestId("node-detail")).toHaveAttribute("data-node", "gnb_2"));
    expect(screen.getByTestId("loc")).toHaveTextContent("incident=INC-001"); // the incident is not lost
    expect(screen.getByRole("button", { name: /^gnb_2, not scored, selected/ })).toBeInTheDocument();
  });

  it("the incident bar stays and the selected node survives a trip to another page and back", async () => {
    twinNetwork();
    const user = userEvent.setup();
    renderAt("/topology?node=app_1&incident=INC-001");
    await screen.findByTestId("node-detail");
    const nav = screen.getByRole("navigation", { name: "Sections" });
    await user.click(within(nav).getByRole("link", { name: "Diagnosis" }));
    expect(await screen.findByLabelText("Selected incident")).toBeInTheDocument();
    await user.click(within(nav).getByRole("link", { name: "Topology and twin" }));
    expect(screen.getByTestId("loc")).toHaveTextContent("incident=INC-001");
    await waitFor(() => expect(screen.getByTestId("node-detail")).toHaveAttribute("data-node", "app_1"));
  });

  it("Dashboard shows the slice twin with the same fallback and selects a node", async () => {
    twinNetwork();
    const user = userEvent.setup();
    renderAt("/?incident=INC-001");
    expect(await screen.findByTestId("twin-notice")).toHaveTextContent("3D unavailable, showing 2D view");
    const twin = screen.getByTestId("twin");
    await user.click(within(twin).getByRole("button", { name: /^router_1,/ }));
    await waitFor(() => expect(screen.getByTestId("loc")).toHaveTextContent("node=router_1"));
    expect(within(twin).getAllByRole("button")).toHaveLength(4); // one slice, four nodes
  });
});

describe("provenance tab", () => {
  it("shows seven steps, checkpoint identity, attention strip and disclaimer", async () => {
    installNetwork((url) => {
      const path = url.replace(/^https?:\/\/[^/]+/, "");
      if (path.endsWith("/provenance")) return provenanceOf();
      if (path.endsWith("/explanation"))
        return {
          incident_id: "INC-001", node_id: "upf_1", generated_at: "2026-01-01T00:00:10Z", live: true, risk: 0.97, mechanism: "temporal_gru",
          model_id: "gru_v1", calibration_status: "calibrated", drivers: [], abnormal_metrics: [], metric_changes: [], relevant_edges: [],
          evidence_source: "Simulation data", source: "simulation", limits: [],
          attention: { disclaimer: "Attention is a hint.", steps: Array.from({ length: 12 }, (_, i) => ({ timestamp: `2026-01-01T00:00:${String(i).padStart(2, "0")}Z`, weight: (i + 1) / 78 })) },
        };
      if (path === "/api/model") return { loaded: true, mechanism: "temporal_gru", model_id: "gru_v1", calibration: { status: "calibrated", calibration_windows: 1 }, feature_order: [] };
      return routes({ incidents: [incidentOf()] })(url);
    });
    const user = userEvent.setup();
    renderAt("/intelligence?incident=INC-001");
    await user.click(await screen.findByRole("tab", { name: "Provenance" }));
    const steps = await screen.findByTestId("provenance-steps");
    expect(steps).toHaveAttribute("data-complete", "true");
    expect(steps.querySelectorAll("[data-step]")).toHaveLength(7);
    for (const key of ["telemetry", "normalised", "model_input", "mechanism", "calibration", "evidence", "safety"]) {
      expect(steps.querySelector(`[data-step="${key}"]`)).toHaveAttribute("data-available", "true");
    }
    expect(screen.getByTestId("model-identity")).toHaveTextContent("gru_v1-e51f1fb3");
    expect(screen.getByTestId("model-identity")).toHaveTextContent("abababababababab");
    expect(screen.getByTestId("attention-strip").children).toHaveLength(12);
    expect(screen.getByTestId("attention-disclaimer")).toHaveTextContent(/not an explanation/);
  });

  it("marks a step with no data instead of filling it", async () => {
    const p = provenanceOf({ complete: false });
    (p.steps as { key: string; available: boolean }[])[4].available = false;
    installNetwork((url) => (url.endsWith("/provenance") ? p : routes({ incidents: [incidentOf()] })(url)));
    const user = userEvent.setup();
    renderAt("/intelligence?incident=INC-001");
    await user.click(await screen.findByRole("tab", { name: "Provenance" }));
    const steps = await screen.findByTestId("provenance-steps");
    expect(steps).toHaveAttribute("data-complete", "false");
    expect(within(steps.querySelector('[data-step="calibration"]') as HTMLElement).getByText("No data")).toBeInTheDocument();
  });
});

function sourcesNetwork(over: { upload?: Response | ((url: string, init?: RequestInit) => Response); observatory?: unknown; llm?: unknown } = {}) {
  const base = routes();
  return installNetwork((url, init) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    if (path.startsWith("/api/upload/")) {
      const u = over.upload;
      if (typeof u === "function") return u(url, init);
      return u ?? new Response("{}", { status: 200 });
    }
    if (path.startsWith("/api/observatory") && over.observatory) return over.observatory;
    if (path.startsWith("/api/llm") && over.llm) return over.llm;
    return base(url);
  });
}

const rejected = (errors: { where: string; message: string }[], count = errors.length) =>
  new Response(JSON.stringify({ accepted: false, errors, error_count: count, stored_nothing: true, message: "The file was rejected and nothing was stored (1 problem)." }), { status: 422 });

describe("Data sources page", () => {
  it("shows four source cards from the backend status", async () => {
    sourcesNetwork();
    renderAt("/sources");
    const cards = await screen.findByTestId("source-cards");
    const el = (s: string) => cards.querySelector(`[data-source="${s}"]`) as HTMLElement;
    await waitFor(() => expect(el("simulation")).toHaveAttribute("data-active", "true"));
    expect(el("simulation").closest(".source-card")).toHaveTextContent("Selected");
    expect(el("open5gs_live")).toHaveTextContent("Not selected");
    expect(el("upload")).toHaveTextContent("No file uploaded yet");
  });

  it("lists metric availability with quality chips and live source health", async () => {
    sourcesNetwork();
    renderAt("/sources");
    const table = await screen.findByTestId("availability");
    expect(within(table).getAllByRole("row")).toHaveLength(7);
    expect(table.querySelector('[data-metric="prb_utilization"]')).toHaveTextContent("derived");
    expect(table.querySelector('[data-metric="cpu"]')).toHaveTextContent("measured");
    const health = await screen.findByTestId("source-health");
    await waitFor(() => expect(health).toHaveTextContent("Simulation data"));
    expect(health).toHaveTextContent("Frames / min");
    expect(health.querySelector('[data-row="simulation"]')).toHaveTextContent("12");
  });

  it("an invalid upload is rejected with the reasons and nothing is reported as stored", async () => {
    const fetchMock = sourcesNetwork({
      upload: rejected([{ where: "row 3", message: "cpu=82.0 is outside 0-1; send a fraction, not a percentage (T5). Wrong unit or scale?" }, { where: "row 9", message: "unknown node_id 'ghost_9'; not in the topology" }], 31),
    });
    const user = userEvent.setup();
    renderAt("/sources");
    const input = await screen.findByTestId("file-telemetry");
    await user.upload(input, new File(["timestamp,node_id,cpu\n"], "bad.csv", { type: "text/csv" }));
    const out = await screen.findByTestId("result-telemetry");
    expect(out).toHaveAttribute("data-accepted", "false");
    expect(out).toHaveTextContent("Rejected");
    expect(out).toHaveTextContent("row 3");
    expect(out).toHaveTextContent("outside 0-1");
    expect(out).toHaveTextContent("and 29 more problems");
    expect(out).toHaveTextContent("nothing was stored");
    const call = fetchMock.mock.calls.find(([u]) => String(u).includes("/api/upload/telemetry"));
    expect(String(call?.[0])).toContain("filename=bad.csv");
    expect((call?.[1] as RequestInit).method).toBe("POST");
  });

  it("wrong types and huge files are refused in the browser without an upload", async () => {
    const fetchMock = sourcesNetwork();
    const user = userEvent.setup({ applyAccept: false });
    renderAt("/sources");
    const input = await screen.findByTestId("file-telemetry");
    await user.upload(input, new File(["MZ"], "tool.exe"));
    expect(await screen.findByTestId("result-telemetry")).toHaveTextContent("Unsupported file type");
    const big = new File(["x"], "big.csv");
    Object.defineProperty(big, "size", { value: 11 * 1024 * 1024 });
    await user.upload(input, big);
    await waitFor(() => expect(screen.getByTestId("result-telemetry")).toHaveTextContent("larger than 10 MB"));
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/upload/"))).toBe(false);
  });

  it("a server 413 shows the size message", async () => {
    sourcesNetwork({ upload: new Response(JSON.stringify({ detail: "The file is larger than 10 MB." }), { status: 413 }) });
    const user = userEvent.setup();
    renderAt("/sources");
    await user.upload(await screen.findByTestId("file-topology"), new File(["{}"], "t.json"));
    expect(await screen.findByTestId("result-topology")).toHaveTextContent("larger than 10 MB");
  });

  it("an accepted upload says what was stored and refreshes the source status", async () => {
    const ok = new Response(JSON.stringify({ accepted: true, errors: [], error_count: 0, stored_nothing: false, message: "Stored 30 frames from 1 nodes as Uploaded data.", record: {} }), { status: 200 });
    sourcesNetwork({ upload: ok });
    const user = userEvent.setup();
    renderAt("/sources");
    await user.upload(await screen.findByTestId("file-telemetry"), new File(["timestamp,node_id\n"], "good.csv"));
    const out = await screen.findByTestId("result-telemetry");
    expect(out).toHaveAttribute("data-accepted", "true");
    expect(out).toHaveTextContent("Stored 30 frames");
  });

  it("precheck", () => {
    expect(precheck({ name: "a.csv", size: 10 }, ["csv", "json"])).toBeNull();
    expect(precheck({ name: "A.JSON", size: 10 }, ["csv", "json"])).toBeNull();
    expect(precheck({ name: "a.txt", size: 10 }, ["csv", "json"])).toMatch(/Unsupported/);
    expect(precheck({ name: "noext", size: 10 }, ["csv"])).toMatch(/Unsupported/);
    expect(precheck({ name: "a.csv", size: 10 * 1024 * 1024 + 1 }, ["csv"])).toMatch(/10 MB/);
    expect(precheck({ name: "t.csv", size: 5 }, ["json"])).toMatch(/\.json/);
  });

  it("Observatory shows kinds, divergence, composition and the disclaimer", async () => {
    sourcesNetwork();
    renderAt("/sources");
    const o = await screen.findByTestId("observatory");
    expect(o).toHaveAttribute("data-level", "moderate");
    expect(o).toHaveTextContent("Moderate divergence 0.36");
    expect(o).toHaveTextContent("Active: Simulated");
    expect(o).toHaveTextContent("Shadow: Uploaded file");
    expect(screen.getByTestId("kind-note")).toHaveTextContent("cannot verify");
    expect(within(screen.getByTestId("composition")).getAllByRole("row")).toHaveLength(2);
    expect(screen.getByTestId("observatory-disclaimer")).toHaveTextContent("not proof that predictions are valid or invalid");
    await userEvent.setup().click(within(o).getByRole("button", { name: "cpu" }));
    expect(o).toHaveTextContent("divergence 0.500");
  });

  it("Observatory without a shadow explains why there is no score", async () => {
    sourcesNetwork({ observatory: observatoryOf({ shadow_source: null, shadow_label: null, shadow_kind: null, distributions: [], divergence: null, level: "unavailable", unavailable_reason: "No shadow telemetry. Upload a telemetry file to compare it with the active source." }) });
    renderAt("/sources");
    expect(await screen.findByTestId("observatory-empty")).toHaveTextContent("Upload a telemetry file");
    expect(screen.getByTestId("observatory")).toHaveAttribute("data-level", "unavailable");
  });

  it("diagnosis provider setting: hosted options are disabled without a key, offline is selected", async () => {
    sourcesNetwork();
    renderAt("/sources");
    const card = await screen.findByTestId("llm-card");
    const select = await within(card).findByRole("combobox", { name: "Provider" });
    expect(select).toHaveValue("offline");
    expect(within(card).getByText("Offline rules", { selector: ".chip" })).toBeInTheDocument();
    for (const name of [/Anthropic/, /OpenAI/, /Ollama/]) expect(within(card).getByRole("option", { name })).toBeDisabled();
    expect(card).toHaveTextContent("Set ANTHROPIC_API_KEY in .env");
  });

  it("an enabled hosted provider can be chosen and the label turns into LLM", async () => {
    const enabled = llmOf("offline");
    enabled.options[1].enabled = true;
    enabled.options[1].reason = null as never;
    const fetchMock = sourcesNetwork({ llm: enabled });
    fetchMock.mockImplementation(async (url: string, init?: RequestInit) => {
      const path = String(url).replace(/^https?:\/\/[^/]+/, "");
      if (path === "/api/llm/select") {
        expect(JSON.parse(String(init?.body))).toEqual({ provider: "anthropic" });
        const sel = { ...llmOf("anthropic"), options: enabled.options };
        return new Response(JSON.stringify(sel), { status: 200 });
      }
      if (path.startsWith("/api/llm")) return new Response(JSON.stringify(enabled), { status: 200 });
      return new Response(JSON.stringify(routes()(String(url))), { status: 200 });
    });
    const user = userEvent.setup();
    renderAt("/sources");
    const card = await screen.findByTestId("llm-card");
    await user.selectOptions(await within(card).findByRole("combobox", { name: "Provider" }), "anthropic");
    await waitFor(() => expect(within(card).getByText("LLM: anthropic/model", { selector: ".chip" })).toBeInTheDocument());
  });
});

describe("Validation page Live monitoring tab", () => {
  it("shows ingestion rate, latency, clients, CPU and memory from the backend", async () => {
    installNetwork(routes());
    const user = userEvent.setup();
    renderAt("/audit");
    await user.click(await screen.findByRole("tab", { name: "Live monitoring" }));
    const live = await screen.findByTestId("live-monitoring");
    expect(within(live).getByTestId("live-ingestion-rate")).toHaveTextContent("12.00");
    expect(within(live).getByTestId("live-fault-to-alert-latency")).toHaveTextContent("5.0");
    expect(within(live).getByTestId("live-websocket-clients")).toHaveTextContent("1");
    expect(within(live).getByTestId("live-app-cpu")).toHaveTextContent("7.5");
    expect(within(live).getByTestId("live-app-memory")).toHaveTextContent("512");
    expect(screen.getByText(/Offline benchmarks are on the other tab/)).toBeInTheDocument();
  });

  it("says so when no injected fault has raised an alert", async () => {
    const m = monitoringOf({ fault_to_alert_latency_s: null, fault_to_alert_samples: 0, ingestion_rate_fps: null });
    installNetwork((url) => (url.includes("/api/monitoring") ? m : routes()(url)));
    const user = userEvent.setup();
    renderAt("/audit");
    await user.click(await screen.findByRole("tab", { name: "Live monitoring" }));
    expect(await screen.findByText("No injected fault has raised an alert yet")).toBeInTheDocument();
    expect(screen.getByTestId("live-ingestion-rate")).toHaveTextContent("n/a");
  });
});

afterEach(() => vi.restoreAllMocks());
void useLive;
