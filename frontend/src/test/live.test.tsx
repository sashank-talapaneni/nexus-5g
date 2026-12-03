import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import App from "../App";
import { LiveConnection, BACKOFF_MS } from "../live/connection";
import { MAX_TICKS, mergeTicks, useLive } from "../live/store";
import { FakeSocket, frame, groundTruth, installNetwork, stateOf, tick, tsAt } from "./fakes";

function renderApp(path = "/") {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { mutations: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const framesMsg = (i: number, latency = 10) => ({ type: "frames", seq: i + 1, timestamp: tsAt(i), frames: tick(i, latency) });

describe("live store", () => {
  it("merges frames into ordered, de-duplicated ticks", () => {
    const a = mergeTicks([], [...tick(1), ...tick(0)]);
    expect(a.map((t) => t.ts)).toEqual([tsAt(0), tsAt(1)]);
    const b = mergeTicks(a, [...tick(1, 99), ...tick(2)]);
    expect(b).toHaveLength(3);
    expect(b[1].frames[0].metrics.latency_ms.value).toBe(99); // same timestamp replaces, never duplicates
  });

  it("keeps only the newest 120 ticks", () => {
    const frames = Array.from({ length: MAX_TICKS + 30 }, (_, i) => frame("upf_1", i));
    const t = mergeTicks([], frames);
    expect(t).toHaveLength(MAX_TICKS);
    expect(t[t.length - 1].ts).toBe(tsAt(MAX_TICKS + 29));
  });
});

describe("dashboard on live data", () => {
  it("shows a skeleton first, then the live numbers and the source", async () => {
    renderApp();
    expect(screen.getAllByRole("status", { name: "Loading" }).length).toBeGreaterThan(0);
    expect(await screen.findByText("12 of 12 nodes reporting")).toBeInTheDocument();
    expect(screen.getByText(/Latency, mean of nodes/)).toBeInTheDocument();
    expect(screen.getAllByText("10.0").length).toBeGreaterThan(0); // mean latency in ms
    expect(screen.getByLabelText("Data source")).toHaveTextContent("Simulation data");
    expect(screen.getByText(/Source: Simulation data · Latency in ms/)).toBeInTheDocument();
  });

  it("says the risk is warming up, not a made-up number, and shows no incident", async () => {
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    expect(screen.getByTestId("risk")).toHaveTextContent("n/a");
    expect(screen.getByText(/Fault risk: warming up \(0 of 12 nodes scored\)/)).toBeInTheDocument();
    expect(screen.getAllByText("Risk not scored yet")).toHaveLength(3);
    expect(screen.getByText("Scoring warming up")).toBeInTheDocument();
    expect(screen.queryByText("No active incident")).toBeNull();
  });

  it("shows an error with a retry when the backend is unreachable", async () => {
    installNetwork(() => {
      throw new Error("down");
    });
    renderApp();
    const alerts = await screen.findAllByRole("alert");
    expect(alerts[0]).toHaveTextContent(/could not be loaded/);
    expect(screen.getAllByRole("button", { name: "Retry" }).length).toBeGreaterThan(0);
  });

  it("shows an empty state before the first frame", async () => {
    installNetwork(() => stateOf([]));
    renderApp();
    expect((await screen.findAllByText(/Waiting for the first frame|No frames for this slice/)).length).toBeGreaterThan(0);
  });

  it("renders a missing metric as n/a, never a made-up number", async () => {
    const st = stateOf([0]);
    for (const f of st.frames) f.metrics.latency_ms = { value: null, quality: "unavailable" };
    installNetwork(() => st);
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    expect(screen.getAllByText("n/a").length).toBeGreaterThan(1);
  });

  it("appends frames that arrive on the WebSocket", async () => {
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    await waitFor(() => expect(FakeSocket.instances.length).toBe(1));
    act(() => {
      FakeSocket.last.open();
      FakeSocket.last.message(framesMsg(3, 40));
    });
    expect(useLive.getState().ticks).toHaveLength(4);
    await waitFor(() => expect(screen.getAllByText("40.0").length).toBeGreaterThan(0));
    expect(screen.getByTestId("link-status")).toHaveTextContent("Live");
  });

  it("inject sends the chosen fault, shows the running fault, and clear removes it", async () => {
    const calls: { url: string; body: unknown }[] = [];
    installNetwork((url, init) => {
      if (init?.method === "POST" && url.includes("/api/sim/")) {
        calls.push({ url, body: init.body ? JSON.parse(String(init.body)) : null });
        return url.endsWith("/clear") ? { cleared: 1 } : { ground_truth: groundTruth("router_2") };
      }
      return stateOf([0, 1, 2]);
    });
    const user = userEvent.setup();
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    await user.selectOptions(screen.getByLabelText("Fault type"), "latency_spike");
    await user.selectOptions(screen.getByLabelText("Node", { selector: "#fn" }), "router_2");
    await user.click(screen.getByRole("button", { name: "Inject fault" }));
    expect(await screen.findByText("Injected latency spike on router_2.")).toBeInTheDocument();
    expect(calls[0].url).toMatch(/\/api\/sim\/inject$/);
    expect(calls[0].body).toMatchObject({ fault_type: "latency_spike", node_id: "router_2", severity: 0.7, duration_s: 300 });

    // the server announces the fault on the stream
    act(() => {
      FakeSocket.last.open();
      FakeSocket.last.message({ type: "event", event: "fault_injected", timestamp: tsAt(3), ground_truth: groundTruth("router_2") });
    });
    expect(await screen.findByText("Injected fault running on router_2")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Clear faults" }));
    expect(await screen.findByText("Cleared 1 fault.")).toBeInTheDocument();
    act(() => FakeSocket.last.message({ type: "event", event: "faults_cleared", timestamp: tsAt(4), cleared: 1 }));
    await waitFor(() => expect(screen.queryByText("Injected fault running on router_2")).toBeNull());
  });

  it("shows the server error text when injection is refused", async () => {
    installNetwork((_url, init) => {
      if (init?.method === "POST") {
        return new Response(JSON.stringify({ detail: "Fault injection is only available when the data source is simulation." }), { status: 409 });
      }
      return stateOf([0]);
    });
    const user = userEvent.setup();
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    await user.click(screen.getByRole("button", { name: "Inject fault" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/only available when the data source is simulation/);
  });

  it("turns injection off and labels the source when the data is not simulation", async () => {
    installNetwork(() => stateOf([0], { source: "open5gs_recorded", source_label: "Open5GS recorded session", sim: null }));
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    expect(screen.getByLabelText("Data source")).toHaveTextContent("Open5GS recorded session");
    expect(screen.getByRole("button", { name: "Inject fault" })).toBeDisabled();
    expect(screen.getByTestId("acting-on")).toHaveTextContent("Injection is off");
  });
});

describe("reconnect and recovery", () => {
  it("shows Reconnecting, retries with backoff, then catches up over HTTP with since=", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const urls: string[] = [];
    installNetwork((url) => {
      urls.push(url);
      return url.includes("since=") ? stateOf([3, 4, 5]) : stateOf([0, 1, 2]);
    });
    renderApp();
    await screen.findByText("12 of 12 nodes reporting");
    act(() => {
      FakeSocket.last.open();
      FakeSocket.last.message(framesMsg(3)); // last frame seen live is tick 3
    });
    expect(screen.getByTestId("link-status")).toHaveTextContent("Live");

    // connection drops
    act(() => FakeSocket.last.drop());
    expect(screen.getByTestId("link-status")).toHaveTextContent("Reconnecting...");
    expect(screen.getAllByText("Reconnecting...").length).toBeGreaterThan(1); // header and DataState banners
    expect(FakeSocket.instances).toHaveLength(1);

    // first retry after the first backoff step
    await act(async () => {
      vi.advanceTimersByTime(BACKOFF_MS[0] + 10);
    });
    expect(FakeSocket.instances).toHaveLength(2);
    act(() => FakeSocket.last.open());

    // missed ticks 4 and 5 arrive over HTTP, asked for after the last frame we had (tick 3)
    await waitFor(() => expect(urls.some((u) => u.includes(`since=${encodeURIComponent(tsAt(3))}`))).toBe(true));
    await waitFor(() => expect(useLive.getState().ticks.map((t) => t.ts)).toContain(tsAt(5)));
    const stamps = useLive.getState().ticks.map((t) => t.ts);
    expect(stamps).toEqual([...stamps].sort());
    expect(new Set(stamps).size).toBe(stamps.length); // no duplicates after merging
    expect(screen.getByTestId("link-status")).toHaveTextContent("Live");
  });

  it("backs off further on repeated failures and stops after stop()", async () => {
    vi.useFakeTimers();
    const conn = new LiveConnection({
      createSocket: (u) => new FakeSocket(u) as unknown as WebSocket,
      fetchState: async () => stateOf([0]),
      url: "ws://test",
    });
    FakeSocket.instances = [];
    await conn.start();
    expect(FakeSocket.instances).toHaveLength(1);
    FakeSocket.last.drop();
    vi.advanceTimersByTime(BACKOFF_MS[0]);
    expect(FakeSocket.instances).toHaveLength(2);
    FakeSocket.last.drop();
    vi.advanceTimersByTime(BACKOFF_MS[0]); // second wait is longer, so nothing yet
    expect(FakeSocket.instances).toHaveLength(2);
    vi.advanceTimersByTime(BACKOFF_MS[1]);
    expect(FakeSocket.instances).toHaveLength(3);
    conn.stop();
    FakeSocket.instances.forEach((s) => s.drop());
    vi.advanceTimersByTime(60000);
    expect(FakeSocket.instances).toHaveLength(3);
  });

  it("ignores malformed stream messages", async () => {
    const conn = new LiveConnection({
      createSocket: (u) => new FakeSocket(u) as unknown as WebSocket,
      fetchState: async () => stateOf([0]),
      url: "ws://test",
    });
    await conn.start();
    act(() => {
      FakeSocket.last.open();
      FakeSocket.last.onmessage?.({ data: "not json" } as MessageEvent);
    });
    expect(useLive.getState().ticks).toHaveLength(1);
    conn.stop();
  });
});
