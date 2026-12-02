import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { DataState } from "../components/DataState";
import { useUi } from "../store/ui";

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
    ["/intelligence?incident=INC-001", /Calibration active/],
    ["/sources", /Metric availability/],
    ["/audit", /Incident history and decisions/],
  ];
  it.each(cases)("%s", (path, text) => {
    renderAt(path);
    expect(screen.getAllByText(text).length).toBeGreaterThan(0);
    expect(screen.getByLabelText("Data source")).toHaveTextContent("Simulation data");
  });

  it("dashboard healthy state: nominal, incident bar hidden", () => {
    renderAt("/");
    expect(screen.getByText("All systems nominal", { exact: false })).toBeInTheDocument();
    expect(incidentBar()).toBeNull();
  });

  it("diagnosis escalated state names the failing check and hides the outcome card", () => {
    renderAt("/diagnosis?incident=INC-000");
    expect(screen.getByText("Escalated to human review")).toBeInTheDocument();
    expect(screen.getByText(/Failing check: Blast radius/)).toBeInTheDocument();
    expect(screen.queryByText("Estimated outcome")).toBeNull();
    expect(screen.queryByText("Permitted for simulation")).toBeNull();
  });

  it("diagnosis permitted state shows simulated outcome", () => {
    renderAt("/diagnosis?incident=INC-001");
    expect(screen.getByText("Permitted for simulation")).toBeInTheDocument();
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
  it("intelligence tabs switch one at a time", async () => {
    const user = userEvent.setup();
    renderAt("/intelligence?incident=INC-001");
    expect(screen.getByText("Calibration active")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Causal evidence" }));
    expect(screen.queryByText("Calibration active")).toBeNull();
    expect(screen.getByText("Correlation plus prior")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Forecast" }));
    expect(screen.getByText("Estimate")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Provenance" }));
    expect(screen.getByText("What changed since baseline (13:50)")).toBeInTheDocument();
  });

  it("validation tabs switch and keep the shared history table", async () => {
    const user = userEvent.setup();
    renderAt("/audit");
    expect(screen.getByText("Ablation: detection F1")).toBeInTheDocument();
    await user.click(screen.getByRole("tab", { name: "Live monitoring" }));
    expect(screen.queryByText("Ablation: detection F1")).toBeNull();
    expect(screen.getByText("Ingestion rate")).toBeInTheDocument();
    expect(screen.getByText("Incident history and decisions")).toBeInTheDocument();
  });

  it("shows no invented benchmark results before Stage 7", () => {
    renderAt("/audit");
    expect(screen.getByTestId("sample-notice")).toBeInTheDocument();
    expect(screen.getAllByText(/Not measured/).length).toBe(8);
    expect(screen.queryByText("0.93")).toBeNull();
  });

  it("topology: node selection and 2D toggle", async () => {
    const user = userEvent.setup();
    renderAt("/topology?incident=INC-001");
    await user.click(screen.getByRole("button", { name: /^gnb_2, nominal/ }));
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
