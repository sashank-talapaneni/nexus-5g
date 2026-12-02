import { render, screen, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { installNetwork, routes } from "./fakes";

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
  it("shows the eight pass-mark cards with real values, targets and pass or fail", async () => {
    installNetwork(routes());
    renderAudit();
    const cards = await screen.findByTestId("benchmark-cards");
    expect(within(cards).getByText("0.998")).toBeInTheDocument();
    expect(within(cards).getByText("40/40")).toBeInTheDocument();
    expect(within(cards).getAllByText("Pass").length).toBeGreaterThanOrEqual(5);
    expect(within(cards).getByText("Fail")).toBeInTheDocument(); // incident-to-audit missed its mark
    expect(within(cards).getByText(/Target <= 15 s/)).toBeInTheDocument();
  });

  it("lists every pass mark including misses and unmeasured rows, with their notes", async () => {
    installNetwork(routes());
    renderAudit();
    const table = await screen.findByTestId("targets-table");
    const miss = within(table).getByText("GRU vs best baseline (F1 difference)").closest("tr")!;
    expect(miss).toHaveAttribute("data-status", "fail");
    expect(miss).toHaveTextContent("+0.012");
    expect(miss).toHaveTextContent("The heuristic baseline is near the ceiling.");
    const cov = within(table).getByText(/Backend line coverage/).closest("tr")!;
    expect(cov).toHaveAttribute("data-status", "not_measured");
    expect(cov).toHaveTextContent("Not measured");
  });

  it("states the held-out simulator limit and keeps the old sample numbers out", async () => {
    installNetwork(routes());
    renderAudit();
    expect(await screen.findByText(/held-out simulator scenarios only/)).toBeInTheDocument();
    expect(screen.queryByText("0.93")).toBeNull();
    expect(screen.getByText(/Ablations have not been run/)).toBeInTheDocument();
  });

  it("renders the safety table per constraint and the diagnosis table per fault", async () => {
    installNetwork(routes());
    renderAudit();
    const safety = await screen.findByTestId("safety-benchmark");
    expect(within(safety).getByText("Blast radius")).toBeInTheDocument();
    expect(within(safety).getAllByText("4/4").length).toBe(2);
    expect(within(safety).getByText("1/1 accepted")).toBeInTheDocument();
    const diag = screen.getByTestId("diagnosis-benchmark");
    expect(within(diag).getByText("Congestion")).toBeInTheDocument();
    expect(within(diag).getAllByText("100%").length).toBe(2);
  });

  it("shows an error with a retry when the benchmarks cannot be loaded", async () => {
    installNetwork((url) => (url.includes("/api/benchmarks") ? new Response("nope", { status: 500 }) : routes()(url)));
    renderAudit();
    expect(await screen.findByText(/Benchmark results could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });
});
