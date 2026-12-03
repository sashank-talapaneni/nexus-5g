// Playwright end-to-end test (Stages 6 and 9): Open5GS pathway and honest labelling.
//   recorded real capture streams -> switch to Open5GS live with Prometheus down -> card goes
//   down, header pill goes amber -> accept the offer -> simulation is active and labelled "not live".
// Self-contained: starts its own backend (temp database, 1 s ticks) and Vite on spare ports.
// Usage: npm run e2e:open5gs   (run from PowerShell)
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

const API = "http://127.0.0.1:8014";
const WEB = "http://127.0.0.1:5186";
const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e6-"));
const children = [];

function start(cmd, args, cwd, env) {
  const p = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, shell: true, stdio: "ignore" });
  children.push(p);
}
function stopAll() {
  for (const p of children) {
    if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(p.pid), "/T", "/F"]);
    else p.kill();
  }
}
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
const json = async (path) => (await fetch(API + path)).json();

let failed = false;
try {
  start("uv", ["run", "python", "-m", "app.main"], join(root, "backend"), {
    PORT: "8014",
    DATA_SOURCE: "open5gs_recorded",
    PROMETHEUS_URL: "http://127.0.0.1:9", // nothing listens here: the lab is "disconnected"
    LAB_AGENT_URL: "http://127.0.0.1:9",
    COLLECTOR_INTERVAL_S: "1",
    DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
    LLM_PROVIDER: "offline",
    FRONTEND_ORIGINS: JSON.stringify([WEB]),
  });
  start("npx", ["vite", "--host", "127.0.0.1", "--port", "5186", "--strictPort", "--bypass-lock"], join(root, "frontend"), {
    VITE_API_URL: API,
  });
  await waitFor(`${API}/api/health`);
  await waitFor(WEB);

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const pill = page.getByLabel("Data source");

  // ---- 1. the recorded real capture streams through the app ----
  await page.goto(`${WEB}/sources`, { waitUntil: "domcontentloaded" });
  await page.locator('[data-source="open5gs_recorded"][data-active="true"]').waitFor({ timeout: 20000 });
  await page.getByText("Real capture", { exact: true }).waitFor();
  await pill.getByText("Open5GS recorded session").waitFor();
  assert.equal(await page.getByText("Placeholder, not a real capture").count(), 0);
  let n = 0;
  for (let i = 0; i < 40 && n < 6; i++) {
    n = (await json("/api/telemetry?node=upf_1")).frames.length;
    if (n < 6) await new Promise((r) => setTimeout(r, 500));
  }
  assert.ok(n >= 6, `recorded frames did not arrive (${n})`);
  const state = await json("/api/state");
  assert.equal(state.source, "open5gs_recorded");
  assert.doesNotMatch(state.source_label, /live/i, "recorded data must never be labelled live");
  const avail = await json("/api/metrics/availability");
  const q = (node, metric) => avail.nodes.find((r) => r.node_id === node && r.metric === metric).quality;
  assert.equal(q("gnb_1", "latency_ms"), "measured");
  assert.equal(q("upf_1", "throughput_mbps"), "derived");
  assert.equal(q("router_1", "cpu"), "substituted");
  // the lab itself is unreachable: the card says so, shows no slice values and offers simulation
  const lab = page.getByTestId("lab-status");
  await lab.waitFor();
  assert.equal(await lab.getAttribute("data-up"), "false");
  assert.equal(await page.getByTestId("lab-slices").count(), 0);
  await page.getByTestId("lab-fallback").waitFor();
  await page.screenshot({ path: join(shots, "stage6-recorded-source.png"), fullPage: true });

  // ---- 2. switch to Open5GS live with Prometheus down ----
  await page.getByTestId("use-open5gs_live").click();
  await page.getByText("Open5GS live: disconnected").first().waitFor({ timeout: 40000 });
  await page.getByTestId("switch-fallback").waitFor();
  assert.match(await pill.textContent(), /disconnected/);
  assert.match(await pill.getAttribute("class"), /amber/);
  const live = (await json("/api/sources/status")).find((s) => s.source === "open5gs_live");
  assert.equal(live.health, "down");
  assert.match(live.detail, /nothing is substituted/);
  await page.screenshot({ path: join(shots, "stage6-open5gs-disconnected.png") });

  // ---- 3. accept the offer: simulation, visibly not live ----
  await page.getByTestId("switch-fallback").click();
  await page.getByText("Fallback: not live telemetry").waitFor({ timeout: 20000 });
  await pill.getByText("Simulation data").waitFor();
  const sim = (await json("/api/sources/status")).find((s) => s.source === "simulation");
  assert.ok(sim.active && sim.fallback_active);
  assert.match(sim.detail, /not live 5G telemetry/);
  await page.screenshot({ path: join(shots, "stage6-fallback-simulation.png") });

  // ---- 4. Validation and audit names the source of each incident ----
  await page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name: "Validation and audit" }).click();
  await page.getByRole("tab", { name: "Incident audit" }).click();
  await page.getByText("Incident history and decisions").waitFor();
  await page.screenshot({ path: join(shots, "stage6-audit.png") });

  assert.deepEqual(
    errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION|status of 4\d\d|status of 5\d\d/.test(e)),
    [],
    "browser console errors",
  );
  console.log(`PASS: recorded real capture streamed (${n} frames), lab-down card shown, live disconnect shown down with fallback offer, simulation fallback labelled not live`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  stopAll();
}
process.exit(failed ? 1 : 0);
