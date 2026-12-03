// Playwright walkthrough of Demo A on the REAL lab (Stage 9). Needs the lab up: scripts\lab\up.ps1.
//   Check lab -> warm up on live telemetry -> inject a real UPF congestion from the Dashboard ->
//   follow the incident across the six pages -> clear the fault. LAB_CYCLE=1 also stops and starts
//   the lab with the Data sources buttons.
// This one injects into the real lab, so it is not part of the automatic suites.
// Usage: npm run e2e:lab
import { chromium } from "playwright";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { createHarness, root, shots } from "./harness.mjs";

const AGENT = "http://127.0.0.1:9200";
const LIVE = "Open5GS live";
const h = createHarness({
  apiPort: 8019,
  webPort: 5191,
  speed: "1", // live data is polled in real time
  // start on the simulator so the observatory has a shadow to compare the real lab with
  extraEnv: { DATA_SOURCE: "simulation", LAB_AGENT_URL: AGENT, PROMETHEUS_URL: "http://127.0.0.1:9090" },
});
mkdirSync(shots, { recursive: true });
const clearFaults = () => fetch(`${AGENT}/faults/clear`, { method: "POST", headers: { "X-Nexus-Lab": "e2e" } }).catch(() => {});

let failed = false;
let injected = false;
const errors = [];
const result = { run_at: new Date().toISOString() };
try {
  await h.startAll();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const pill = page.getByLabel("Data source");
  const shot = async (name) => {
    await page.getByText("Live", { exact: true }).first().waitFor({ timeout: 40000 });
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(800);
    await page.screenshot({ path: join(shots, `stage9-live-${name}.png`), fullPage: true });
  };
  const labJob = async (button, timeout) => {
    await page.getByRole("button", { name: button, exact: true }).click();
    const job = page.getByTestId("lab-job");
    await job.getByText(new RegExp(`${button}: (finished|failed)`)).waitFor({ timeout });
    const text = await job.innerText();
    assert.match(text, new RegExp(`${button}: finished`), text);
    return text;
  };

  // ---- the lab is really up, and Check lab (from the app) agrees ----
  await page.goto(`${h.WEB}/sources`, { waitUntil: "domcontentloaded" });
  await page.locator('[data-testid="lab-status"][data-up="true"]').waitFor({ timeout: 120000 });
  await page.waitForTimeout(45000); // simulator frames for the observatory
  await page.getByTestId("use-open5gs_live").click();
  await pill.getByText(LIVE).waitFor({ timeout: 40000 });
  result.check_lab = await labJob("Check lab", 180000);
  await shot("sources-check");

  // ---- healthy baseline: the engine needs about two minutes of real telemetry ----
  await page.goto(`${h.WEB}/`, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 60000 });
  await page.waitForTimeout(170000);
  const before = (await h.json("/api/incidents?limit=50")).incidents.filter((i) => i.source === "open5gs_live");
  result.incidents_before_injection = before.map((i) => i.id);
  await shot("dashboard-healthy");

  // ---- inject a real fault from the Dashboard ----
  await page.getByTestId("acting-on").getByText(/Open5GS live lab/).waitFor();
  await page.getByLabel("Fault type").selectOption("congestion");
  await page.getByLabel("Node", { exact: true }).selectOption("upf_1");
  await page.getByLabel("Duration").selectOption("120");
  await page.getByLabel(/Severity/).fill("0.8");
  const t0 = Date.now();
  injected = true;
  await page.getByRole("button", { name: "Inject real fault" }).click();
  await page.getByTestId("ground-truth-id").getByText(/Ground truth saved as/).waitFor({ timeout: 40000 });

  let incident;
  for (let i = 0; i < 200 && !incident?.diagnosis; i++) {
    await page.waitForTimeout(1000);
    incident = (await h.json("/api/incidents?limit=50")).incidents
      .filter((x) => x.source === "open5gs_live" && !result.incidents_before_injection.includes(x.id))
      .at(-1);
  }
  assert.ok(incident, "the real congestion raised an incident");
  assert.ok(incident.diagnosis, "the incident was diagnosed");
  result.seconds_to_diagnosis = (Date.now() - t0) / 1000;
  const bar = page.getByTestId("incident-bar");
  await bar.waitFor({ timeout: 30000 });
  await page.getByTestId("incident-progress").getByText(/Action simulated|Escalated to human review/).waitFor({ timeout: 60000 });
  await page.getByTestId("real-vs-injected").waitFor({ timeout: 40000 });
  assert.match(await bar.innerText(), new RegExp(LIVE));
  result.incident = {
    id: incident.id,
    status: incident.status,
    ranked: incident.localisation?.ranked?.slice(0, 3).map((r) => r.node_id),
    cause: incident.diagnosis.root_cause,
    affected_node: incident.diagnosis.affected_node,
    action: incident.diagnosis.recommended_action,
  };
  await shot("dashboard-fault");
  const spill = await page.getByTestId("alerts-table").evaluate((t) => t.getBoundingClientRect().right - t.closest(".dense").getBoundingClientRect().right);
  assert.ok(spill <= 0, `the alerts table runs ${spill}px past its card`);

  // ---- follow it across the pages ----
  const visit = async (path, tab, name, wait) => {
    await page.goto(`${h.WEB}${path}`, { waitUntil: "domcontentloaded" });
    if (tab) await page.getByRole("tab", { name: tab, exact: true }).click();
    await bar.waitFor({ timeout: 30000 });
    await pill.getByText(LIVE).waitFor({ timeout: 30000 });
    if (wait) await page.locator(wait).first().waitFor({ timeout: 40000 });
    await shot(name);
  };
  const q = `?incident=${incident.id}`;
  await visit(`/topology${q}&node=upf_1`, null, "topology", "text=Network twin");
  await visit(`/diagnosis${q}`, null, "diagnosis", '[data-testid="safety-gate"]');
  result.decision = await page.getByTestId("diagnosis-page").getAttribute("data-decision");
  for (const [tab, name] of [["Uncertainty", "uncertainty"], ["Causal evidence", "causal"], ["Forecast", "forecast"], ["Provenance", "provenance"]]) {
    const ready = { uncertainty: "coverage-by-set", causal: "causal" }[name];
    await visit(`/intelligence${q}`, tab, `intelligence-${name}`, ready && `[data-testid="${ready}"]`);
  }
  await visit(`/sources${q}`, null, "sources-fault", '[data-testid="lab-slices"]');
  await visit(`/audit${q}`, "Incident audit", "audit", '[data-testid="audit-table"]');
  result.real_vs_injected = await h.json("/api/lab/real-vs-injected");

  await clearFaults();
  injected = false;

  if (process.env.LAB_CYCLE === "1") {
    await page.goto(`${h.WEB}/sources`, { waitUntil: "domcontentloaded" });
    await labJob("Stop lab", 300000);
    await page.locator('[data-testid="lab-status"][data-up="false"]').waitFor({ timeout: 60000 });
    await shot("sources-stopped");
    await labJob("Start lab", 900000);
    await page.locator('[data-testid="lab-status"][data-up="true"]').waitFor({ timeout: 180000 });
    result.lab_cycle = "stopped and started from the app";
    await shot("sources-restarted");
  }

  const real = errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION|status of 4\d\d/.test(e));
  assert.deepEqual(real, [], "browser console errors");
  writeFileSync(join(root, "docs", "evidence", "lab_live_demo_latest.json"), JSON.stringify(result, null, 2) + "\n");
  console.log("PASS", JSON.stringify(result, null, 2));
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
  console.error(JSON.stringify(result, null, 2));
} finally {
  if (injected) await clearFaults();
  h.stopAll();
}
process.exit(failed ? 1 : 0);
