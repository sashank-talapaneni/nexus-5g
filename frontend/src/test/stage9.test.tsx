// Stage 9: lab status card, lab controls, source-aware fault injection, real versus injected.
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { useLive } from "../live/store";
import { useUi } from "../store/ui";
import { benchmarksOf, groundTruth, installNetwork, labStatusOf, routes, sourcesOf, stateOf } from "./fakes";

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
beforeEach(() => useUi.setState({ incidentId: null, selectedNode: "upf_1", nodeChosen: false, dismissed: [] }));
afterEach(() => {
  vi.unstubAllGlobals();
  useLive.getState().reset();
});

const liveState = () => stateOf([0, 1, 2], { source: "open5gs_live", source_label: "Open5GS live", sim: null });
const liveSources = () =>
  sourcesOf().map((s) =>
    s.source === "open5gs_live"
      ? { ...s, active: true, health: "ok", detail: "Prometheus localhost:9090 · 8 targets up" }
      : { ...s, active: false },
  );
const plan = { source: "open5gs_live", acting_on: "Open5GS live lab", real: true, description: "UDP flood plus tc rate limit on upf_1" };
const versus = {
  available: true,
  source: "open5gs_live",
  source_label: "Open5GS live",
  ground_truth: { ...groundTruth("upf_1"), scenario_id: "SCN-lab_congestion_upf_1-007" },
  active: true,
  incident_id: "INC-001",
  ranked_source: "upf_1",
  injected_rank: 1,
  fault_to_alert_s: 6,
  alert_to_audit_s: null,
};

function liveNetwork(posts: { url: string; headers: Record<string, string>; body: unknown }[] = [], withTruth = true) {
  return installNetwork((url, init) => {
    if (init?.method === "POST") {
      posts.push({ url, headers: init.headers as Record<string, string>, body: init.body ? JSON.parse(String(init.body)) : null });
      if (url.includes("/api/sim/inject")) return { ground_truth: versus.ground_truth };
      if (url.includes("/api/lab/")) return { action: "check", running: true, started_at: "2026-01-01T00:00:00Z", output: [] };
    }
    if (url.includes("/api/faults/plan")) return plan;
    if (url.includes("/api/lab/real-vs-injected")) return withTruth ? versus : { available: false, source: "open5gs_live", source_label: "Open5GS live" };
    if (url.includes("/api/sources/status")) return liveSources();
    if (url.includes("/api/state")) return liveState();
    return routes()(url);
  });
}

describe("Data sources: the real lab", () => {
  it("shows registration, session, tunnel and traffic per slice, and the services", async () => {
    installNetwork(routes());
    renderAt("/sources");
    const table = await screen.findByTestId("lab-slices");
    const rows = within(table).getAllByRole("row");
    expect(rows).toHaveLength(4);
    expect(rows[1]).toHaveTextContent("1 · eMBB");
    expect(rows[1]).toHaveTextContent("1 / 000001");
    expect(rows[1]).toHaveTextContent("Established");
    expect(rows[1]).toHaveTextContent("40 Mbps");
    expect(screen.getByTestId("lab-services")).toHaveTextContent("Open5GS AMF");
  });

  it("goes red when the lab is down, invents nothing and offers simulation as not live", async () => {
    installNetwork((url) => {
      if (url.includes("/api/lab/status")) return labStatusOf(false);
      if (url.includes("/api/sources/status")) return liveSources();
      return routes()(url);
    });
    renderAt("/sources");
    const card = await screen.findByTestId("lab-status");
    expect(card).toHaveAttribute("data-up", "false");
    expect(card).toHaveTextContent("lab agent not answering");
    expect(screen.queryByTestId("lab-slices")).toBeNull();
    expect(await within(card).findByTestId("lab-fallback")).toHaveTextContent("not live");
  });

  it("sends the lab header and nothing else when a button is pressed", async () => {
    const posts: { url: string; headers: Record<string, string>; body: unknown }[] = [];
    liveNetwork(posts);
    renderAt("/sources");
    await userEvent.setup().click(await screen.findByRole("button", { name: "Check lab" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0].url).toMatch(/\/api\/lab\/check$/);
    expect(posts[0].headers["X-Nexus-Lab"]).toBe("1");
    expect(posts[0].body).toBeNull();
  });
});

describe("Dashboard on the live lab", () => {
  it("states what it acts on, what will run, and saves the ground truth", async () => {
    const posts: { url: string; headers: Record<string, string>; body: unknown }[] = [];
    liveNetwork(posts);
    renderAt("/");
    const panel = await screen.findByTestId("fault-injection");
    await waitFor(() => expect(panel).toHaveTextContent("Fault injection · real lab"));
    expect(panel).toHaveTextContent("Real faults, lab only");
    expect(within(panel).getByTestId("acting-on")).toHaveTextContent("Open5GS live lab");
    await waitFor(() => expect(within(panel).getByTestId("fault-plan")).toHaveTextContent("UDP flood plus tc rate limit"));
    expect(within(panel).getByLabelText("Duration")).toHaveValue("60");
    await userEvent.setup().click(within(panel).getByRole("button", { name: "Inject real fault" }));
    await waitFor(() => expect(panel).toHaveTextContent("Ground truth saved as SCN-lab_congestion_upf_1-007"));
    const post = posts.find((p) => p.url.includes("/api/sim/inject"))!;
    expect(post.headers["X-Nexus-Lab"]).toBe("1");
    expect(post.body).toMatchObject({ fault_type: "congestion", node_id: "upf_1", duration_s: 60 });
  });

  it("shows real versus injected only with a ground truth, with measured values", async () => {
    liveNetwork();
    renderAt("/");
    const card = await screen.findByTestId("real-vs-injected");
    expect(card).toHaveTextContent("upf_1 (injected is rank 1)");
    expect(card).toHaveTextContent("6.0 s");
    expect(card).toHaveTextContent("not yet");
    expect(screen.getByText("Real lab fault")).toBeInTheDocument();
    expect(screen.getByLabelText("Data source").className).toContain("live");
    expect(screen.getByText(/Source: Open5GS live · Prometheus/)).toBeInTheDocument();
  });

  it("hides it without a ground truth, and in simulation mode", async () => {
    liveNetwork([], false);
    renderAt("/");
    await screen.findByText("12 of 12 nodes reporting");
    await screen.findByText("Fault injection · real lab");
    expect(screen.queryByTestId("real-vs-injected")).toBeNull();
    expect(screen.queryByText("Real lab fault")).toBeNull();
  });
});

const labReport = {
  generated_at: "2026-12-03T10:00:00+00:00",
  sessions_recorded: 45,
  test_sessions: 12,
  test_faults: 10,
  live_model: "lab fine-tuned GRU",
  live_method: "lab_gru",
  methods: {
    lab_gru: {
      diagnosis: { n: 10, cause_correct: 7, action_valid: 8, schema_valid: 10 },
      window: { coverage: { coverage: 0.884, mean_width: 0.1234, windows: 2400 } },
    },
  },
};
const withLab = () => {
  const b = benchmarksOf();
  return {
    ...b,
    lab: labReport,
    calibration: { measured_coverage: 0.907, mean_width: 0.0005, test_windows: 145719 },
    targets: b.targets.map((t, i) => (i === 0 ? { ...t, lab_value: "0.612", lab_status: "fail" } : t)),
  };
};

describe("Lab results beside simulation", () => {
  it("fills the Lab data column, says where it missed, and adds the lab diagnosis row", async () => {
    installNetwork((url) => (url.includes("/api/benchmarks") ? withLab() : routes()(url)));
    renderAt("/audit");
    const table = await screen.findByTestId("targets-table");
    expect(within(table).getByTestId("lab-value")).toHaveTextContent("0.612");
    expect(table).toHaveTextContent("Missed on lab data");
    expect(screen.getByTestId("lab-diagnosis")).toHaveTextContent("0.70");
    expect(screen.getByTestId("benchmark-cards")).toHaveTextContent("12 held-out real sessions");
  });

  it("no longer shows the coverage-by-set table on the Uncertainty tab (T107)", async () => {
    installNetwork((url) => {
      if (url.includes("/api/benchmarks")) return withLab();
      if (url.endsWith("/explanation")) return { incident_id: "INC-001", node_id: "upf_1", risk: 0.9, mechanism: "temporal_gru", interval: null, calibration_status: "unavailable", relevant_edges: [] };
      return routes()(url);
    });
    renderAt("/intelligence?incident=INC-001");
    const card = await screen.findByTestId("uncertainty");
    await waitFor(() => expect(card).toHaveTextContent("Calibration windows"));
    expect(screen.queryByTestId("coverage-by-set")).toBeNull();
    expect(card).not.toHaveTextContent(/Coverage and interval width by evaluation set/);
    expect(card.querySelector("[data-set]")).toBeNull();
    expect(card).toHaveTextContent("Measured coverage is on Validation > Offline benchmarks.");
  });
});
