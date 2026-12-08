// Playwright end-to-end test (Stage 1): inject a fault from the Dashboard and see telemetry change.
// Self-contained: starts its own backend (temp database, fast collector) and Vite dev server on
// spare ports, so it never touches your running dev servers. Usage: npm run e2e
import { chromium } from "playwright";
import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const shots = join(root, "docs", "design", "screenshots");
mkdirSync(shots, { recursive: true });

const API = "http://127.0.0.1:8011";
const WEB = "http://127.0.0.1:5183";
const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e-"));
const children = [];

function start(cmd, args, cwd, env) {
  const p = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, shell: true, stdio: "ignore" });
  children.push(p);
  return p;
}
function stop(p) {
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(p.pid), "/T", "/F"]);
  else p.kill();
}
function stopAll() {
  children.forEach(stop);
}
const backendEnv = {
  PORT: "8011",
  DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
  LLM_PROVIDER: "offline",
  COLLECTOR_SPEED: "10",
  FRONTEND_ORIGINS: JSON.stringify([WEB]),
};
const startBackend = () => start("uv", ["run", "python", "-m", "app.main"], join(root, "backend"), backendEnv);
async function waitFor(url, ms = 60000) {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) {
    try {
      if ((await fetch(url)).ok) return;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 500));
  }
  throw new Error(`timed out waiting for ${url}`);
}

const num = (s) => Number.parseFloat(s.replace(/[^0-9.]/g, ""));

let failed = false;
try {
  let backend = startBackend();
  start("npx", ["vite", "--host", "127.0.0.1", "--port", "5183", "--strictPort", "--bypass-lock"], join(root, "frontend"), {
    VITE_API_URL: API,
  });
  await waitFor(`${API}/api/health`);
  await waitFor(WEB);

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto(WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 30000 });
  assert.equal((await page.getByLabel("Data source").textContent()).trim(), "Simulation data");
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor();
  await page.evaluate(() => document.fonts.ready);

  const tile = () =>
    page.getByTestId("hero-tiles").locator(".tile").first().locator(".big").textContent().then(num);
  await page.waitForTimeout(3000); // let a few baseline frames arrive
  const before = await tile();
  assert.ok(before > 0 && before < 20, `baseline latency looks wrong: ${before}`);
  await page.screenshot({ path: join(shots, "stage1-dashboard-nominal.png") });

  // Inject a severe congestion fault on upf_1 from the panel.
  await page.getByLabel("Fault type").selectOption("congestion");
  await page.getByLabel("Node", { exact: true }).selectOption("upf_1");
  await page.getByLabel("Duration").selectOption("600");
  await page.getByRole("button", { name: "Inject fault" }).click();
  await page.getByText("Injected congestion on upf_1.").waitFor();
  await page.getByText("Injected fault running on upf_1").waitFor();

  // Telemetry changes: the latency tile (mean of nodes, or upf_1 once the incident opens) rises well above the baseline.
  await page.waitForFunction(
    (b) => {
      const t = document.querySelector('[data-testid="hero-tiles"] .tile');
      return t && parseFloat(t.querySelector(".big").textContent) > b * 1.25;
    },
    before,
    { timeout: 30000 },
  );
  const during = await tile();
  assert.ok(during > before * 1.25, `latency did not rise: ${before} -> ${during}`);
  await page.waitForTimeout(1500);
  await page.screenshot({ path: join(shots, "stage1-dashboard-fault.png") });

  // The chart for the faulted node shows the injection marker.
  await page.getByLabel("Chart node").selectOption("upf_1");
  await page.getByText("injected").first().waitFor({ timeout: 10000 });

  // Stage 2: the alert, INC-001 and the localisation are visible in the UI.
  const alertsTable = page.getByTestId("alerts-table");
  await alertsTable.waitFor({ timeout: 30000 });
  await alertsTable.getByText("upf_1").first().waitFor({ timeout: 30000 });
  const bar = page.getByTestId("incident-bar");
  await bar.waitFor({ timeout: 30000 });
  assert.match(await bar.textContent(), /INC-001/);
  assert.match(await bar.textContent(), /temporal_gru/);
  assert.match(await bar.textContent(), /Calibrated/);
  assert.match(await bar.textContent(), /90% interval/);
  await page.getByTestId("hero-title").getByText(/(Anomaly localised|UPF congestion) at upf_1/i).waitFor({ timeout: 30000 });
  // During the incident the hero tiles show the ranked source node, as on PDF page 1.
  await page.locator('[data-testid="hero-tiles"][data-node="upf_1"]').waitFor({ timeout: 30000 });
  await page.getByText("Latency · upf_1").waitFor();
  const srcLatency = await tile();
  assert.ok(srcLatency > before * 1.25, `upf_1 latency tile should be high: ${srcLatency}`);
  const heroRisk = num(await page.getByTestId("risk").textContent());
  assert.ok(heroRisk >= 0.6, `risk should be high during congestion, got ${heroRisk}`);
  await page.waitForTimeout(1000);
  await page.screenshot({ path: join(shots, "stage2-dashboard-incident.png") });

  // Stage 4: the Intelligence page explains the incident from real backend data.
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Intelligence" }).click();
  const unc = page.getByTestId("uncertainty");
  await unc.waitFor({ timeout: 20000 });
  assert.match(await unc.textContent(), /temporal_gru/);
  assert.match(await unc.textContent(), /Calibration windows/);
  // T107: coverage rows and the by-set table moved off this tab (they stay on Validation > Offline benchmarks)
  assert.doesNotMatch(await unc.textContent(), /Measured coverage \(held-out|Coverage by class|Mean interval width/);
  assert.equal(await page.getByTestId("coverage-by-set").count(), 0);
  assert.doesNotMatch(await unc.locator("table").first().textContent(), /Not measured/);
  await page.screenshot({ path: join(shots, "stage4-intelligence-uncertainty.png"), fullPage: true });
  await page.getByRole("tab", { name: "Causal evidence" }).click();
  await page.getByTestId("causal").waitFor({ timeout: 10000 });
  await page.screenshot({ path: join(shots, "stage4-intelligence-causal.png"), fullPage: true });
  await page.getByRole("tab", { name: "Forecast" }).click();
  await page.getByTestId("forecast").waitFor({ timeout: 10000 });
  await page.screenshot({ path: join(shots, "stage4-intelligence-forecast.png"), fullPage: true });
  await page.getByRole("tab", { name: "Provenance" }).click();
  const prov = page.getByTestId("provenance");
  await prov.waitFor({ timeout: 10000 });
  assert.match(await prov.textContent(), /not the GRU/);
  await page.screenshot({ path: join(shots, "stage4-intelligence-provenance.png"), fullPage: true });

  // Open Topology: upf_1 is the ranked source, its dependency neighbours are listed and highlighted.
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Topology and twin" }).click();
  const detail = page.getByTestId("node-detail");
  await detail.waitFor({ timeout: 20000 });
  assert.equal(await detail.getAttribute("data-node"), "upf_1");
  await page.getByTestId("node-active-incident").getByText(/INC-001 · ranked source/).waitFor({ timeout: 20000 });
  const table = page.getByTestId("neighbour-table");
  await table.waitFor({ timeout: 20000 });
  for (const n of ["router_1", "app_1"]) await table.locator(`[data-neighbour="${n}"]`).waitFor();
  assert.match(await table.locator('[data-neighbour="app_1"]').textContent(), /downstream/);
  assert.match(await table.locator('[data-neighbour="router_1"]').textContent(), /upstream/);
  await page.getByTestId("why-node").getByText(/ranked source upf_1/).waitFor({ timeout: 20000 });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(800);
  await page.screenshot({ path: join(shots, "stage2-topology-3d.png"), fullPage: true });
  await page.getByRole("tab", { name: "2D graph" }).click();
  const graph = page.getByTestId("graph2d");
  await graph.waitFor();
  assert.equal(await graph.locator('[data-node="upf_1"]').getAttribute("data-ring"), "source");
  for (const n of ["router_1", "app_1"]) assert.equal(await graph.locator(`[data-node="${n}"]`).getAttribute("data-ring"), "neighbour");
  assert.equal(await graph.locator('[data-node="gnb_3"]').getAttribute("data-ring"), null);
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(shots, "stage2-topology-2d.png"), fullPage: true });
  // Selecting another node keeps the URL in sync (?node=).
  await graph.locator('[data-node="app_1"]').click();
  await page.waitForURL(/node=app_1/);
  await detail.and(page.locator('[data-node="app_1"]')).waitFor({ timeout: 20000 });
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Dashboard" }).click();
  await page.getByText("Injected fault running on upf_1").waitFor();

  // Exactly one incident for one injected fault (neighbours join it).
  const incs = (await (await fetch(`${API}/api/incidents`)).json()).incidents;
  assert.deepEqual(incs.map((i) => i.id), ["INC-001"]);
  assert.equal(incs[0].localisation.ranked[0].node_id, "upf_1");

  // Clear: the badge goes away and latency falls back.
  await page.getByRole("button", { name: "Clear faults" }).click();
  await page.getByText("Cleared 1 fault.").waitFor();
  await page.getByText("Injected fault running on upf_1").waitFor({ state: "detached" });
  await page.getByTestId("incident-bar").getByText("Resolved").waitFor({ timeout: 30000 });
  await page.getByText("No active incident").waitFor({ timeout: 30000 });
  // Healthy again: the tiles go back to the mean of all nodes, and it has fallen back.
  await page.locator('[data-testid="hero-tiles"][data-node="mean"]').waitFor({ timeout: 30000 });
  await page.waitForFunction(
    (d) => {
      const t = document.querySelector('[data-testid="hero-tiles"] .tile');
      return t && parseFloat(t.querySelector(".big").textContent) < d * 0.85;
    },
    during,
    { timeout: 30000 },
  );
  await page.screenshot({ path: join(shots, "stage2-dashboard-resolved.png") });

  // Disconnect recovery: stop the backend, the UI says "Reconnecting...", then restart it and the
  // UI returns to Live and receives newer frames again.
  const stamp = () => page.evaluate(() => document.querySelector("[data-testid=telemetry-chart]") !== null);
  assert.ok(await stamp());
  stop(backend);
  await page.getByTestId("link-status").filter({ hasText: "Reconnecting..." }).waitFor({ timeout: 20000 });
  await page.getByText("12 of 12 nodes reporting").waitFor(); // old data stays visible while disconnected
  backend = startBackend();
  await waitFor(`${API}/api/health`);
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor({ timeout: 40000 });
  const seq0 = (await (await fetch(`${API}/api/state`)).json()).seq;
  await page.waitForTimeout(2500);
  const seq1 = (await (await fetch(`${API}/api/state`)).json()).seq;
  assert.ok(seq1 > seq0, "backend is producing frames again");

  // The same data is stored: the backend returns the faulted frames and the ground truth.
  const telem = await (await fetch(`${API}/api/telemetry?node=upf_1&limit=500`)).json();
  assert.ok(telem.frames.some((f) => f.fault_label && f.fault_type === "congestion"));

  assert.deepEqual(errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION/.test(e)), [], "browser console errors");
  console.log(`PASS: baseline ${before.toFixed(1)} ms -> faulted ${during.toFixed(1)} ms -> cleared`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  stopAll();
}
process.exit(failed ? 1 : 0);
