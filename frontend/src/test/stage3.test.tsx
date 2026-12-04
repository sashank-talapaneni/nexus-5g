import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { AuditDecision, Incident } from "../api/types";
import { progressSteps } from "../components/IncidentProgress";
import { incidents as sample } from "../mocks";
import { useUi } from "../store/ui";
import { installNetwork, routes } from "./fakes";

const base = sample["INC-001"];

const CHECKS = (blast: number, ok: boolean) => [
  { name: "Confidence", value: 0.86, limit: "≥ 0.70", passed: true, reason: "Confidence 0.86 is at or above 0.70" },
  { name: "Risk class", value: "low", limit: "low", passed: true, reason: "Action risk is low" },
  {
    name: "Blast radius",
    value: blast,
    limit: "≤ 4",
    passed: ok,
    reason: ok ? `Affects ${blast} components` : `Blast radius ${blast} exceeds 4: the action would touch app_1, router_1`,
  },
  { name: "Downtime", value: "4 s", limit: "≤ 10 s", passed: true, reason: "ok" },
  { name: "Uncertainty", value: "unavailable", limit: "≤ 0.30", passed: true, reason: "Calibration unavailable, so the interval width was not evaluated" },
  { name: "Action valid", value: "yes", limit: "yes", passed: true, reason: "Action is valid for this fault" },
];

const demoA: Incident = {
  ...base,
  id: "INC-001",
  status: "simulated",
  title: "UPF congestion at upf_1 (eMBB)",
  diagnosis: {
    ...base.diagnosis!,
    root_cause: "UPF congestion at upf_1 (eMBB)",
    recommended_action: "scale_capacity",
    confidence: 0.86,
    validation_notes: ["pass: Required fields present and typed", "pass: Action belongs to the approved catalogue"],
  },
  safety_result: {
    incident_id: "INC-001",
    action: "scale_capacity",
    decision: "permitted",
    failed_checks: [],
    summary: "All 6 checks passed",
    checks: CHECKS(2, true),
  },
  simulation: {
    incident_id: "INC-001",
    action: "scale_capacity",
    before: { latency_ms: 31.4, packet_loss: 0.0514 },
    after: { latency_ms: 14.1, packet_loss: 0.0154 },
    assumptions: ["Extra capacity absorbs the excess load (assumed)."],
    risk: "low",
    simulated: true,
  },
};

const demoB: Incident = {
  ...demoA,
  id: "INC-002",
  status: "escalated",
  title: "Router congestion at router_1 (shared fabric)",
  node_id: "router_1",
  diagnosis: {
    ...demoA.diagnosis!,
    incident_id: "INC-002",
    affected_node: "router_1",
    root_cause: "Router congestion at router_1 (shared fabric, slices URLLC, eMBB, mMTC)",
    recommended_action: "alternate_path",
  },
  safety_result: {
    incident_id: "INC-002",
    action: "alternate_path",
    decision: "escalated",
    failed_checks: ["Blast radius"],
    summary: "Blast radius 9 exceeds 4: the action would touch app_1, router_1. Escalated to human review.",
    checks: CHECKS(9, false),
  },
  simulation: null,
};

const pending: Incident = { ...base, id: "INC-003", status: "open", diagnosis: null, safety_result: null, simulation: null };

function decision(over: Partial<AuditDecision> & { id: string; incident_id: string }): AuditDecision {
  const inc = over.incident_id === "INC-002" ? demoB : demoA;
  return {
    timestamp: "2026-01-01T00:00:30Z",
    fault_type: "congestion",
    node_id: inc.diagnosis!.affected_node,
    mechanism: "heuristic_fallback",
    diagnosis_label: "Offline rules",
    action: inc.diagnosis!.recommended_action,
    decision: inc.safety_result!.decision,
    reason: inc.safety_result!.summary,
    failed_checks: inc.safety_result!.failed_checks ?? [],
    constraints: inc.safety_result!.checks,
    diagnosis: inc.diagnosis!,
    simulation: inc.simulation ?? null,
    source: "simulation",
    ...over,
  } as AuditDecision;
}

function renderAt(path: string, r: Parameters<typeof routes>[0] = {}, handler?: (url: string, init?: RequestInit) => unknown) {
  const route = routes(r);
  const fetchMock = installNetwork((url, init) => (handler?.(url, init) as never) ?? route(url));
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return fetchMock;
}

beforeEach(() => {
  useUi.setState({ incidentId: null, selectedNode: "upf_1", dismissed: [] });
});

describe("Diagnosis page on real incident data", () => {
  it("permitted: six checks pass, outcome card is labelled simulated", async () => {
    renderAt("/diagnosis?incident=INC-001", { incidents: [demoA] });
    expect(await screen.findByTestId("root-cause")).toHaveTextContent("UPF congestion at upf_1 (eMBB)");
    expect(within(screen.getByTestId("diagnosis-card")).getByText("Offline rules")).toBeInTheDocument();
    expect(screen.getByText(/Confidence 0.86, not calibrated/)).toBeInTheDocument();
    const gate = screen.getByTestId("safety-gate");
    expect(within(gate).getByText("Permitted for simulation")).toBeInTheDocument();
    expect(gate.querySelectorAll("tr[data-check]")).toHaveLength(6);
    expect(gate.querySelectorAll('tr[data-passed="false"]')).toHaveLength(0);
    expect(screen.getByText("Simulated, not a real change")).toBeInTheDocument();
    expect(screen.getByTestId("action")).toHaveTextContent("scale_capacity");
    expect(screen.getByTestId("validation")).toHaveTextContent("Required fields present and typed");
    expect(screen.getByTestId("graph-context")).toBeInTheDocument();
  });

  it("escalated: amber chip, names the failing check with its exact reason, hides the outcome", async () => {
    renderAt("/diagnosis?incident=INC-002", { incidents: [demoB] });
    expect(await screen.findByText("Escalated to human review")).toBeInTheDocument();
    const reason = screen.getByTestId("escalation-reason");
    expect(reason).toHaveTextContent("Blast radius 9 exceeds 4");
    expect(reason).toHaveTextContent("Failing check: Blast radius");
    expect(screen.queryByText("Estimated outcome")).toBeNull();
    expect(screen.queryByText("Permitted for simulation")).toBeNull();
    const failing = screen.getByTestId("safety-gate").querySelectorAll('tr[data-passed="false"]');
    expect(failing).toHaveLength(1);
    expect(failing[0]).toHaveAttribute("data-check", "Blast radius");
    expect(screen.getByTestId("diagnosis-page")).toHaveAttribute("data-decision", "escalated");
  });

  it("failed provider validation is shown, with human review requested", async () => {
    const bad: Incident = {
      ...demoA,
      diagnosis: {
        ...demoA.diagnosis!,
        validation_passed: false,
        requires_human_review: true,
        validation_notes: ["fail: recommended_action: Input should be a valid enumeration member", "pass: Offline diagnosis used instead"],
      },
    };
    renderAt("/diagnosis?incident=INC-001", { incidents: [bad] });
    expect(await screen.findByText("Check failed, offline diagnosis used")).toBeInTheDocument();
    expect(screen.getByText("Human review requested")).toBeInTheDocument();
    expect(screen.getByText("✕ Fail")).toBeInTheDocument();
  });

  it("pending: says the diagnosis is pending and can run it on request", async () => {
    const user = userEvent.setup();
    const fetchMock = renderAt("/diagnosis?incident=INC-003", { incidents: [pending] }, (url, init) =>
      url.includes("/diagnose") && init?.method === "POST" ? demoA : undefined,
    );
    expect(await screen.findByTestId("diagnosis-pending")).toHaveTextContent("Diagnosis pending");
    await user.click(screen.getByRole("button", { name: "Run diagnosis now" }));
    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u).includes("/api/incidents/INC-003/diagnose") && (i as RequestInit)?.method === "POST")).toBe(true));
  });

  it("no incident selected: one sentence and one action", async () => {
    renderAt("/diagnosis");
    expect(await screen.findByText(/No incident selected/)).toBeInTheDocument();
  });

  it("unknown incident: says so", async () => {
    renderAt("/diagnosis?incident=INC-404");
    expect(await screen.findAllByText(/No incident INC-404/)).not.toHaveLength(0);
  });
});

describe("incident progress", () => {
  it("follows the real incident state", () => {
    const states = (i: Incident) => Object.fromEntries(progressSteps(i).map((s) => [s.key, s.state]));
    expect(states(pending)).toMatchObject({ detected: "done", diagnosed: "now", gate: "todo", outcome: "todo", cleared: "todo" });
    expect(states(demoA)).toMatchObject({ diagnosed: "done", gate: "done", outcome: "done", cleared: "todo" });
    expect(states(demoB)).toMatchObject({ gate: "done", outcome: "warn" });
    expect(progressSteps(demoB).find((s) => s.key === "outcome")?.label).toBe("Escalated to human review");
    expect(states({ ...demoA, status: "resolved" }).cleared).toBe("done");
  });

  it("shows on the dashboard and the incident bar carries the status", async () => {
    renderAt("/?incident=INC-002", { incidents: [demoB] });
    expect(await screen.findByTestId("incident-progress")).toHaveTextContent("Escalated to human review");
    expect(screen.getByTestId("incident-bar")).toHaveTextContent("Escalated");
    expect(screen.getByTestId("incident-bar")).toHaveTextContent("Router congestion at router_1");
  });
});

async function openAuditTab() {
  await userEvent.setup().click(await screen.findByRole("tab", { name: "Incident audit" }));
}
async function openAudit() {
  await openAuditTab();
  return screen.findByTestId("audit-table");
}

describe("Audit page", () => {
  const decisions = [decision({ id: "AUD-0002", incident_id: "INC-002" }), decision({ id: "AUD-0001", incident_id: "INC-001" })];

  it("lists stored decisions with label, decision and reason", async () => {
    renderAt("/audit", { decisions, incidents: [demoA, demoB] });
    const table = await openAudit();
    const rows = table.querySelectorAll("tbody tr");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveAttribute("data-incident", "INC-002");
    expect(rows[0]).toHaveTextContent("Escalated");
    expect(rows[0]).toHaveTextContent("Blast radius 9 exceeds 4");
    expect(rows[1]).toHaveTextContent("Permitted");
    expect(rows[1]).toHaveTextContent("Offline rules");
    expect(rows[1]).toHaveTextContent("heuristic_fallback");
  });

  it("filters by decision", async () => {
    const user = userEvent.setup();
    renderAt("/audit", { decisions, incidents: [demoA, demoB] });
    const table = await openAudit();
    await user.selectOptions(screen.getByLabelText("Filter by decision"), "escalated");
    expect(table.querySelectorAll("tbody tr")).toHaveLength(1);
    expect(table.querySelector("tbody tr")).toHaveAttribute("data-incident", "INC-002");
  });

  it("shows pending incidents that have no decision yet", async () => {
    renderAt("/audit", { decisions: [], incidents: [pending] });
    const table = await openAudit();
    expect(table.querySelector("tbody tr")).toHaveAttribute("data-decision", "pending");
    expect(table).toHaveTextContent("Waiting for the diagnosis");
  });

  it("shows the audit record for the selected incident", async () => {
    renderAt("/audit?incident=INC-002", { decisions, incidents: [demoB] });
    const rec = await screen.findByTestId("audit-record");
    expect(rec).toHaveTextContent("AUD-0002");
    expect(rec).toHaveTextContent("Escalated to human review");
    expect(rec.querySelectorAll("tbody tr")).toHaveLength(6);
  });

  it("shows the provisional and confirmed entries as two linked rows", async () => {
    const both = [
      decision({ id: "AUD-0002", incident_id: "INC-001", stage: "confirmed", amends: "AUD-0001", changes: "unchanged" }),
      decision({ id: "AUD-0001", incident_id: "INC-001", stage: "provisional", simulation: null }),
    ];
    renderAt("/audit?incident=INC-001", { decisions: both, incidents: [demoA] });
    const rec = await screen.findByTestId("audit-record");
    expect(rec).toHaveTextContent("Audit record AUD-0002");
    const entries = screen.getByTestId("diagnosis-entries");
    expect(entries.querySelector('tr[data-stage="provisional"]')).toHaveTextContent("Nothing was executed");
    expect(entries.querySelector('tr[data-stage="confirmed"]')).toHaveTextContent("amends AUD-0001");
    expect(entries).toHaveTextContent("Against the provisional entry: unchanged");
    const rows = screen.getByTestId("audit-table").querySelectorAll('tr[data-incident="INC-001"]');
    expect(Array.from(rows).map((r) => r.getAttribute("data-decision"))).toEqual(["permitted", "provisional"]);
    expect(screen.getByTestId("audit-table")).toHaveTextContent("Confirmed, amends AUD-0001");
  });

  it("says nothing was done while a provisional entry is not yet confirmed", async () => {
    const only = [decision({ id: "AUD-0001", incident_id: "INC-001", stage: "provisional", simulation: null })];
    renderAt("/audit?incident=INC-001", { decisions: only, incidents: [demoA] });
    const rec = await screen.findByTestId("audit-record");
    expect(rec).toHaveTextContent("Provisional, no action taken");
    expect(rec).toHaveTextContent("Not confirmed by a re-check, so no action has been taken.");
    expect(rec).not.toHaveTextContent("Permitted for simulation");
  });

  it("empty state is one sentence", async () => {
    renderAt("/audit");
    await openAuditTab();
    expect(await screen.findByText(/No incidents yet/)).toBeInTheDocument();
  });

  it("Export JSON downloads the export from the API", async () => {
    const user = userEvent.setup();
    const created: Blob[] = [];
    vi.stubGlobal("URL", { ...URL, createObjectURL: (b: Blob) => (created.push(b), "blob:x"), revokeObjectURL: () => {} });
    const exp = { exported_at: "2026-01-01T00:00:00Z", source_label: "Simulation data", decisions, events: [] };
    const fetchMock = renderAst(exp);
    await openAudit();
    await user.click(screen.getByRole("button", { name: "Export JSON" }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(fetchMock.mock.calls.some(([u]) => String(u).endsWith("/api/audit/export"))).toBe(true);
    expect(JSON.parse(await created[0].text()).decisions).toHaveLength(2);

    function renderAst(payload: unknown) {
      return renderAt("/audit", { decisions, incidents: [demoA] }, (url) => (url.endsWith("/api/audit/export") ? payload : undefined));
    }
  });

  it("error state says what happened and offers a retry", async () => {
    renderAt("/audit", {}, (url) => (url.includes("/api/audit/decisions") ? new Response("{}", { status: 500 }) : undefined));
    await openAuditTab();
    expect(await screen.findByText(/audit trail could not be loaded/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
  });
});
