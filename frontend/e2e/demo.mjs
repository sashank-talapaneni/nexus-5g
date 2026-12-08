// Playwright test (Stage 7b): the whole demo story from docs/design/INTEGRATION_MAP.md in one run.
//   Data sources -> Dashboard (inject UPF congestion, Demo A) -> Topology -> Diagnosis -> Intelligence ->
//   Validation and audit; then Demo B (shared router fault, escalated), both answered by the real local model;
//   then Demo C: the model is stopped and Demos A and B run again on the labelled offline fallback.
// Needs Ollama running with OLLAMA_MODEL pulled (scripts/ollama.ps1). The backend reaches it through a proxy in
// this script, so "stopping the model" never touches the user's own Ollama server.
// Asserts: exactly six routes; the incident bar and its source label on every page; every Stage 7b element on
// the page and tab the map names and nowhere else; existing elements still present; no horizontal overflow at
// 1280 and 1440; no console errors; source and reasoner labels. Screenshots of every page and tab touched.
// Usage: npm run e2e:demo   (PowerShell, from frontend/)
import { chromium } from "playwright";
import { createServer, request } from "node:http";
import { join } from "node:path";
import { mkdirSync } from "node:fs";
import assert from "node:assert/strict";
import { createHarness, shots } from "./harness.mjs";

mkdirSync(shots, { recursive: true });
const MODEL = process.env.OLLAMA_MODEL ?? "qwen2.5:3b";
const LLM_LABEL = `LLM: ollama/${MODEL}`;
const PROXY_PORT = 11555;
const proxy = createServer((req, res) => {
  const up = request({ host: "127.0.0.1", port: 11434, path: req.url, method: req.method, headers: req.headers }, (r) => {
    res.writeHead(r.statusCode, r.headers);
    r.pipe(res);
  });
  up.on("error", () => res.destroy());
  req.pipe(up);
});
const stopModel = () => {
  proxy.closeAllConnections();
  proxy.close();
};
const h = createHarness({
  apiPort: 8016,
  webPort: 5188,
  speed: "10",
  extraEnv: { LLM_PROVIDER: "auto", OLLAMA_URL: `http://127.0.0.1:${PROXY_PORT}`, OLLAMA_MODEL: MODEL },
});
const LLM_WAIT = 150000;

const ROUTES = [
  ["Dashboard", "/"],
  ["Topology and twin", "/topology"],
  ["Diagnosis", "/diagnosis"],
  ["Intelligence", "/intelligence"],
  ["Data sources", "/sources"],
  ["Validation and audit", "/audit"],
];
// Stage 7b elements and where the map puts them (page + tab). Nothing else may show them.
const NEW_ELEMENTS = {
  "targets-table": ["/audit", "Offline benchmarks"],
  "diagnosis-benchmark": ["/audit", "Offline benchmarks"],
  "forecast-benchmark": ["/audit", "Offline benchmarks"],
  "safety-benchmark": ["/audit", "Offline benchmarks"],
  "number-sources": ["/audit", "Offline benchmarks"],
  "ablation-scorer": ["/audit", "Ablations"],
  "ablation-topology": ["/audit", "Ablations"],
  "ablation-retrieval": ["/audit", "Ablations"],
  "ablation-gate": ["/audit", "Ablations"],
  "performance-table": ["/audit", "Live monitoring"],
  "coverage-card": ["/audit", "Live monitoring"],
  "audit-table": ["/audit", "Incident audit"],
  // Stage 8
  "target-notes": ["/audit", "Offline benchmarks"],
  // Stage 10
  "ablation-llm": ["/audit", "Ablations"],
  "causal-graph-card": ["/intelligence", "Causal evidence"],
  "causal-edges": ["/intelligence", "Causal evidence"],
  "retrieved-context": ["/diagnosis", null],
  "evidence-table": ["/diagnosis", null],
  "llm-fallback": ["/diagnosis", null],
  "reasoner-chain": ["/diagnosis", null],
  // Stage 9
  "fault-injection": ["/", null],
  "fault-plan": ["/", null],
  "source-cards": ["/sources", null],
  "lab-status": ["/sources", null],
  "availability": ["/sources", null],
  "observatory": ["/sources", null],
  "source-health": ["/sources", null],
  "llm-card": ["/sources", null],
  "coverage-by-set": ["nowhere: removed from the Uncertainty tab (T107)", null],
  "real-vs-injected": ["nowhere: only the live lab with a ground truth", null],
};
const PAGES = [
  // [route, tab or null, label for screenshots, selectors of elements that exist today and must stay]
  ["/", null, "dashboard", ['[data-testid="hero-title"]', '[data-testid="alerts-table"]', '[data-testid="telemetry-chart"]', 'text=Fault injection', 'text=nodes reporting']],
  ["/topology", null, "topology", ['text=Network twin · 12 nodes']],
  ["/diagnosis", null, "diagnosis", ['[data-testid="root-cause"]', '[data-testid="safety-gate"]', '[data-testid="evidence"]', '[data-testid="similar"]']],
  ["/intelligence", "Uncertainty", "intelligence-uncertainty", []],
  ["/intelligence", "Causal evidence", "intelligence-causal", []],
  ["/intelligence", "Forecast", "intelligence-forecast", []],
  ["/intelligence", "Provenance", "intelligence-provenance", []],
  ["/sources", null, "sources", ['text=Metric availability']],
  ["/audit", "Offline benchmarks", "audit-offline", []],
  ["/audit", "Ablations", "audit-ablations", []],
  ["/audit", "Live monitoring", "audit-live", ['[data-testid="live-monitoring"]']],
  ["/audit", "Incident audit", "audit-incident", ['text=Incident history and decisions']],
];

let failed = false;
const errors = [];
try {
  const tags = await fetch("http://127.0.0.1:11434/api/tags").then((r) => r.json()).catch(() => null);
  assert.ok(tags?.models?.some((m) => m.name === MODEL), `Ollama with ${MODEL} must be running: scripts/ollama.ps1`);
  await new Promise((done) => proxy.listen(PROXY_PORT, "127.0.0.1", done));
  await h.startAll();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const nav = (name) => page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name, exact: true }).click();
  const inject = async (type, node) => {
    await page.getByLabel("Fault type").selectOption(type);
    await page.getByLabel("Node", { exact: true }).selectOption(node);
    await page.getByLabel("Duration").selectOption("600");
    await page.getByRole("button", { name: "Inject fault" }).click();
    await page.getByText(`Injected ${type} on ${node}.`).waitFor();
  };
  const settle = async () => {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(500);
  };

  // ---- exactly six routes, in order, nothing floating ----
  await page.goto(`${h.WEB}/sources`, { waitUntil: "domcontentloaded" });
  const links = page.getByRole("navigation", { name: "Sections" }).getByRole("link");
  assert.deepEqual(await links.allInnerTexts(), ROUTES.map((r) => r[0]), "exactly six sections");
  const hrefs = (await links.evaluateAll((els) => els.map((e) => new URL(e.href).pathname)));
  assert.deepEqual(hrefs, ROUTES.map((r) => r[1]), "exactly six routes");
  await page.getByText("Metric availability").first().waitFor();
  await page.getByLabel("Data source").getByText(/Simulation data/).waitFor({ timeout: 20000 });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 1 }).catch(() => {});

  // ---- Demo A: Data sources -> Dashboard (inject) -> bar follows -> Topology -> Diagnosis -> Intelligence -> Audit ----
  await nav("Dashboard");
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 60000 });
  await page.waitForTimeout(2500);
  assert.equal(await page.getByTestId("incident-bar").count(), 0, "healthy: no incident bar");
  await inject("congestion", "upf_1");
  const bar = page.getByTestId("incident-bar");
  await bar.waitFor({ timeout: 30000 });
  await page.getByTestId("incident-progress").getByText(/Action simulated|Escalated/).waitFor({ timeout: LLM_WAIT });
  assert.match(await bar.innerText(), /INC-001/);

  const checkPage = async (route, tab, label, mustHave, incident, sourceLabel = "Simulation data", shot = `stage7b-${label}`) => {
    await page.goto(`${h.WEB}${route}?incident=${incident}`, { waitUntil: "domcontentloaded" });
    if (tab) {
      await page.getByRole("tab", { name: tab, exact: true }).click();
    }
    // the shared state: header label and incident bar persist and keep the source label
    await page.getByTestId("incident-bar").waitFor({ timeout: 20000 });
    await page.getByLabel("Data source").getByText(new RegExp(sourceLabel)).waitFor({ timeout: 20000 });
    assert.match(await page.getByLabel("Data source").innerText(), new RegExp(sourceLabel), `${label}: source pill`);
    assert.match(await page.getByTestId("incident-bar").innerText(), new RegExp(`${incident}[\\s\\S]*${sourceLabel}`), `${label}: incident bar and its source label`);
    for (const sel of mustHave) await page.locator(sel).first().waitFor({ timeout: 20000 });
    if (route === "/audit" && tab === "Offline benchmarks") await page.getByTestId("targets-table").waitFor();
    if (route === "/audit" && tab === "Ablations") await page.getByTestId("ablation-scorer").waitFor();
    if (route === "/audit" && tab === "Live monitoring") await page.getByTestId("performance-table").waitFor();
    if (route === "/audit" && tab === "Incident audit") await page.getByTestId("audit-table").waitFor();
    if (route === "/") await page.getByTestId("fault-plan").waitFor();
    if (route === "/sources") for (const id of ["lab-status", "availability", "observatory", "source-health"]) await page.getByTestId(id).waitFor({ timeout: 40000 });
    if (route === "/intelligence" && tab === "Uncertainty") await page.getByTestId("uncertainty").waitFor();
    await settle();
    // each new element appears on its page and tab and nowhere else
    for (const [id, [where, whereTab]] of Object.entries(NEW_ELEMENTS)) {
      const n = await page.getByTestId(id).count();
      const should = route === where && tab === whereTab;
      assert.equal(n > 0, should, `${id} ${should ? "must be" : "must not be"} on ${route}${tab ? ` / ${tab}` : ""} (found ${n})`);
    }
    assert.equal(await page.getByRole("navigation", { name: "Sections" }).getByRole("link").count(), 6);
    await page.screenshot({ path: join(shots, `${shot}.png`), fullPage: true });
  };

  // walk the story in order for Demo A
  for (const [route, tab, label, must] of PAGES) {
    await checkPage(route, tab, label, must, "INC-001");
  }
  // Diagnosis and audit carry the reasoner label and the simulated outcome
  await page.goto(`${h.WEB}/diagnosis?incident=INC-001`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("diagnosis-page").waitFor();
  // A model's answer varies: the gate takes the stricter of its risk claim and the catalogue's, and a wrong
  // answer fails validation. So either outcome is accepted here, checked against the screen and printed.
  const decisionA = await page.getByTestId("diagnosis-page").getAttribute("data-decision");
  assert.ok(["permitted", "escalated"].includes(decisionA));
  const failedA = await page.locator('tr[data-check][data-passed="false"]').evaluateAll((rows) => rows.map((r) => r.dataset.check));
  assert.equal(failedA.length > 0, decisionA === "escalated", "escalated exactly when a check fails");
  const card = page.getByTestId("diagnosis-card");
  await card.getByText(LLM_LABEL).waitFor();
  await card.getByText("Schema valid").waitFor();
  assert.equal(await page.getByTestId("llm-fallback-banner").count(), 0);
  assert.ok((await page.getByTestId("evidence-table").locator('tr[data-evidence]').count()) >= 5);
  assert.ok((await page.locator("[data-incident-node]").count()) >= 3, "retrieved incidents in the graph");
  assert.ok((await page.locator("[data-neighbour]").count()) >= 1, "topology neighbours in the graph");
  if (decisionA === "permitted") await page.getByTestId("outcome").getByText("Simulated, not a real change").waitFor();
  else assert.equal(await page.getByTestId("outcome").count(), 0, "nothing simulated when escalated");
  await page.goto(`${h.WEB}/audit?incident=INC-001`, { waitUntil: "domcontentloaded" });
  await page.getByRole("tab", { name: "Incident audit" }).click();
  const rowA = page.getByTestId("audit-table").locator('tr[data-incident="INC-001"]:not([data-decision="provisional"])');
  await rowA.getByText(decisionA === "permitted" ? "Permitted" : "Escalated", { exact: true }).waitFor();
  await rowA.getByText(LLM_LABEL).waitFor();
  await rowA.getByText("Simulation", { exact: true }).waitFor();
  await page.goto(`${h.WEB}/sources?incident=INC-001`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("llm-card").getByText(LLM_LABEL).waitFor();
  const allA = (await h.json("/api/audit/decisions?incident=INC-001")).decisions;
  assert.deepEqual(allA.map((d) => d.stage).sort(), ["confirmed", "provisional"]);
  const decA = allA.filter((d) => d.stage !== "provisional");
  assert.equal(decA[0].decision, decisionA);
  if (decisionA === "permitted") assert.equal(decA[0].simulation?.simulated, true);

  // ---- Demo B: shared router fault -> escalated, failing check named, audit entry ----
  await nav("Dashboard");
  await page.getByRole("button", { name: "Clear faults" }).click();
  await page.getByTestId("incident-bar").getByText("Resolved").waitFor({ timeout: 30000 });
  await inject("congestion", "router_1");
  await page.waitForFunction(() => document.querySelector('[data-testid="incident-bar"]')?.textContent?.includes("INC-002"), undefined, { timeout: 30000 });
  await page.getByTestId("incident-progress").getByText("Escalated to human review").waitFor({ timeout: LLM_WAIT });
  await nav("Diagnosis");
  await page.getByTestId("escalation-reason").waitFor();
  await page.getByTestId("diagnosis-card").getByText(LLM_LABEL).waitFor();
  assert.match(await page.getByTestId("escalation-reason").innerText(), /Blast radius 9 exceeds 4/);
  assert.equal(await page.getByTestId("outcome").count(), 0);
  await settle();
  await page.screenshot({ path: join(shots, "stage7b-demo-b-diagnosis.png"), fullPage: true });
  await checkPage("/audit", "Incident audit", "audit-incident-demo-b", [], "INC-002");
  const rowB = page.getByTestId("audit-table").locator('tr[data-incident="INC-002"]:not([data-decision="provisional"])');
  await rowB.getByText("Escalated", { exact: true }).waitFor();
  assert.match(await rowB.innerText(), /Blast radius 9 exceeds 4/);
  assert.equal((await h.json("/api/audit/decisions")).decisions.filter((d) => d.stage !== "provisional").length, 2);

  // ---- Demo C: the model is stopped. Demos A and B again: labelled offline fallback, a person is asked ----
  stopModel();
  for (const [id, node, prior] of [["INC-003", "upf_1", "INC-002"], ["INC-004", "router_1", "INC-003"]]) {
    await nav("Dashboard");
    await page.getByRole("button", { name: "Clear faults" }).click();
    await page.waitForFunction(async ([api, inc]) => ["resolved", "closed"].includes((await (await fetch(`${api}/api/incidents/${inc}`)).json()).status), [h.API, prior], { timeout: 60000 });
    await page.waitForTimeout(3000);
    await inject("congestion", node);
    await page.waitForFunction((inc) => document.querySelector('[data-testid="incident-bar"]')?.textContent?.includes(inc), id, { timeout: 30000 });
    await page.getByTestId("incident-progress").getByText("Escalated to human review").waitFor({ timeout: LLM_WAIT });
    await page.goto(`${h.WEB}/diagnosis?incident=${id}`, { waitUntil: "domcontentloaded" });
    await page.getByTestId("diagnosis-card").getByText("Offline rules", { exact: true }).first().waitFor();
    await page.getByTestId("llm-fallback-banner").getByText("LLM unavailable, showing Offline rules").waitFor();
    assert.equal(await page.getByTestId("diagnosis-card").getByText("LLM:").count(), 0, "no LLM label on a fallback");
    assert.equal(await page.getByTestId("outcome").count(), 0, "nothing simulated on a fallback");
    if (node === "router_1") assert.equal(await page.locator('tr[data-check="Blast radius"]').getAttribute("data-passed"), "false");
    await settle();
    await page.screenshot({ path: join(shots, `stage10-demo-c-${node}.png`), fullPage: true });
    await page.goto(`${h.WEB}/audit?incident=${id}`, { waitUntil: "domcontentloaded" });
    await page.getByRole("tab", { name: "Incident audit" }).click();
    await page.getByTestId("audit-table").locator(`tr[data-incident="${id}"]:not([data-decision="provisional"])`).first().getByText("Offline rules").waitFor();
  }
  // an earlier model answer keeps its own label
  await page.goto(`${h.WEB}/diagnosis?incident=INC-001`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("diagnosis-card").getByText(LLM_LABEL).waitFor();
  // the recorded replay loops in seconds, faster than a CPU model answers, so it runs on the offline rules
  const chosen = await fetch(`${h.API}/api/llm/select`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ provider: "offline" }) });
  assert.equal(chosen.status, 200);

  // ---- Demo A on the recorded real capture: the fallback for the live lab, never labelled live ----
  const REC = "Open5GS recorded session";
  await page.goto(`${h.WEB}/sources`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("use-open5gs_recorded").click();
  await page.getByLabel("Data source").getByText(REC).waitFor({ timeout: 30000 });
  let recorded;
  for (let i = 0; i < 120 && !recorded; i++) {
    await page.waitForTimeout(500);
    recorded = (await h.json("/api/incidents?limit=50")).incidents
      .filter((x) => x.source === "open5gs_recorded" && x.localisation?.ranked?.[0]?.node_id === "upf_1" && x.diagnosis)
      .at(-1);
  }
  assert.ok(recorded, "the recorded real UPF congestion raised, localised and diagnosed an incident on upf_1");
  assert.doesNotMatch((await h.json("/api/state")).source_label, /live/i);
  assert.equal(recorded.diagnosis.affected_node, "upf_1");
  for (const [route, tab, label, must] of PAGES) {
    await checkPage(route, tab, label, must, recorded.id, REC, `stage9-recorded-${label}`);
  }
  await page.goto(`${h.WEB}/?incident=${recorded.id}`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("acting-on").getByText(/Open5GS recorded session/).waitFor({ timeout: 20000 });
  assert.equal(await page.getByRole("button", { name: "Inject fault" }).isDisabled(), true);
  await page.goto(`${h.WEB}/topology?incident=${recorded.id}&node=upf_1`, { waitUntil: "domcontentloaded" });
  await page.locator('[data-quality="derived"]').first().waitFor({ timeout: 20000 });
  assert.ok((await page.locator("[data-quality]").count()) >= 6, "a quality chip beside every metric");
  await page.goto(`${h.WEB}/audit?incident=${recorded.id}`, { waitUntil: "domcontentloaded" });
  await page.getByRole("tab", { name: "Incident audit" }).click();
  await page.getByTestId("audit-table").locator(`tr[data-incident="${recorded.id}"]`).getByText(/Open5GS recorded/).first().waitFor();

  // ---- existing elements stay, no horizontal overflow at 1280 and 1440, no stacked or floating panels ----
  for (const width of [1280, 1440]) {
    await page.setViewportSize({ width, height: 1300 });
    for (const [route, tab, label, must] of PAGES) {
      await page.goto(`${h.WEB}${route}?incident=INC-001`, { waitUntil: "domcontentloaded" });
      if (tab) await page.getByRole("tab", { name: tab, exact: true }).click();
      await page.getByTestId("incident-bar").waitFor({ timeout: 20000 });
      for (const sel of must) await page.locator(sel).first().waitFor({ timeout: 20000 });
      await settle();
      const over = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
      assert.ok(over <= 0, `${label} at ${width}px overflows horizontally by ${over}px`);
      const floating = await page.evaluate(() =>
        [...document.querySelectorAll("body *")]
          .filter((e) => ["fixed", "sticky"].includes(getComputedStyle(e).position) && !e.closest("header,nav,[data-testid=incident-bar],thead") && !e.matches(".blobs, th"))
          .map((e) => `${e.tagName.toLowerCase()}.${String(e.className).slice(0, 40)}`),
      );
      assert.deepEqual(floating, [], `${label} at ${width}px has floating elements`);
    }
  }

  assert.deepEqual(
    errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION|status of 4\d\d/.test(e)),
    [],
    "browser console errors",
  );
  console.log(`PASS: demo story ran end to end (Demo A ${decisionA}${failedA.length ? ` on ${failedA.join(", ")}` : " and simulated"}, Demo B escalated on blast radius, both with ${LLM_LABEL}; Demo C both repeated on the labelled offline fallback; Demo A repeated on the recorded real capture); 6 routes; ${PAGES.length} page/tab views checked at 1280 and 1440 with no overflow; screenshots stage7b-*.png`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  stopModel();
  h.stopAll();
}
process.exit(failed ? 1 : 0);
