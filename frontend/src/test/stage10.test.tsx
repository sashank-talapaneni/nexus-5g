import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { Diagnosis, Incident } from "../api/types";
import { ReasonerAblation, ReasonerTable } from "../components/ReasonerBenchmark";
import { incident001 } from "../mocks";
import { useUi } from "../store/ui";

const rag = {
  observed_symptoms: ["Latency up", "Throughput down"],
  incidents: [{ id: "KB-007", title: "UPF queue build-up", fault_type: "congestion", similarity: 0.79, seed: true, shared_symptoms: ["Latency up"], action: "scale_capacity", corrective_action: "Scale", origin: "knowledge base" }],
  neighbourhood: ["router_1"],
  nodes: [],
  edges: [],
  graph_incidents: 59,
};
const llm: Partial<Diagnosis> = {
  provider: "llm",
  provider_label: "LLM: ollama/qwen2.5:3b",
  reasoner_model: "qwen2.5:3b",
  schema_valid: true,
  reasoning: "PRB utilisation is far above baseline.",
  retrieved_context: rag as never,
  evidence_items: [
    { id: "E1", kind: "metric", text: "PRB utilization 20% to 90% at upf_1", used: "yes" },
    { id: "E2", kind: "incident", text: "KB-007 UPF queue build-up", used: "weak" },
  ],
};

function setup(over: Partial<Diagnosis>, status: Incident["status"] = "simulated") {
  const inc = { ...incident001, status, diagnosis: status === "diagnosing" ? null : { ...incident001.diagnosis!, ...over } } as Incident;
  vi.stubGlobal("fetch", vi.fn(async (url: string) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "").split("?")[0];
    const body = path === "/api/incidents/INC-001" ? inc : path === "/api/incidents" ? { incidents: [inc] } : {};
    return new Response(JSON.stringify(body), { status: 200 });
  }));
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={["/diagnosis?incident=INC-001"]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => useUi.setState({ incidentId: null, selectedNode: "upf_1" }));

describe("Diagnosis with the LLM reasoner and GraphRAG context", () => {
  it("labels the model, shows schema validity, the retrieved graph and the numbered evidence", async () => {
    setup(llm);
    const card = await screen.findByTestId("diagnosis-card");
    expect(within(card).getByText("LLM: ollama/qwen2.5:3b")).toBeInTheDocument();
    expect(within(card).getByText("Schema valid")).toBeInTheDocument();
    expect(within(card).getByText("In approved catalogue")).toBeInTheDocument();
    expect(within(card).getByTestId("reasoning")).toHaveTextContent("PRB utilisation");
    expect(screen.getByTestId("graph-context")).toHaveAccessibleName(/KB-007 similarity 0.79.*Latency up.*router_1/);
    const table = screen.getByTestId("evidence-table");
    expect(within(table).getByRole("row", { name: /^E1 .* Yes$/ })).toBeInTheDocument();
    expect(within(table).getByRole("row", { name: /^E2 .* Weak$/ })).toBeInTheDocument();
    expect(screen.queryByTestId("llm-fallback-banner")).toBeNull();
  });

  it("explains how to read the GraphRAG graph below the similar incidents", async () => {
    setup(llm);
    const guide = await screen.findByTestId("graph-reading-guide");
    expect(within(guide).getByText("How to read this graph")).toBeInTheDocument();
    expect(within(guide).getAllByRole("listitem")).toHaveLength(6);
    expect(guide).toHaveTextContent(/KB is a written knowledge-base case, LAB a real fault from a lab session/);
    expect(guide).toHaveTextContent(/not proof of cause/);
    expect(screen.getByTestId("retrieved-context")).toContainElement(guide);
    expect(screen.getByTestId("similar").compareDocumentPosition(guide) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("keeps how the diagnosis was produced collapsed at the bottom", async () => {
    setup(llm);
    const how = await screen.findByTestId("how-produced");
    expect(how).not.toHaveAttribute("open");
    expect(within(how).getByText("How this diagnosis was produced")).toBeInTheDocument();
    expect(how).toContainElement(screen.getByTestId("reasoner-io"));
    expect(how).toContainElement(screen.getByTestId("reasoner-chain"));
  });

  it("shows an amber banner with the reason when the model could not answer", async () => {
    setup({ provider: "offline", provider_label: "Offline rules", reasoner_model: "qwen2.5:3b", fallback_reason: "provider raised ConnectError", requires_human_review: true, validation_passed: false });
    const banner = await screen.findByTestId("llm-fallback-banner");
    expect(banner).toHaveTextContent("LLM unavailable, showing Offline rules");
    expect(banner).toHaveTextContent("provider raised ConnectError");
    expect(within(screen.getByTestId("diagnosis-card")).getByText("Human review requested")).toBeInTheDocument();
  });

  it("says so when the model's output was rejected", async () => {
    setup({ provider: "offline", schema_valid: false, fallback_reason: "recommended_action: not in the catalogue" });
    expect(await screen.findByTestId("llm-fallback-banner")).toHaveTextContent("LLM output rejected");
    expect(screen.getByText("Schema invalid")).toBeInTheDocument();
  });

  it("has empty states for a diagnosis stored without context", async () => {
    setup({ retrieved_context: null, evidence_items: [] });
    expect(await screen.findByText("No retrieved context is stored with this diagnosis.")).toBeInTheDocument();
    expect(screen.getByText("No numbered evidence is stored with this diagnosis.")).toBeInTheDocument();
  });

  it("shows that the reasoner is working while the model thinks", async () => {
    setup({}, "diagnosing");
    const pending = await screen.findByTestId("diagnosis-pending");
    expect(pending).toHaveTextContent("Reasoner is working");
    expect(within(pending).queryByRole("button")).toBeNull();
  });
});

describe("Validation page reasoner benchmark", () => {
  const set = (cause: number, n: number) => ({ n, diagnosed: n, cause_correct: cause, fault_type_correct: cause, evidence_relevant: n, action_correct: cause, catalogue_valid_actions: n, schema_valid: n - 1, model_replies: n, fallbacks: 1, permitted: 2, wrong_and_permitted: 0, latency_median_s: 14.2, latency_p95_s: 20 });
  const variant = (id: string, label: string, cause: number) => ({ id, label, all: set(cause, 40), simulated: set(cause - 5, 30), lab: set(5, 10) });
  const report = { generated_at: "2026-12-03T00:00:00+00:00", model: "ollama/m", budget_s: 60, machine: "x", variants: [variant("offline", "Offline rules", 36), variant("llm_full", "LLM, full evidence", 30), variant("no_graphrag", "LLM without GraphRAG", 28)] };

  it("shows each reasoner from the stored results, rules and model side by side", () => {
    render(<><ReasonerTable report={report} offlineMs={10} /><ReasonerAblation report={report} /></>);
    const table = screen.getByTestId("reasoner-table");
    expect(within(table).getByRole("row", { name: /^Offline rules 0\.90/ })).toHaveTextContent("n/a");
    expect(within(table).getByRole("row", { name: /^LLM, full evidence 0\.75/ })).toHaveTextContent("14.2 s");
    expect(within(screen.getByTestId("ablation-llm")).getByRole("row", { name: /^LLM without GraphRAG 28\/40 -2/ })).toBeInTheDocument();
  });
});
