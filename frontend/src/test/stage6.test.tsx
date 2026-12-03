import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { useUi } from "../store/ui";
import { incidentOf, installNetwork, routes, sourcesOf } from "./fakes";

const base = { fallback_active: false, offer_fallback: false, placeholder: false, selectable: false, last_frame_at: null };
const down = [
  { ...base, source: "simulation", label: "Simulation data", health: "ok", active: false, detail: "Deterministic simulator.", selectable: true },
  { ...base, source: "open5gs_live", label: "Open5GS live: disconnected", health: "down", active: true, offer_fallback: true, detail: "Prometheus at http://localhost:9090 is unreachable (ConnectError). No frames are being stored and nothing is substituted." },
  { ...base, source: "open5gs_recorded", label: "Open5GS recorded session (placeholder)", health: "ok", active: false, placeholder: true, selectable: true, detail: "PLACEHOLDER fixture: generated in the real format, not captured from Open5GS." },
  { ...base, source: "upload", label: "Uploaded data", health: "not_configured", active: false, detail: "No file uploaded yet" },
];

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
afterEach(() => vi.unstubAllGlobals());

describe("Open5GS source cards", () => {
  it("shows disconnected live source in amber, offers simulation, and switches on click", async () => {
    const calls: { url: string; body?: string }[] = [];
    const sim = sourcesOf();
    const fetchMock = installNetwork((url, init) => {
      calls.push({ url, body: init?.body as string | undefined });
      if (url.includes("/api/sources/switch")) return sim;
      if (url.includes("/api/sources/status")) return down;
      return routes()(url);
    });
    renderAt("/sources");
    const live = await screen.findByText(/nothing is substituted/);
    expect(live).toBeTruthy();
    const card = document.querySelector('[data-source="open5gs_live"]') as HTMLElement;
    expect(card.dataset.health).toBe("down");
    expect(screen.getByText("Placeholder, not a real capture")).toBeTruthy();
    // the header pill follows the real status: amber and not "live"
    const pill = await screen.findByLabelText("Data source");
    await waitFor(() => expect(pill.textContent).toBe("Open5GS live: disconnected"));
    expect(pill.className).toContain("amber");

    await userEvent.click(screen.getByTestId("switch-fallback"));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).includes("/api/sources/switch"))).toBe(true));
    const post = calls.find((c) => c.url.includes("/api/sources/switch"))!;
    expect(JSON.parse(post.body!)).toEqual({ source: "simulation", fallback: true });
  });

  it("lets the recorded session be selected, labelled recorded not live", async () => {
    installNetwork((url) => (url.includes("/api/sources/status") ? down : routes()(url)));
    renderAt("/sources");
    const btn = await screen.findByTestId("use-open5gs_recorded");
    expect(btn).toBeTruthy();
    expect(screen.queryByText("Open5GS recorded session (placeholder)")).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/recorded[^.]*\blive telemetry\b/i);
  });
});

describe("Audit source column", () => {
  it("names the source each decision used", async () => {
    installNetwork(routes({ decisions: [], incidents: [incidentOf({ source: "open5gs_recorded" })] }));
    renderAt("/audit");
    await userEvent.setup().click(await screen.findByRole("tab", { name: "Incident audit" }));
    const table = await screen.findByTestId("audit-table");
    expect(table).toHaveTextContent("Source");
    expect(table).toHaveTextContent("Open5GS recorded");
  });
});
