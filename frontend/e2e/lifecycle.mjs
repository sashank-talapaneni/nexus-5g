// Playwright end-to-end test (Stage 3): the full incident lifecycle through the UI.
//   Demo A: inject UPF congestion -> diagnosis -> safety gate permits -> simulated outcome -> audit record.
//   Demo B: inject congestion on the shared router fabric -> gate escalates (blast radius) -> no outcome.
// Self-contained: starts its own backend (temp database, fast collector) and Vite on spare ports.
// Usage: npm run e2e:lifecycle
import { chromium } from "playwright";
import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, readFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert/strict";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..", "..");
const shots = join(root, "docs", "design", "screenshots");
mkdirSync(shots, { recursive: true });

const API = "http://127.0.0.1:8012";
const WEB = "http://127.0.0.1:5184";
const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e3-"));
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
    PORT: "8012",
    DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
    LLM_PROVIDER: "offline",
    COLLECTOR_SPEED: "10",
    FRONTEND_ORIGINS: JSON.stringify([WEB]),
  });
  start("npx", ["vite", "--host", "127.0.0.1", "--port", "5184", "--strictPort", "--bypass-lock"], join(root, "frontend"), {
    VITE_API_URL: API,
  });
  await waitFor(`${API}/api/health`);
  await waitFor(WEB);

  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  const errors = [];
  page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
  page.on("pageerror", (e) => errors.push(String(e)));
  const nav = (name) => page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name }).click();
  const inject = async (type, node) => {
    await page.getByLabel("Fault type").selectOption(type);
    await page.getByLabel("Node", { exact: true }).selectOption(node);
    await page.getByLabel("Duration").selectOption("600");
    await page.getByRole("button", { name: "Inject fault" }).click();
    await page.getByText(`Injected ${type} on ${node}.`).waitFor();
  };

  await page.goto(WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 30000 });
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor();
  await page.waitForTimeout(2500);

  // ---------------- Demo A: UPF congestion, permitted ----------------
  const t0 = Date.now();
  await inject("congestion", "upf_1");
  const bar = page.getByTestId("incident-bar");
  await bar.waitFor({ timeout: 30000 });
  assert.match(await bar.textContent(), /INC-001/);
  // The Dashboard progress strip walks through the lifecycle and ends at "Action simulated".
  const progress = page.getByTestId("incident-progress");
  await progress.getByText(/Action simulated/).waitFor({ timeout: 30000 });
  const wall = (Date.now() - t0) / 1000;
  await bar.getByText("Simulated").waitFor();
  await bar.getByText(/UPF congestion at upf_1/).waitFor();
  await page.screenshot({ path: join(shots, "stage3-dashboard-progress.png") });

  await nav("Diagnosis");
  const dx = page.getByTestId("diagnosis-page");
  await dx.waitFor({ timeout: 20000 });
  assert.equal(await dx.getAttribute("data-decision"), "permitted");
  assert.match(await page.getByTestId("root-cause").textContent(), /UPF congestion at upf_1/);
  await page.getByText("Offline rules").first().waitFor();
  await page.getByText(/not calibrated/).first().waitFor();
  const gate = page.getByTestId("safety-gate");
  assert.equal(await gate.locator("tr[data-check]").count(), 6);
  assert.equal(await gate.locator('tr[data-passed="false"]').count(), 0);
  await gate.getByText("Permitted for simulation").waitFor();
  const outcome = page.getByTestId("outcome");
  await outcome.getByText("Simulated, not a real change").waitFor();
  assert.equal(await page.getByTestId("action").textContent(), "scale_capacity");
  assert.ok((await page.getByTestId("similar").locator(".tile").count()) === 3, "three similar incidents");
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(shots, "stage3-diagnosis-permitted.png"), fullPage: true });

  // The decision is in the audit trail (API and UI).
  // Two linked entries (T95): the early provisional one, with nothing done, and the confirmed one.
  const allA = (await json("/api/audit/decisions?incident=INC-001")).decisions;
  assert.deepEqual(allA.map((d) => d.stage).sort(), ["confirmed", "provisional"]);
  assert.equal(allA.find((d) => d.stage === "provisional").simulation, null);
  const decA = allA.filter((d) => d.stage !== "provisional");
  assert.equal(decA[0].amends, allA.find((d) => d.stage === "provisional").id);
  assert.equal(decA[0].decision, "permitted");
  assert.equal(decA[0].constraints.length, 6);
  await nav("Validation and audit");
  const table = page.getByTestId("audit-table");
  await table.waitFor();
  const rowA = table.locator('tr[data-incident="INC-001"]:not([data-decision="provisional"])');
  await rowA.getByText("Permitted", { exact: true }).waitFor();
  await rowA.getByText("Offline rules").waitFor();
  await page.getByTestId("audit-record").waitFor();
  await page.getByTestId("diagnosis-entries").locator('tr[data-stage="provisional"]').getByText("Nothing was executed", { exact: false }).waitFor();

  // ---------------- Demo B: shared router fault, escalated ----------------
  await nav("Dashboard");
  await page.getByRole("button", { name: "Clear faults" }).click();
  await page.getByText("Cleared 1 fault.").waitFor();
  await page.getByTestId("incident-bar").getByText("Resolved").waitFor({ timeout: 30000 });
  await inject("congestion", "router_1");
  await page.waitForFunction(
    () => document.querySelector('[data-testid="incident-bar"]')?.textContent?.includes("INC-002"),
    undefined,
    { timeout: 30000 },
  );
  await page.getByTestId("incident-progress").getByText("Escalated to human review").waitFor({ timeout: 30000 });
  await nav("Diagnosis");
  const dxB = page.getByTestId("diagnosis-page");
  await dxB.waitFor({ timeout: 20000 });
  assert.equal(await dxB.getAttribute("data-decision"), "escalated");
  await page.getByText("Escalated to human review").first().waitFor();
  const reason = page.getByTestId("escalation-reason");
  assert.match(await reason.textContent(), /Blast radius 9 exceeds 4/);
  assert.match(await reason.textContent(), /Failing check: Blast radius/);
  const failing = page.getByTestId("safety-gate").locator('tr[data-passed="false"]');
  assert.equal(await failing.count(), 1);
  assert.equal(await failing.getAttribute("data-check"), "Blast radius");
  assert.equal(await page.getByTestId("outcome").count(), 0, "outcome card is hidden");
  assert.equal(await page.getByText("Permitted for simulation").count(), 0);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(600);
  await page.screenshot({ path: join(shots, "stage3-diagnosis-escalated.png"), fullPage: true });

  // Both decisions are stored with the exact reason; the audit page filters and exports them.
  const stored = (await json("/api/audit/decisions")).decisions;
  const decs = stored.filter((d) => d.stage !== "provisional");
  assert.deepEqual(decs.map((d) => [d.incident_id, d.decision]), [["INC-002", "escalated"], ["INC-001", "permitted"]]);
  assert.match(decs[0].reason, /^Blast radius 9 exceeds 4/);
  await nav("Validation and audit");
  await table.waitFor();
  // a provisional or amended record can land just after the table loads; the table must catch up on its own
  await page.waitForFunction(
    (n) => document.querySelectorAll('[data-testid="audit-table"] tbody tr').length >= n,
    stored.length,
    { timeout: 20000 },
  );
  const latest = (await json("/api/audit/decisions")).decisions;
  await page.waitForFunction(
    (n) => document.querySelectorAll('[data-testid="audit-table"] tbody tr').length === n,
    latest.length,
    { timeout: 20000 },
  );
  await page.getByLabel("Filter by decision").selectOption("escalated");
  await page.waitForFunction(() => document.querySelectorAll('[data-testid="audit-table"] tbody tr').length === 1);
  assert.equal(await table.locator("tbody tr").count(), 1);
  await table.locator('tr[data-incident="INC-002"]').getByText("Escalated", { exact: true }).waitFor();
  await page.getByLabel("Filter by decision").selectOption("all");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export JSON" }).click()]);
  const exported = JSON.parse(readFileSync(await download.path(), "utf8"));
  assert.ok(exported.decisions.length >= latest.length);
  assert.ok(exported.events.length >= 8);
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(shots, "stage3-audit.png"), fullPage: true });

  assert.deepEqual(errors.filter((e) => !/favicon|WebSocket connection|Failed to load resource|ERR_CONNECTION/.test(e)), [], "browser console errors");
  console.log(`PASS: Demo A permitted + simulated (${wall.toFixed(1)} s wall from inject to simulated), Demo B escalated on "Blast radius 9 exceeds 4", ${stored.length} audit records (provisional and confirmed), export ok`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  stopAll();
}
process.exit(failed ? 1 : 0);
