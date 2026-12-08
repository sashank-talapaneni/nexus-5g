import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it } from "vitest";
import App from "../App";
import type { Explanation, Forecast, Incident, ModelInfo, Prediction } from "../api/types";
import { incidents as sample } from "../mocks";
import { useUi } from "../store/ui";
import { installNetwork, prediction, provenanceOf, routes, stateOf } from "./fakes";

const gruPred = (over: Partial<Prediction> = {}): Prediction => ({
  ...prediction("upf_1", 0.97),
  mechanism: "temporal_gru",
  model_id: "gru_v1-e51f1fb3",
  calibration_status: "calibrated",
  interval: { lower: 0.96, upper: 0.98, target_coverage: 0.9 },
  ...over,
});

const incident = (p: Prediction): Incident => ({ ...sample["INC-001"], prediction: p });

const model: ModelInfo = {
  loaded: true,
  mechanism: "temporal_gru",
  model_id: "gru_v1-e51f1fb3",
  checkpoint_sha256: "e51f1fb3".repeat(8),
  architecture: "CausalAttentionGRU, no graph message passing",
  window_length: 12,
  feature_order: [],
  trained_on: "simulator: train 189 scenarios",
  fallback_reason: null,
  calibration: {
    status: "calibrated",
    method: "split conformal",
    calibration_windows: 102969,
    meets_min_windows: true,
    target_coverage: 0.9,
    measured_coverage: 0.907,
    test_windows: 145719,
    coverage_by_class: { fault: 0.96, clean: 0.89 },
    mean_interval_width: 0.0005,
    q: 0.0004,
  },
  evaluation: {},
  disclaimer: "x",
};

const noModel: ModelInfo = {
  ...model,
  loaded: false,
  mechanism: "heuristic_fallback",
  fallback_reason: "missing model file",
  calibration: { status: "unavailable", method: "split conformal", calibration_windows: 0, meets_min_windows: false },
};

const causalEdge = (cause_metric: string, effect_metric: string, weight: number, stability: number) => ({
  cause_metric, effect_metric, weight, stability, slice_votes: 3, slices_total: 3, in_correlation_graph: false,
});
const causal = {
  available: true, label: "Plausible, not proven causal", data_set: "simulation", acyclic: true, agreement: 0,
  correlation_edges: 5, structural_distance: 4, unconfirmed: [], slices: [], contexts: [],
  edges: [causalEdge("prb_utilization", "throughput_mbps", 0.48, 1), causalEdge("cpu", "memory", 0.58, 0.43)],
  method: { lambda1: 0.02, threshold: 0.3, bootstraps: 200, seed: 42, stability_level: 0.5, min_slice_votes: 2, forbidden: ["latency_ms -> cpu"], data: "simulator train split", rows: 100 },
};

const explanation = (over: Partial<Explanation> = {}): Explanation => ({
  incident_id: "INC-001",
  node_id: "upf_1",
  generated_at: "2026-01-01T00:01:00Z",
  live: true,
  risk: 0.97,
  mechanism: "temporal_gru",
  model_id: "gru_v1-e51f1fb3",
  interval: { lower: 0.96, upper: 0.98, target_coverage: 0.9 },
  calibration_status: "calibrated",
  drivers: [{ metric: "latency_ms", contribution: 1, direction: "up" }],
  abnormal_metrics: [],
  metric_changes: [
    {
      metric: "latency_ms",
      baseline: 10,
      current: 31.4,
      change_pct: 214,
      z: 12,
      quality: "measured",
      abnormal: true,
      linked_evidence: ["prb_utilization -> latency_ms: plausible relationship, strength 0.40 (3/3 slices)"],
    },
  ],
  relevant_edges: [
    {
      cause_metric: "prb_utilization",
      effect_metric: "latency_ms",
      strength: 0.4,
      note: "plausible relationship",
      slice_votes: 3,
      slices_total: 3,
      weight: 0.4,
      stability: 0.9,
    },
  ],
  evidence_source: "Simulation data",
  source: "simulation",
  aux_model: {
    model: "random_forest",
    label: "Explains the auxiliary random forest, not the GRU",
    score: 0.99,
    top_features: [{ feature: "latency_ms:z_last", value: 12, shap: 0.21 }],
    agrees_with_primary: true,
  },
  attention: {
    steps: Array.from({ length: 12 }, (_, i) => ({
      timestamp: `2026-01-01T00:00:${String(i * 5).padStart(2, "0")}Z`,
      weight: (i + 1) / 78,
    })),
    disclaimer: "Attention is a hint, not an explanation.",
  },
  limits: ["Evidence source: Simulation data. Simulated data is never live 5G telemetry."],
  ...over,
});

const forecast: Forecast = {
  node_id: "upf_1",
  generated_at: "2026-01-01T00:01:00Z",
  available: true,
  unavailable_reason: null,
  method: "damped linear trend on real timestamps",
  label: "Estimate",
  points: [60, 180, 300].map((h) => ({
    horizon_s: h,
    metric: "latency_ms",
    projected_value: 30 + h / 10,
    projected_risk: 0.5,
  })),
  breaches: [
    { metric: "latency_ms", limit: 50, time_to_breach_s: 190, current_value: 31, breached_now: false, slope_per_min: 6 },
  ],
  history_points: 24,
  history_span_s: 115,
  sample_interval_s: 5,
  sla_slice: "eMBB",
  preventive_action: "low_latency_route",
  preventive_note: "latency_ms is projected to reach its SLA limit.",
  current: { latency_ms: 31, cpu: 0.42 },
};

function setup(opts: { pred?: Prediction; model?: ModelInfo; expl?: Partial<Explanation>; fc?: Forecast; causal?: object } = {}) {
  const inc = incident(opts.pred ?? gruPred());
  const base = routes({ incidents: [inc], state: stateOf([0, 1, 2]) });
  installNetwork((url) => {
    const path = url.replace(/^https?:\/\/[^/]+/, "");
    if (path === "/api/model") return opts.model ?? model;
    if (path === "/api/causal-graph") return opts.causal ?? causal;
    if (path.endsWith("/explanation")) return explanation(opts.expl);
    if (path.endsWith("/provenance"))
      return provenanceOf(
        opts.model && !opts.model.loaded ? { checkpoint: { loaded: false, note: opts.model.fallback_reason }, mechanism: "heuristic_fallback" } : {},
      );
    if (path.startsWith("/api/forecast/")) return opts.fc ?? forecast;
    return base(url);
  });
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/intelligence?incident=INC-001"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => useUi.setState({ incidentId: null, selectedNode: "upf_1" }));

describe("Intelligence page on real data", () => {
  it("uncertainty shows the score, interval and calibration windows, and no coverage rows (T107)", async () => {
    setup();
    const card = await screen.findByTestId("uncertainty");
    expect(within(card).getByText("temporal_gru")).toBeInTheDocument();
    expect(within(card).getByText("Calibrated")).toBeInTheDocument();
    expect(within(card).getByText(/90% interval 0.96 to 0.98/)).toBeInTheDocument();
    expect(within(card).getByText(/102,969/)).toBeInTheDocument();
    for (const row of ["Node scored", "Point estimate (fault-classification risk)", "Interval", "Calibration windows"]) {
      expect(within(card).getByText(row, { selector: "td" })).toBeInTheDocument();
    }
    expect(within(card).queryByText(/Measured coverage \(held-out/)).toBeNull();
    expect(within(card).queryByText("Coverage by class (fault / clean)")).toBeNull();
    expect(within(card).queryByText("Mean interval width")).toBeNull();
    expect(within(card).queryByText(/90.7% on 145,719 windows/)).toBeNull();
    expect(card).toHaveTextContent("Measured coverage is on Validation > Offline benchmarks.");
    expect(within(card).queryByText(/Not measured/)).toBeNull();
  });

  it("missing calibration is labelled instead of hiding the interval", async () => {
    setup({
      expl: { interval: null, calibration_status: "unavailable", calibration_note: "No calibration file", mechanism: "heuristic_fallback" },
      model: noModel,
    });
    const card = await screen.findByTestId("uncertainty");
    expect(within(card).getByText("Calibration unavailable", { selector: ".chip" })).toBeInTheDocument();
    expect(within(card).getByText(/no interval is shown/)).toBeInTheDocument();
    expect(within(card).getAllByText("Not measured").length).toBeGreaterThan(0);
  });

  it("causal tab shows the learned graph as plausible, never causation", async () => {
    setup();
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Causal evidence" }));
    const card = await screen.findByTestId("causal");
    expect(await within(card).findByText("Plausible, not proven causal")).toBeInTheDocument();
    expect(within(card).getByTestId("notears-graph")).toHaveAccessibleName("Learned metric graph: prb to thr, weight 0.48, stability 1.00; cpu to memory, weight 0.58, stability 0.43");
    const edges = within(card).getByTestId("causal-edges");
    expect(within(edges).getByRole("row", { name: "prb → thr 0.48 1.00 differs" })).toBeInTheDocument();
    expect(card.querySelector('[data-edge="cpu → memory"]')).toHaveAttribute("data-faded", "true");
    expect(within(card).getByTestId("causal-voting")).toHaveTextContent("2 edges kept");
    expect(within(card).getByTestId("causal-comparison")).toHaveTextContent("0 / 2");
    expect(within(card).getByText(/never prove a cause/)).toBeInTheDocument();
  });

  it("causal tab says why when no graph has been built", async () => {
    setup({ causal: { available: false, reason: "No NOTEARS graph for simulation data. Run scripts/build_causal_graph.py.", edges: [] } });
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Causal evidence" }));
    expect(await screen.findByText(/Run scripts\/build_causal_graph.py/)).toBeInTheDocument();
  });

  it("forecast tab shows the Estimate label, SLA time to breach and a catalogue action", async () => {
    setup();
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Forecast" }));
    const card = await screen.findByTestId("forecast");
    expect(within(card).getByText("Estimate")).toBeInTheDocument();
    expect(within(card).getByTestId("sla")).toHaveTextContent("~190 s");
    expect(within(card).getByTestId("preventive")).toHaveTextContent("low_latency_route");
    expect(within(card).getByTestId("preventive")).toHaveTextContent("simulated only");
    expect(within(card).getByTestId("projection-line")).toHaveAttribute("stroke-dasharray");
    expect(within(card).getByTestId("sla-line")).toBeInTheDocument();
  });

  it("forecast table shows the fitted value now for a metric without an SLA limit", async () => {
    setup({ fc: { ...forecast, points: [...(forecast.points ?? []), { horizon_s: 60, metric: "cpu", projected_value: 0.5, projected_risk: null }] } });
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Forecast" }));
    const card = await screen.findByTestId("forecast");
    expect(within(card).getByRole("row", { name: /^CPU 42\.0% 50\.0%/ })).toBeInTheDocument();
  });

  it("SLA rows say already beyond (with now and limit), in N seconds, or no breach (T106)", async () => {
    setup({
      fc: {
        ...forecast,
        breaches: [
          { metric: "packet_loss", limit: 0.02, time_to_breach_s: null, current_value: 0.04, breached_now: true, slope_per_min: 0 },
          { metric: "latency_ms", limit: 50, time_to_breach_s: 190, current_value: 31, breached_now: false, slope_per_min: 6 },
          { metric: "prb_utilization", limit: 0.85, time_to_breach_s: null, current_value: 0.69, breached_now: false, slope_per_min: 0 },
        ],
      },
    });
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Forecast" }));
    const sla = within(await screen.findByTestId("forecast")).getByTestId("sla");
    expect(within(sla).getByRole("row", { name: /^Packet loss 2\.0% Already beyond the limit: now 4\.0%, limit 2\.0%$/ })).toBeInTheDocument();
    expect(within(sla).getByRole("row", { name: /^Latency 50\.0 ms ~190 s$/ })).toBeInTheDocument();
    expect(within(sla).getByRole("row", { name: /^PRB utilization 85\.0% No breach projected$/ })).toBeInTheDocument();
    expect(sla).not.toHaveTextContent(/Packet loss[^]*No breach projected[^]*Latency/);
  });

  it("forecast unavailable (irregular intervals) says why", async () => {
    setup({
      fc: { ...forecast, available: false, points: [], breaches: [], unavailable_reason: "Sample intervals are irregular, so no forecast is made" },
    });
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Forecast" }));
    expect(await screen.findByText(/intervals are irregular/)).toBeInTheDocument();
  });

  it("provenance shows identity, metric change table, attention and the SHAP disclaimer", async () => {
    setup();
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Provenance" }));
    const prov = await screen.findByTestId("provenance");
    expect(within(prov).getByTestId("model-identity")).toHaveTextContent("gru_v1-e51f1fb3");
    const table = within(prov).getByTestId("metric-changes");
    expect(table).toHaveTextContent("+214%");
    expect(table).toHaveTextContent("prb_utilization -> latency_ms: plausible relationship");
    expect(within(prov).getByText("Explains the auxiliary random forest, not the GRU")).toBeInTheDocument();
    expect(within(prov).getByRole("img", { name: /Attention weights/ })).toBeInTheDocument();
  });

  it("provenance names the fallback when the GRU is not in use", async () => {
    setup({ model: noModel, expl: { mechanism: "heuristic_fallback", aux_model: null, attention: null } });
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Provenance" }));
    expect(await screen.findByTestId("model-identity")).toHaveTextContent("No neural model in use: missing model file");
  });
});

describe("interval and mechanism elsewhere", () => {
  it("incident bar and Diagnosis show mechanism, calibration and interval", async () => {
    installNetwork(routes({ incidents: [incident(gruPred())] }));
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/diagnosis?incident=INC-001"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const bar = await screen.findByTestId("incident-bar");
    expect(bar).toHaveTextContent("temporal_gru");
    expect(bar).toHaveTextContent("90% interval 0.96 to 0.98");
    const risk = await screen.findByTestId("diagnosis-risk");
    expect(risk).toHaveTextContent("temporal_gru");
    expect(risk).toHaveTextContent("Calibrated");
    expect(risk).toHaveTextContent("Risk 0.97");
  });
});
