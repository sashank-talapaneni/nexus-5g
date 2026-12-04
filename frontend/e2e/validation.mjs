// Playwright end-to-end test (Stage 7): Validation page shows the real benchmark results.
//   backend serves results/benchmarks.json -> eight cards, full pass-mark table, safety and diagnosis tables.
// Self-contained: starts its own backend (temp database, 1 s ticks) and Vite on spare ports.
// Usage: npm run e2e:validation   (run from PowerShell)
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

const API = "http://127.0.0.1:8015";
const WEB = "http://127.0.0.1:5187";
const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e7-"));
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
    PORT: "8015",
    COLLECTOR_INTERVAL_S: "1",
    DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
    LLM_PROVIDER: "offline",
    FRONTEND_ORIGINS: JSON.stringify([WEB]),
  });
  start("npx", ["vite", "--host", "127.0.0.1", "--port", "5187", "--strictPort", "--bypass-lock"], join(root, "frontend"), {
    VITE_API_URL: API,
  });
  await waitFor(`${API}/api/health`);
  await waitFor(WEB);

  const bench = await json("/api/benchmarks");
  assert.equal(bench.available, true, "results/benchmarks.json must exist (scripts/run_benchmarks.py)");

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));

  await page.goto(`${WEB}/audit`);
  const cards = page.getByTestId("benchmark-cards");
  await cards.waitFor();
  const cardText = await cards.innerText();
  assert.ok(/Pass|Fail/.test(cardText), "cards show pass or fail");
  const rows = await page.getByTestId("targets-table").locator("tbody tr").count();
  assert.equal(rows, bench.targets.length, "every pass mark is listed");
  for (const t of bench.targets) {
    const row = page.getByTestId("targets-table").locator("tr", { hasText: t.value }).first();
    assert.ok(await row.count(), `row for ${t.metric} shows its value ${t.value}`);
  }
  const safety = await page.getByTestId("safety-benchmark").innerText();
  assert.match(safety, new RegExp(`${bench.safety.correct} / ${bench.safety.total}`));
  const diag = await page.getByTestId("diagnosis-benchmark").innerText();
  assert.ok(bench.lab, "results/lab_eval.json is served beside the simulator results");
  assert.match(diag, new RegExp(`30 simulated and ${bench.lab.methods[bench.lab.live_method].diagnosis.n} lab incidents, held out`));
  const reasoners = page.getByTestId("reasoner-table");
  await reasoners.waitFor();
  assert.equal(await reasoners.locator("tbody tr").count(), 5, "offline rules, full model and three ablations");
  assert.match(await reasoners.locator('tr[data-variant="offline"]').innerText(), /30\/30 · \d+\/10/, "simulated and lab shown apart");
  assert.ok((await page.getByTestId("targets-table").getByTestId("lab-value").count()) > 0, "lab column present");
  await page.screenshot({ path: join(shots, "stage7-validation-offline.png"), fullPage: true });

  const abl = await json("/api/ablations");
  assert.equal(abl.available, true, "results/ablations.json must exist (scripts/run_ablations.py)");
  await page.getByRole("tab", { name: "Ablations" }).click();
  await page.getByTestId("ablation-scorer").waitFor();
  assert.match(await page.getByTestId("ablation-topology").innerText(), new RegExp(`${abl.data.topology_context.with.cause_correct}/30`));
  assert.match(await page.getByTestId("ablation-gate").innerText(), new RegExp(`${abl.data.safety_gate.safety_cases.unsafe_allowed_without_gate} of`));
  await page.screenshot({ path: join(shots, "stage7b-validation-ablations.png"), fullPage: true });

  await page.getByRole("tab", { name: "Live monitoring" }).click();
  await page.getByTestId("live-monitoring").waitFor();
  const perf = await json("/api/performance");
  assert.equal(perf.available, true, "results/performance.json must exist (scripts/run_performance.py)");
  const pt = page.getByTestId("performance-table");
  await pt.waitFor();
  assert.match(await pt.innerText(), /Ingestion throughput/);
  assert.ok(!/n\/a/.test(await pt.locator("tr[data-metric]").first().innerText()), "real throughput shown");
  assert.ok(perf.data.ui_update_latency, "UI update latency measured (npm run e2e:latency)");
  await page.getByTestId("coverage-card").waitFor();
  await page.screenshot({ path: join(shots, "stage7b-validation-live.png"), fullPage: true });
  assert.deepEqual(errors, [], "no console errors");
  await browser.close();
  console.log(`PASS validation e2e: ${bench.targets.length} pass marks rendered (${bench.targets.filter((t) => t.status === "pass").length} pass, ${bench.targets.filter((t) => t.status === "fail").length} fail, ${bench.targets.filter((t) => t.status === "not_measured").length} not measured)`);
} catch (e) {
  failed = true;
  console.error("FAIL", e);
} finally {
  stopAll();
}
process.exit(failed ? 1 : 0);
