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
    // hard and lab sets were never run: marked as such, never filled in
    expect(f1).toHaveTextContent("not run");
    const miss = within(table).getByText("GRU vs best baseline (F1 difference)").closest("tr")!;
    expect(miss).toHaveAttribute("data-status", "fail");
    expect(miss).toHaveTextContent("+0.012");
    expect(miss).toHaveTextContent("Missed");
    expect(miss).toHaveTextContent("The heuristic baseline is near the ceiling.");
    const cov = within(table).getByText(/Backend line coverage/).closest("tr")!;
    expect(cov).toHaveAttribute("data-status", "not_measured");
  });

  it("states the held-out simulator limit and keeps the old sample numbers out", async () => {
    installNetwork(routes());
    renderAudit();
    expect(await screen.findByText(/Held-out scenarios only/)).toBeInTheDocument();
    expect(screen.queryAllByText("not run").length).toBeGreaterThan(0);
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
    expect(within(diag).getByText(/LLM \(hosted\)/)).toBeInTheDocument();
    expect(within(diag).getByText(/Not run: no API key/)).toBeInTheDocument();
    expect(within(diag).getByText("0.01 s")).toBeInTheDocument(); // measured diagnosis latency, 10 ms
  });

  it("forecast card shows each horizon, abrupt faults and time to breach", async () => {
    installNetwork(routes());
    renderAudit();
    const fc = await screen.findByTestId("forecast-benchmark");
    expect(within(fc).getByText("+1 min").closest("tr")).toHaveTextContent("+51%");
    expect(within(fc).getByText("+5 min").closest("tr")).toHaveTextContent("−2%");
    expect(within(fc).getByText(/Time to breach/).closest("tr")).toHaveTextContent("55% (17/31)");
    expect(fc).toHaveTextContent("1 to 2% worse");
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
    expect(within(card).getByText(/Time to breach/).closest("tr")).toHaveTextContent("55% (17/31)");
    expect(card).toHaveTextContent("1 to 2% worse than the baseline");
  });
});
