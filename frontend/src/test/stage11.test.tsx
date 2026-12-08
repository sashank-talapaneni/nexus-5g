import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { Explanation, Forecast } from "../api/types";
import { InfoTip } from "../components/InfoTip";
import { GLOSSARY, KEY_FOR, TERM_KEYS, type TermKey } from "../explain/glossary";
import {
  causalParents,
  explainAttention,
  explainBreach,
  explainCheck,
  explainConfidence,
  explainDecision,
  explainDiagnosis,
  explainForecast,
  explainInterval,
  explainRisk,
  explainShap,
  type Live,
} from "../explain/live";
import { forecast001, incident000, incident001 } from "../mocks";
import { useUi } from "../store/ui";
import { llmOf, routes } from "./fakes";

// ---------------------------------------------------------------- glossary
const REQUIRED: TermKey[] = [
  "latency_ms", "packet_loss", "throughput_mbps", "cpu", "memory", "prb_utilization",
  "fault_congestion", "fault_cpu_overload", "fault_vnf_degradation", "fault_packet_loss", "fault_latency_spike",
  "severity", "temporal_gru", "mlp_checkpoint", "heuristic_fallback", "confidence", "conformal_interval", "coverage",
  "time_to_breach", "forecast", "sla", "blast_radius", "downtime", "risk", "safety_gate",
  "check_confidence", "check_risk_class", "check_blast_radius", "check_downtime", "check_uncertainty", "check_action_valid",
  "action_scale_capacity", "action_reroute_slice", "action_alternate_path", "action_migrate_workload", "action_low_latency_route",
  "escalated", "permitted", "simulated", "causal_graph", "graphrag", "shap", "attention",
  "source_simulation", "source_open5gs_live", "source_open5gs_recorded", "source_upload", "metric_quality",
  "audit_entry", "provisional", "confirmed", "precision", "recall", "threshold_baseline",
];

describe("glossary", () => {
  it("covers every required term with four non-empty fields", () => {
    for (const k of REQUIRED) expect(GLOSSARY[k], k).toBeDefined();
    for (const k of TERM_KEYS) {
      const t = GLOSSARY[k];
      for (const f of ["title", "def", "why", "here"] as const) expect(t[f].trim().length, `${k}.${f}`).toBeGreaterThan(8 * Number(f !== "title"));
    }
  });

  it("has no duplicate keys or titles, and every value mapping resolves", () => {
    expect(new Set(TERM_KEYS).size).toBe(TERM_KEYS.length);
    const titles = TERM_KEYS.map((k) => GLOSSARY[k].title.toLowerCase());
    expect(new Set(titles).size).toBe(titles.length);
    for (const v of Object.values(KEY_FOR)) expect(GLOSSARY[v], v).toBeDefined();
  });

  it("every term used by an InfoTip in the source resolves", async () => {
    // node:fs through a variable: the frontend has no Node typings, and this test runs under Node anyway
    const mod = "node:fs";
    const { readFileSync, readdirSync } = (await import(/* @vite-ignore */ mod)) as {
      readFileSync: (p: string, e: string) => string;
      readdirSync: (p: string) => string[];
    };
    const files = ["src/pages", "src/components"].flatMap((d) => readdirSync(d).filter((f) => f.endsWith(".tsx")).map((f) => readFileSync(`${d}/${f}`, "utf8")));
    const used = new Set<string>();
    for (const src of files) for (const m of src.matchAll(/<InfoTip term="([a-z0-9_]+)"/g)) used.add(m[1]);
    expect(used.size).toBeGreaterThan(30);
    for (const k of used) expect(GLOSSARY[k as TermKey], k).toBeDefined();
  });

  it("never claims prediction of future faults or causal proof", () => {
    for (const k of TERM_KEYS) {
      const all = Object.values(GLOSSARY[k]).join(" ").toLowerCase();
      expect(all, k).not.toMatch(/\bwill (fail|happen)\b|\bguaranteed\b|\bproves?\b/);
    }
  });
});

// ---------------------------------------------------------------- live templates
const keepsNumbers = (l: Live | null) => {
  expect(l).not.toBeNull();
  for (const n of l!.numbers) expect(l!.text, n).toContain(n);
};

const explanation = {
  incident_id: "INC-001",
  node_id: "upf_1",
  generated_at: "2026-12-02T14:00:54Z",
  live: true,
  evidence_source: "live",
  source: "simulation",
  aux_model: {
    model: "random_forest",
    label: "Explains the auxiliary forest, not the GRU",
    score: 0.91,
    top_features: [
      { feature: "prb_utilization:z_last", value: 4.1, shap: 0.214 },
      { feature: "latency_ms:z_last", value: 3.2, shap: 0.121 },
      { feature: "cpu:z_last", value: 0.2, shap: -0.012 },
      { feature: "memory:z_last", value: 0.1, shap: 0.004 },
    ],
  },
  attention: { disclaimer: "Not a full explanation", steps: Array.from({ length: 12 }, (_, i) => ({ timestamp: `2026-12-02T14:00:${String(i * 5).padStart(2, "0")}Z`, weight: i === 10 ? 0.4 : 0.05 })) },
  relevant_edges: [{ cause_metric: "prb_utilization", effect_metric: "latency_ms", strength: 0.8 }],
  abnormal_metrics: [{ metric: "latency_ms", baseline: 10, current: 40, change_pct: 300, z: 6.1 }],
} as unknown as Explanation;

describe("live templates", () => {
  it("names the failing check with its numbers (Demo B: blast radius 6 vs 4)", () => {
    const g = incident000.safety_result!;
    const blast = explainCheck(g.checks.find((c) => c.name === "Blast radius")!);
    expect(blast.text).toMatch(/fails: value 6, limit ≤ 4/);
    expect(blast.text).toMatch(/touch 6 components, more than the limit of 4/);
    keepsNumbers(blast);
    const d = explainDecision(g);
    expect(d.text).toMatch(/Escalated .* one check failed: Blast radius \(value 6, limit ≤ 4\)/);
    expect(d.text).toContain("migrate_workload is not simulated");
    keepsNumbers(d);
  });

  it("explains a permitted decision and each passing check", () => {
    const g = incident001.safety_result!;
    const d = explainDecision(g);
    expect(d.text).toContain(`All ${g.checks.length} safety checks passed`);
    for (const c of g.checks) {
      const l = explainCheck(c);
      expect(l.text).toContain(`${c.name} passes`);
      keepsNumbers(l);
    }
  });

  it("compares the interval width with 0.30 and confidence with 0.70", () => {
    const iv = explainInterval(incident001.prediction)!; // 0.84 to 0.96
    expect(iv.text).toContain("from 0.84 to 0.96, so its width is 0.12");
    expect(iv.text).toContain("within the 0.30 limit");
    keepsNumbers(iv);
    const wide = explainInterval({ ...incident001.prediction!, interval: { lower: 0.4, upper: 0.9, target_coverage: 0.9 } })!;
    expect(wide.text).toContain("wider than the 0.30 limit");
    expect(explainInterval({ ...incident001.prediction!, interval: null })).toBeNull();
    const c = explainConfidence({ confidence: 0.62 });
    expect(c.text).toContain("0.62");
    expect(c.text).toContain("below the 0.70 minimum");
    keepsNumbers(c);
    keepsNumbers(explainRisk(0.93, "upf_1", "temporal_gru"));
    expect(explainRisk(null, "upf_1")).toBeNull();
  });

  it("builds the diagnosis explanation from SHAP, attention and causal parents", () => {
    const d = {
      ...incident001.diagnosis!,
      evidence_items: [{ id: "E3", kind: "causal", text: "Learned edge PRB utilization -> Latency (0.62): plausible, not proven causal", used: "yes" }],
      abnormal_metrics: [{ metric: "prb_utilization", baseline: 0.2, current: 0.9, change_pct: 350, z: 7.4 }],
    } as typeof incident001.diagnosis & object;
    const l = explainDiagnosis(incident001, d, explanation);
    expect(l.text).toContain("upf_1");
    expect(l.text).toContain("PRB utilisation up 7.4 standard deviations");
    expect(l.text).toContain("prb_utilization:z_last (+0.214)");
    expect(l.text).toContain("attention peaks at step 11 of 12");
    expect(l.text).toContain("PRB utilization → Latency");
    expect(l.text).toContain("not proven causal");
    keepsNumbers(l);
    // no learned edge in the evidence: fall back to the explanation's edges into abnormal metrics
    expect(causalParents({ ...d, evidence_items: [] }, explanation)).toEqual(["PRB utilisation → latency"]);
    keepsNumbers(explainShap(explanation));
    keepsNumbers(explainAttention(explanation));
  });

  it("explains the forecast and time to breach without claiming a fault will happen", () => {
    const f = explainForecast(forecast001);
    expect(f.text).toContain(forecast001.node_id);
    expect(f.text).toContain("does not predict");
    keepsNumbers(f);
    const soon = explainBreach({ metric: "latency_ms", limit: 50, time_to_breach_s: 132.4, breached_now: false, current_value: null, slope_per_min: null });
    expect(soon.text).toBe("If the recent trend continues, latency crosses its SLA limit of 50.0 ms in about 132 s. This is an estimate from the trend, not a prediction of a fault.");
    expect(explainBreach({ metric: "packet_loss", limit: 0.02, breached_now: true, time_to_breach_s: 0, current_value: null, slope_per_min: null }).text).toContain("already beyond its SLA limit of 2.0%");
    const beyond = explainBreach({ metric: "packet_loss", limit: 0.02, breached_now: true, time_to_breach_s: null, current_value: 0.04, slope_per_min: 0 });
    expect(beyond.text).toBe("packet loss is 4.0% now, already beyond its SLA limit of 2.0%.");
    keepsNumbers(beyond);
    expect(explainBreach({ metric: "cpu", limit: 0.9, time_to_breach_s: null, breached_now: false, current_value: null, slope_per_min: null }).text).toContain("stays inside");
    expect(explainForecast({ ...forecast001, available: false, unavailable_reason: "irregular samples" } as Forecast).text).toContain("irregular samples");
  });
});

// ---------------------------------------------------------------- InfoTip behaviour
function tip(node: React.ReactNode) {
  return render(<QueryClientProvider client={new QueryClient()}><div>{node}<button>elsewhere</button></div></QueryClientProvider>);
}
function network(llmSelected: string, rephrase?: (body: { text: string }) => unknown) {
  const base = routes();
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    const path = String(url).replace(/^https?:\/\/[^/]+/, "");
    let body: unknown;
    if (path.startsWith("/api/llm")) body = { ...llmOf(llmSelected), available: true };
    else if (path.startsWith("/api/explain/rephrase")) body = rephrase ? await rephrase(JSON.parse(String(init?.body))) : { detail: "x" };
    else body = base(String(url));
    return body instanceof Response ? body : new Response(JSON.stringify(body), { status: 200 });
  }));
}
const live: Live = { text: "Blast radius fails: value 6, limit ≤ 4.", numbers: ["6", "≤ 4"] };

describe("InfoTip", () => {
  beforeEach(() => network("offline"));

  it("opens on click with the glossary entry and closes on Escape, returning focus", async () => {
    tip(<InfoTip term="blast_radius" />);
    const btn = screen.getByRole("button", { name: "Explain Blast radius" });
    expect(btn).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(btn);
    const pop = screen.getByRole("dialog", { name: "Blast radius" });
    expect(pop).toHaveTextContent(GLOSSARY.blast_radius.def);
    expect(pop).toHaveTextContent("Why it matters here");
    expect(pop).toHaveTextContent("In this project");
    expect(btn).toHaveAttribute("aria-expanded", "true");
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(btn).toHaveFocus();
  });

  it("opens with Enter from the keyboard and closes on an outside click", async () => {
    tip(<InfoTip term="shap" />);
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Explain SHAP" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(screen.getByRole("dialog", { name: "SHAP" })).toBeInTheDocument();
    fireEvent.mouseDown(screen.getByRole("button", { name: "elsewhere" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps only one popover open at a time", async () => {
    tip(<><InfoTip term="recall" /><InfoTip term="precision" /></>);
    await userEvent.click(screen.getByRole("button", { name: "Explain Recall" }));
    await userEvent.click(screen.getByRole("button", { name: "Explain Precision" }));
    expect(screen.getAllByRole("dialog")).toHaveLength(1);
    expect(screen.getByRole("dialog")).toHaveAccessibleName("Precision");
  });

  it("does not add text to the label it sits next to", () => {
    render(<QueryClientProvider client={new QueryClient()}><span data-testid="h">Safety gate<InfoTip term="safety_gate" /></span></QueryClientProvider>);
    expect(screen.getByTestId("h").textContent).toBe("Safety gate");
  });

  it("shows the live value with a template label and no rephrase button under Offline rules", async () => {
    tip(<InfoTip term="check_blast_radius" live={live} />);
    await userEvent.click(screen.getByRole("button", { name: /^Explain/ }));
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent(live.text);
    expect(screen.getByText("template")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 30));
    expect(screen.queryByTestId("ip-rephrase")).toBeNull();
  });

  it("rephrases only on request with the local model, labelled", async () => {
    const calls: string[] = [];
    network("ollama", (b) => {
      calls.push(b.text);
      return { text: "It would reach 6 parts but only ≤ 4 are allowed.", rephrased: true, label: "local model: ollama/m" };
    });
    tip(<InfoTip term="check_blast_radius" live={live} />);
    await userEvent.click(screen.getByRole("button", { name: /^Explain/ }));
    const btn = await screen.findByTestId("ip-rephrase");
    expect(calls).toEqual([]); // never automatic
    await userEvent.click(btn);
    await waitFor(() => expect(screen.getByTestId("ip-live-text")).toHaveTextContent("It would reach 6 parts"));
    expect(screen.getByText("local model")).toBeInTheDocument();
    expect(calls).toEqual([live.text]);
  });

  it("keeps the template and shows the labelled fallback when the model fails", async () => {
    network("ollama", () => ({ text: live.text, rephrased: false, label: "template", reason: "The local model timed out after 90 s." }));
    tip(<InfoTip term="check_blast_radius" live={live} />);
    await userEvent.click(screen.getByRole("button", { name: /^Explain/ }));
    await userEvent.click(await screen.findByTestId("ip-rephrase"));
    const fb = await screen.findByTestId("ip-fallback");
    expect(fb).toHaveTextContent("Local model text not used, showing template text. The local model timed out after 90 s.");
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent(live.text);
    expect(screen.queryByText("local model")).toBeNull();
  });

  it("freezes on the template sent, so a rephrase never sits next to newer numbers (T102)", async () => {
    const sent: string[] = [];
    let answer: (v: unknown) => void = () => {};
    network("ollama", (b) => {
      sent.push(b.text);
      return new Promise((r) => (answer = r)).then((v) => new Response(JSON.stringify(v)));
    });
    const qc = new QueryClient();
    const view = (l: Live) => <QueryClientProvider client={qc}><InfoTip term="check_blast_radius" live={l} /></QueryClientProvider>;
    const { rerender } = render(view(live));
    await userEvent.click(screen.getByRole("button", { name: /^Explain/ }));
    await userEvent.click(await screen.findByTestId("ip-rephrase"));
    // the value ticks while the model is answering
    const newer: Live = { text: "Blast radius fails: value 9, limit ≤ 4.", numbers: ["9", "≤ 4"] };
    rerender(view(newer));
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent(live.text);
    expect(screen.getByTestId("ip-stale")).toBeInTheDocument();
    await waitFor(() => expect(sent).toEqual([live.text]));
    answer({ text: "It would reach 6 parts but only ≤ 4 are allowed.", rephrased: true, label: "local model: ollama/m" });
    await waitFor(() => expect(screen.getByText("local model")).toBeInTheDocument());
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent("It would reach 6 parts");
    expect(screen.getByText("When you pressed Rephrase")).toBeInTheDocument();
  });
});

// ---------------------------------------------------------------- on the page
describe("explain icons on the Diagnosis page", () => {
  beforeEach(() => useUi.setState({ incidentId: null, selectedNode: "upf_1" }));

  it("explains the escalated decision and the failing check from the incident's own numbers", async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={["/diagnosis?incident=INC-000"]}>
          <App />
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const row = await screen.findByRole("row", { name: /Blast radius/ });
    await userEvent.click(within(row).getByRole("button", { name: "Explain Blast radius check" }));
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent("touch 6 components, more than the limit of 4");
    await userEvent.keyboard("{Escape}");
    await userEvent.click(within(screen.getByTestId("gate-decision")).getByRole("button", { name: "Explain Escalated" }));
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent("Blast radius (value 6, limit ≤ 4)");
    await userEvent.keyboard("{Escape}");
    await userEvent.click(screen.getByRole("button", { name: "Explain Conformal interval" }));
    expect(screen.getByTestId("ip-live-text")).toHaveTextContent("from 0.80 to 0.94, so its width is 0.14");
  });
});
