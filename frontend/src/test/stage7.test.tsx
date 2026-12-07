import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { ablationsOf, installNetwork, performanceOf, routes } from "./fakes";

function renderAudit() {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/audit"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("Validation page, Offline benchmarks tab", () => {
  it("lists every pass mark with easy, hard and lab columns and a status", async () => {
    installNetwork(routes());
    renderAudit();
    const table = await screen.findByTestId("targets-table");
    const heads = Array.from(table.querySelectorAll("th")).map((h) => h.textContent);
    expect(heads).toEqual(["Metric", "Target", "Simulation (easy)", "Simulation (hard)", "Lab data", "Status"]);
    const f1 = within(table).getByText("F1, temporal GRU").closest("tr")!;
    expect(f1).toHaveTextContent("0.998");
    expect(f1).toHaveAttribute("data-status", "pass");
    expect(within(f1).getByTestId("hard-value")).toHaveTextContent("0.931");
    expect(f1).toHaveTextContent("n/a"); // lab not measured here: marked, never filled in
    const miss = within(table).getByText("GRU vs best baseline (F1 difference)").closest("tr")!;
    expect(miss).toHaveAttribute("data-status", "fail");
    expect(miss).toHaveTextContent("+0.012");
    expect(miss).toHaveTextContent("Pass on hard set only");
    expect(screen.getByTestId("target-notes")).toHaveTextContent("The heuristic baseline is near the ceiling.");
    const speed = within(table).getByText(/Injection to audit record/).closest("tr")!;
    expect(speed).toHaveTextContent("Pass for the first record only");
    const cov = within(table).getByText(/Backend line coverage/).closest("tr")!;
    expect(cov).toHaveAttribute("data-status", "not_measured");
  });

  it("compares precision, recall, F1 and ROC-AUC of every detector with the threshold baseline", async () => {
    installNetwork(routes());
    renderAudit();
    const table = await screen.findByTestId("detection-compare");
    const heads = Array.from(table.querySelectorAll("th")).map((h) => h.textContent);
    expect(heads).toEqual(["Set", "Detector", "Precision", "Recall", "F1", "ROC-AUC", "False positives"]);
    const base = table.querySelector('tr[data-set="Simulation (easy)"][data-method="threshold"]')!;
    expect(base).toHaveTextContent("Baseline");
    expect(base).toHaveTextContent("0.596");
    const gru = table.querySelector('tr[data-set="Simulation (easy)"][data-method="temporal_gru"]')!;
    expect(gru).toHaveTextContent("In use");
    expect(gru).toHaveTextContent("0.997");
    expect(gru).toHaveTextContent("1.000");
    // a detector missing from the hard set is left out, not filled in
    expect(table.querySelector('tr[data-set="Simulation (hard)"][data-method="heuristic"]')).toBeNull();
    expect(table.querySelector('tr[data-set="Simulation (hard)"][data-method="temporal_gru"]')).toHaveTextContent("2.7%");
    // no lab evaluation in this fake, so no lab rows
    expect(table.querySelector('tr[data-set="Lab data"]')).toBeNull();
  });

  it("states the held-out simulator limit and keeps the old sample numbers out", async () => {
    installNetwork(routes());
    renderAudit();
    expect(await screen.findByText(/Held-out scenarios only/)).toBeInTheDocument();
    expect(screen.queryAllByText("n/a").length).toBeGreaterThan(0);
    expect(screen.getByText(/never filled in/)).toBeInTheDocument();
  });

  it("renders the safety tiles and the diagnosis table with the ablation variants", async () => {
    installNetwork(routes());
    renderAudit();
    const safety = await screen.findByTestId("safety-benchmark");
    expect(within(safety).getByText("3 / 3")).toBeInTheDocument();
    expect(within(safety).getByText("Blast radius")).toBeInTheDocument();
    expect(within(safety).getByText("1/1")).toBeInTheDocument();
    const diag = await screen.findByTestId("diagnosis-benchmark");
    expect(within(diag).getByText("Offline rules")).toBeInTheDocument();
    expect(within(diag).getByText("Offline rules, no topology context")).toBeInTheDocument();
    expect(within(diag).getByText("Offline rules, no retrieved incidents")).toBeInTheDocument();
    expect(within(diag).getByText(/Not run: results\/diagnosis_llm.json/)).toBeInTheDocument();
    expect(within(diag).getByText("0.01 s")).toBeInTheDocument(); // measured diagnosis latency, 10 ms
  });

  it("marks an unfinished reasoner re-run as partial and out of date", async () => {
    const set = { n: 40, diagnosed: 40, cause_correct: 36, fault_type_correct: 37, evidence_relevant: 37, action_correct: 37, catalogue_valid_actions: 40, schema_valid: null, model_replies: null, fallbacks: null, permitted: 18, wrong_and_permitted: 2, latency_median_s: null, latency_p95_s: null };
    const diagnosis_llm = {
      generated_at: "2026-12-04T05:08:55+00:00", model: "ollama/m", budget_s: 90, machine: "test",
      variants: [{ id: "offline", label: "Offline rules", all: set, simulated: set, lab: set }],
      completion: { rows_done: 172, rows_total: 200, partial: true, lab_out_of_date: true },
    };
    installNetwork((url) => {
      const res = routes()(url);
      return url.includes("/api/benchmarks") ? { ...(res as object), diagnosis_llm } : res;
    });
    renderAudit();
    const mark = await screen.findByTestId("reasoner-stale");
    expect(mark).toHaveTextContent("Partial");
    expect(mark).toHaveTextContent("Out of date");
    expect(mark).toHaveTextContent("172 of 200 rows; 28 are still to run");
  });

  it("forecast card shows each horizon, abrupt faults and time to breach", async () => {
    installNetwork(routes());
    renderAudit();
    const fc = await screen.findByTestId("forecast-benchmark");
    expect(within(fc).getByText("+1 min").closest("tr")).toHaveTextContent("+51%");
    expect(within(fc).getByText("+5 min").closest("tr")).toHaveTextContent("−2%");
    const ttb = within(fc).getByText(/Time to breach/).closest("tr")!;
    for (const part of ["80%", "20/25", "55%", "17/31", "25%", "8/32"]) expect(ttb).toHaveTextContent(part);
    expect(fc).toHaveTextContent("−2% to −1% against that baseline");
  });

  it("shows an error with a retry when the benchmarks cannot be loaded", async () => {
    installNetwork((url) => (url.includes("/api/benchmarks") ? new Response("nope", { status: 500 }) : routes()(url)));
    renderAudit();
    expect(await screen.findByText(/Benchmark results could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });
});

describe("Validation page, Ablations tab", () => {
  async function openTab() {
    renderAudit();
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Ablations" }));
  }

  it("shows the scorer, topology, retrieval and safety gate ablations with real values", async () => {
    installNetwork(routes());
    await openTab();
    const scorer = await screen.findByTestId("ablation-scorer");
    expect(scorer).toHaveTextContent("0.998");
    expect(scorer).toHaveTextContent("+0.012");
    const topo = screen.getByTestId("ablation-topology");
    expect(within(topo).getByText("Correct cause and node").closest("tr")).toHaveTextContent("30/3028/30");
    const ret = screen.getByTestId("ablation-retrieval");
    expect(screen.getByTestId("ablation-retrieval-verdict")).toHaveTextContent("No accuracy benefit");
    expect(ret).toHaveTextContent("13/30");
    const gate = screen.getByTestId("ablation-gate");
    expect(gate).toHaveTextContent("26 of 26");
    expect(gate).toHaveTextContent("15 of 15");
    expect(gate).toHaveTextContent("0 of 14");
  });

  it("says plainly when the ablations have not been run", async () => {
    installNetwork((url) => (url.includes("/api/ablations") ? ablationsOf(false) : routes()(url)));
    await openTab();
    expect(await screen.findByText(/Run scripts\/run_ablations.py/)).toBeInTheDocument();
    expect(screen.queryByTestId("ablation-scorer")).toBeNull();
  });
});

describe("Validation page, Live monitoring tab performance numbers", () => {
  async function openTab() {
    renderAudit();
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Live monitoring" }));
  }

  it("shows median and p95 per measure, UI latency and coverage", async () => {
    installNetwork(routes());
    await openTab();
    const t = await screen.findByTestId("performance-table");
    const row = (m: string) => t.querySelector(`tr[data-metric="${m}"]`)!;
    expect(row("ingestion_fps")).toHaveTextContent("279");
    expect(row("ingestion_fps")).toHaveTextContent("323");
    expect(row("injection_to_audit_s")).toHaveTextContent("15.0");
    expect(row("ui_update_latency")).toHaveTextContent("9");
    expect(row("ui_update_latency")).toHaveTextContent("Pass");
    expect(t).toHaveTextContent("7 runs");
    expect(t).toHaveTextContent("22 logical CPUs");
    const cov = await screen.findByTestId("coverage-card");
    expect(cov).toHaveTextContent("100.0%");
    expect(cov).toHaveTextContent("met");
  });

  it("says when performance has not been measured instead of inventing numbers", async () => {
    installNetwork((url) => (url.includes("/api/performance") ? performanceOf(false) : routes()(url)));
    await openTab();
    expect(await screen.findByText(/Run scripts\/run_performance.py/)).toBeInTheDocument();
    expect(screen.queryByTestId("performance-table")).toBeNull();
  });
});

describe("Intelligence page, Forecast tab accuracy card", () => {
  it("shows per-horizon results against persistence, time to breach and the abrupt-fault caveat", async () => {
    installNetwork(routes());
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <MemoryRouter initialEntries={["/intelligence?incident=INC-001"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Forecast" }));
    const card = await screen.findByTestId("forecast-accuracy");
    expect(within(card).getByText("+1 min").closest("tr")).toHaveTextContent("+51%");
    expect(within(card).getByText("+3 min").closest("tr")).toHaveTextContent("−1%");
    expect(within(card).getByText(/Time to breach/).closest("tr")).toHaveTextContent("20/25");
    expect(card).toHaveTextContent("against that baseline");
    expect(card).toHaveTextContent("Lab data: the forecast has not been measured.");
  });
});
