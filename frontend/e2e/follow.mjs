// Playwright end-to-end test (Stage 5): follow ONE incident without losing it, then exercise provenance,
// the Observatory, uploads and live monitoring.
//   Dashboard -> Diagnosis -> Topology -> remediation card -> Audit -> Intelligence (Provenance) -> Data sources -> Live monitoring
// Self-contained: starts its own backend (temp database, fast collector) and Vite on spare ports.
// Usage: npm run e2e:follow   (run from PowerShell)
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

const API = "http://127.0.0.1:8013";
const WEB = "http://127.0.0.1:5185";
const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e5-"));
const children = [];

function start(cmd, args, cwd, env) {
  const p = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, shell: true, stdio: "ignore" });
  children.push(p);
  return p;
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
    PORT: "8013",
    DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
    LLM_PROVIDER: "offline",
    COLLECTOR_SPEED: "10",
    FRONTEND_ORIGINS: JSON.stringify([WEB]),
  });
  start("npx", ["vite", "--host", "127.0.0.1", "--port", "5185", "--strictPort", "--bypass-lock"], join(root, "frontend"), {
    VITE_API_URL: API,
  });
  await waitFor(`${API}/api/health`);
  await waitFor(WEB);

  // SwiftShader gives headless Chromium a software WebGL so the real 3D scene can be exercised.
  const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const nav = (name) => page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name }).click();
  const bar = page.getByTestId("incident-bar");
  const url = () => new URL(page.url());
  const stillOnIncident = async (where) => {
    assert.match(await bar.textContent(), /INC-001/, `incident bar lost INC-001 on ${where}`);
    assert.equal(url().searchParams.get("incident"), "INC-001", `?incident= lost on ${where}`);
  };
  // Locator.screenshot waits for the element to be "stable" over animation frames, which a software GL
  // renderer rarely delivers; clipping the page screenshot to the element's box does not.
  // A continuously rendering software-GL canvas also starves Chromium's screenshot capture (it can take
  // tens of seconds). The app's own "Reduce motion" switch stops the render loop, which doubles as a test
  // of that switch; capture happens after it is on.
  const freeze = async () => {
    const box = page.getByLabel("Reduce motion");
    if (!(await box.isChecked())) {
      await box.check();
      await page.waitForTimeout(2500);
    }
  };
  const canvasBytes = async () => {
    await freeze();
    const clip = await page.getByTestId("twin-3d").boundingBox();
    return (await page.screenshot({ clip, timeout: 90000 })).length;
  };
  const settle = async () => {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(700);
  };
  const shot = async (name) => {
    await settle();
    if (threeD) await freeze();
    await page.screenshot({ path: join(shots, name), fullPage: true, timeout: 90000 });
  };

  await page.goto(WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 30000 });
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor();
  await page.waitForTimeout(2500);

  // ---- 1. Dashboard: inject, the incident appears, the slice twin is there ----
  await page.getByLabel("Fault type").selectOption("congestion");
  await page.getByLabel("Node", { exact: true }).selectOption("upf_1");
  await page.getByLabel("Duration").selectOption("900");
  await page.getByRole("button", { name: "Inject fault" }).click();
  await bar.waitFor({ timeout: 30000 });
  await page.getByTestId("incident-progress").getByText(/Action simulated/).waitFor({ timeout: 30000 });
  await stillOnIncident("Dashboard");
  const twin = page.getByTestId("twin").first();
  const view = await twin.getAttribute("data-view");
  let threeD = false;
  if (view === "3d") {
    await page.getByTestId("twin-3d").waitFor();
    await page.waitForTimeout(1500);
    const bytes = await canvasBytes();
    assert.ok(bytes > 6000, `3D canvas looks blank (${bytes} bytes)`);
    threeD = true;
  } else {
    await page.getByTestId("twin-notice").getByText("3D unavailable, showing 2D view").waitFor();
  }
  await shot("stage5-dashboard.png");

  // ---- 2. Diagnosis ----
  await nav("Diagnosis");
  const dx = page.getByTestId("diagnosis-page");
  await dx.waitFor({ timeout: 20000 });
  assert.equal(await dx.getAttribute("data-decision"), "permitted");
  await stillOnIncident("Diagnosis");

  // ---- 3. Topology: the same incident, the ranked source is selected, 3D or fallback ----
  await nav("Topology and twin");
  const detail = page.getByTestId("node-detail");
  await detail.waitFor({ timeout: 20000 });
  assert.equal(await detail.getAttribute("data-node"), "upf_1");
  assert.match(await page.getByTestId("node-active-incident").textContent(), /INC-001 · ranked source/);
  await stillOnIncident("Topology");
  if (threeD) {
    await page.getByTestId("twin-3d").waitFor();
    await page.waitForTimeout(1500);
    assert.ok((await canvasBytes()) > 6000, "topology 3D canvas looks blank");
    await shot("stage5-topology-3d.png");
    // Real hover label on the selected node proves the scene is live and wired to the selection.
    await page.getByTestId("twin-label").first().waitFor();
    assert.match(await page.getByTestId("twin-label").first().textContent(), /upf_1/);
  }
  // selection sync through the 2D graph: ?node= and the detail panel follow, the incident stays
  await page.getByRole("tab", { name: "2D graph" }).click();
  const graph = page.getByTestId("graph2d");
  await graph.locator('[data-node="app_1"]').click();
  await detail.and(page.locator('[data-node="app_1"]')).waitFor({ timeout: 20000 });
  assert.equal(url().searchParams.get("node"), "app_1");
  await stillOnIncident("Topology after selecting app_1");
  await shot("stage5-topology-2d.png");

  // ---- 4. Remediation card (on Diagnosis) still shows the same incident, node choice carried ----
  await nav("Diagnosis");
  await dx.waitFor();
  await stillOnIncident("Diagnosis (remediation)");
  assert.equal(url().searchParams.get("node"), "app_1", "selected node was dropped by navigation");
  await page.getByTestId("outcome").getByText("Simulated, not a real change").waitFor();
  assert.equal(await page.getByTestId("action").textContent(), "scale_capacity");

  // ---- 5. Audit ----
  await nav("Validation and audit");
  const table = page.getByTestId("audit-table");
  await table.waitFor();
  await table.locator('tr[data-incident="INC-001"]:not([data-decision="provisional"])').getByText("Permitted", { exact: true }).waitFor();
  await stillOnIncident("Audit");
  const stages = (await json("/api/audit/decisions?incident=INC-001")).decisions.map((d) => d.stage).sort();
  assert.deepEqual(stages, ["confirmed", "provisional"]);

  // ---- 6. Provenance for the same incident ----
  await nav("Intelligence");
  await page.getByRole("tab", { name: "Provenance" }).click();
  const steps = page.getByTestId("provenance-steps");
  await steps.waitFor({ timeout: 20000 });
  assert.equal(await steps.locator("[data-step]").count(), 7);
  const prov = await json("/api/incidents/INC-001/provenance");
  assert.equal(prov.steps.length, 7);
  assert.equal(prov.mechanism, "temporal_gru");
  assert.equal(prov.checkpoint.loaded, true);
  assert.equal(await steps.getAttribute("data-complete"), String(prov.complete));
  await page.getByTestId("model-identity").getByText(/SHA-256/).waitFor();
  await page.getByTestId("attention-disclaimer").waitFor();
  await stillOnIncident("Intelligence");
  await shot("stage5-provenance.png");

  // ---- 7. Data sources: bad upload rejected, good upload stored, Observatory compares ----
  await nav("Data sources");
  await page.getByTestId("source-cards").locator('[data-source="simulation"][data-active="true"]').waitFor();
  const before = await json("/api/uploads");
  assert.equal(before.uploads.length, 0);
  const bad = "timestamp,node_id,cpu,latency_ms\n2026-02-01T00:00:00Z,upf_1,0.4,20\n2026-02-01T00:00:05Z,upf_1,82.0,20\n2026-02-01T00:00:10Z,ghost_9,0.4,20\n";
  await page.getByTestId("file-telemetry").setInputFiles({ name: "bad.csv", mimeType: "text/csv", buffer: Buffer.from(bad) });
  const rej = page.getByTestId("result-telemetry");
  await rej.getByText("Rejected", { exact: true }).waitFor();
  assert.match(await rej.textContent(), /outside 0-1/);
  assert.match(await rej.textContent(), /unknown node_id/);
  assert.equal((await json("/api/uploads")).uploads.length, 0, "an invalid upload must not be stored");
  const exe = await page.getByTestId("file-telemetry");
  await exe.setInputFiles({ name: "tool.exe", mimeType: "application/octet-stream", buffer: Buffer.from("MZ") });
  await page.getByTestId("result-telemetry").getByText(/Unsupported file type/).waitFor();

  let good = "timestamp,node_id,cpu,latency_ms,throughput_mbps\n";
  for (let i = 0; i < 80; i++) {
    const s = String(i % 60).padStart(2, "0");
    const m = String(Math.floor(i / 60)).padStart(2, "0");
    good += `2026-02-01T00:${m}:${s}Z,upf_1,${(0.85 + (i % 7) / 100).toFixed(2)},${70 + (i % 9)},${200 + (i % 5)}\n`;
  }
  await page.getByTestId("file-telemetry").setInputFiles({ name: "lab-run.csv", mimeType: "text/csv", buffer: Buffer.from(good) });
  await page.getByTestId("result-telemetry").getByText("Accepted", { exact: true }).waitFor();
  assert.match(await page.getByTestId("result-telemetry").textContent(), /Stored 80 frames/);
  const after = await json("/api/uploads");
  assert.equal(after.uploads.length, 1);
  assert.equal(after.uploads[0].label, "Uploaded data");
  const status = await json("/api/sources/status");
  assert.equal(status.find((s) => s.source === "upload").health, "ok");
  assert.equal(status.find((s) => s.source === "simulation").active, true, "an upload must not replace the live source");

  const obs = page.getByTestId("observatory");
  await obs.getByText(/Shadow: Uploaded file/).waitFor({ timeout: 20000 });
  await obs.getByText(/divergence 0\.\d\d/).first().waitFor();
  const api = await json("/api/observatory");
  assert.equal(api.shadow_source, "upload");
  assert.ok(api.divergence > 0.3, `expected high divergence for far-off upload, got ${api.divergence}`);
  assert.match(await page.getByTestId("observatory-disclaimer").textContent(), /not proof/);
  assert.match(await page.getByTestId("kind-note").textContent(), /uploaded file/);
  await page.getByTestId("availability").locator('[data-metric="cpu"]').first().getByText("measured").waitFor();
  const provider = page.getByTestId("llm-card").getByRole("combobox", { name: "Provider" });
  assert.equal(await provider.inputValue(), "offline");
  assert.equal(await provider.locator('option[value="anthropic"]').isDisabled(), true);
  await shot("stage5-sources.png");

  // ---- 8. Live monitoring ----
  await nav("Validation and audit");
  await page.getByRole("tab", { name: "Live monitoring" }).click();
  const live = page.getByTestId("live-monitoring");
  await live.waitFor();
  await page.waitForFunction(() => !/n\/a/.test(document.querySelector('[data-testid="live-ingestion-rate"]')?.textContent ?? "n/a"));
  assert.notEqual((await page.getByTestId("live-app-memory").textContent()).trim().startsWith("n/a"), true);
  assert.notEqual((await page.getByTestId("live-fault-to-alert-latency").textContent()).trim().startsWith("n/a"), true);
  await stillOnIncident("Live monitoring");
  await shot("stage5-live-monitoring.png");

  // ---- 9. The fallback itself, in a real browser: ?twin=2d ----
  await page.goto(`${WEB}/topology?incident=INC-001&twin=2d`, { waitUntil: "domcontentloaded" });
  await page.getByTestId("twin-notice").getByText("3D unavailable, showing 2D view").waitFor({ timeout: 20000 });
  await page.getByTestId("graph2d").waitFor();
  assert.equal(await page.getByTestId("twin-3d").count(), 0);

  assert.deepEqual(
    errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION|status of 4\d\d/.test(e)),
    [],
    "browser console errors",
  );
  console.log(`PASS: INC-001 followed Dashboard > Diagnosis > Topology > remediation > Audit > Intelligence > Sources > Live monitoring (3D ${threeD ? "rendered" : "unavailable, 2D fallback used"}); bad uploads stored nothing; Observatory divergence ${api.divergence}`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  stopAll();
}
process.exit(failed ? 1 : 0);
