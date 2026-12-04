import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { DataState } from "../components/DataState";
import { useUi } from "../store/ui";
import { benchmarksOf, installNetwork, routes } from "./fakes";

function Where() {
  const l = useLocation();
  return <div data-testid="loc">{l.pathname + l.search}</div>;
}

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
        <Where />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const incidentBar = () => screen.queryByLabelText("Selected incident");

beforeEach(() => {
  useUi.setState({ incidentId: null, selectedNode: "upf_1" });
});

describe("pages render", () => {
  const cases: [string, RegExp][] = [
    ["/", /All systems nominal/],
    ["/topology?incident=INC-001", /Network twin · 12 nodes/],
    ["/diagnosis?incident=INC-001", /Suspected UPF congestion on upf_1/],
    ["/intelligence?incident=INC-001", /One section shows at a time/],
    ["/sources", /Metric availability/],
    ["/audit", /Detection, localisation and calibration/],
  ];
  it.each(cases)("%s", async (path, text) => {
    renderAt(path);
    expect((await screen.findAllByText(text)).length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Data source")).toHaveTextContent("Simulation data");
  });

  it("dashboard healthy state: nominal, incident bar hidden", () => {
    renderAt("/");
    expect(screen.getByText("All systems nominal", { exact: false })).toBeInTheDocument();
    expect(incidentBar()).toBeNull();
  });

  it("diagnosis escalated state names the failing check and hides the outcome card", async () => {
    renderAt("/diagnosis?incident=INC-000");
    expect(await screen.findByText("Escalated to human review")).toBeInTheDocument();
    expect(screen.getByText(/Failing check: Blast radius/)).toBeInTheDocument();
    expect(screen.queryByText("Estimated outcome")).toBeNull();
    expect(screen.queryByText("Permitted for simulation")).toBeNull();
  });

  it("diagnosis permitted state shows simulated outcome", async () => {
    renderAt("/diagnosis?incident=INC-001");
    expect(await screen.findByText("Permitted for simulation")).toBeInTheDocument();
    expect(screen.getByText("Simulated, not a real change")).toBeInTheDocument();
  });
});

describe("navigation and incident bar", () => {
  it("has six sections and the incident bar survives navigation", async () => {
    const user = userEvent.setup();
    renderAt("/?incident=INC-001");
    const nav = screen.getByRole("navigation", { name: "Sections" });
    expect(within(nav).getAllByRole("link")).toHaveLength(6);
    expect(await screen.findByLabelText("Selected incident")).toBeInTheDocument();
    for (const name of ["Topology and twin", "Diagnosis", "Intelligence", "Data sources", "Validation and audit", "Dashboard"]) {
      await user.click(within(nav).getByRole("link", { name }));
      expect(await screen.findByLabelText("Selected incident")).toBeInTheDocument();
      expect(screen.getByTestId("loc")).toHaveTextContent("incident=INC-001");
    }
  });

  it("incident bar follows the URL parameter and can be cleared", async () => {
    const user = userEvent.setup();
    renderAt("/audit?incident=INC-000");
    expect(await screen.findByLabelText("Selected incident")).toHaveTextContent("INC-000");
    await user.click(screen.getByRole("button", { name: "Clear incident" }));
    expect(incidentBar()).toBeNull();
    expect(screen.getByTestId("loc")).not.toHaveTextContent("incident=");
  });

  it("unknown incident id shows a clear message instead of crashing", async () => {
    renderAt("/?incident=INC-999");
    expect(await screen.findByText(/Incident not found/)).toBeInTheDocument();
  });
});

describe("client-side tabs", () => {
  it("validation page has four tabs and switches between them", async () => {
    const user = userEvent.setup();
    installNetwork(routes());
    renderAt("/audit");
    const tabs = within(await screen.findByRole("tablist", { name: "Validation sections" })).getAllByRole("tab");
    expect(tabs.map((t) => t.textContent)).toEqual(["Offline benchmarks", "Ablations", "Live monitoring", "Incident audit"]);
    expect(await screen.findByText("Safety gate benchmark")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Live monitoring" }));
    expect(screen.queryByText("Safety gate benchmark")).toBeNull();
    expect(await screen.findByText("Ingestion rate")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Incident audit" }));
    expect(screen.getByText("Incident history and decisions")).toBeInTheDocument();
  });

  it("shows no benchmark numbers when none have been run", async () => {
    installNetwork((url) => (url.includes("/api/benchmarks") ? benchmarksOf(false) : routes()(url)));
    renderAt("/audit");
    expect(await screen.findByText(/No benchmark has been run/)).toBeInTheDocument();
    expect(screen.queryByTestId("targets-table")).toBeNull();
  });

  it("topology: node selection and 2D toggle", async () => {
    const user = userEvent.setup();
    renderAt("/topology?incident=INC-001");
    await user.click(screen.getByRole("button", { name: /^gnb_2, not scored/ }));
    expect((await screen.findAllByText("gnb_2")).length).toBeGreaterThan(0);
    expect(await screen.findByText("No active incident on this node.")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "2D graph" }));
    expect(screen.getByRole("group", { name: /2D network graph/ })).toBeInTheDocument();
  });
});

describe("DataState", () => {
  it("loading shows a skeleton, not children", () => {
    render(<DataState status="loading">child</DataState>);
    expect(screen.getByRole("status", { name: "Loading" })).toBeInTheDocument();
    expect(screen.queryByText("child")).toBeNull();
  });
  it("empty shows one sentence and one action", async () => {
    const onAct = vi.fn();
    render(<DataState status="empty" emptyText="No alerts yet." emptyActionLabel="Inject a fault" onEmptyAction={onAct}>child</DataState>);
    expect(screen.getByText("No alerts yet.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Inject a fault" }));
    expect(onAct).toHaveBeenCalled();
  });
  it("error says what happened and retries", async () => {
    const onRetry = vi.fn();
    render(<DataState status="error" onRetry={onRetry}>child</DataState>);
    expect(screen.getByRole("alert")).toHaveTextContent("could not be loaded");
    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalled();
  });
  it("disconnected shows a Reconnecting banner and keeps content", () => {
    render(<DataState status="disconnected">child</DataState>);
    expect(screen.getByText("Reconnecting...")).toBeInTheDocument();
    expect(screen.getByText("child")).toBeInTheDocument();
  });
  it("ready renders children only", () => {
    render(<DataState status="ready">child</DataState>);
    expect(screen.getByText("child")).toBeInTheDocument();
    expect(screen.queryByText("Reconnecting...")).toBeNull();
  });
});

describe("reduce motion", () => {
  it("toggle sets the data attribute and store", async () => {
    const user = userEvent.setup();
    renderAt("/");
    await user.click(screen.getByLabelText("Reduce motion"));
    expect(useUi.getState().reduceMotion).toBe(true);
    expect(document.documentElement.dataset.reduceMotion).toBe("true");
    await user.click(screen.getByLabelText("Reduce motion"));
    expect(document.documentElement.dataset.reduceMotion).toBe("false");
  });
});
