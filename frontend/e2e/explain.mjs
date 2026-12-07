// Playwright end-to-end test (Stage 11, T101): the (i) explain icons.
//   Opens 10+ different (i) icons across the six pages, checks each popover is non-empty, that the live
//   explanations quote the numbers on screen, that Escape closes the popover, that opening one moves
//   nothing on the page, that it fits at 1440, 1280 and 1024 px (1000 px shows the existing narrow-window notice), and that there is no rephrase button
//   while Offline rules is the reasoner. Screenshots: docs/evidence/stage11-*.png at 1440 px.
// Self-contained: starts its own backend (temp database, fast collector, offline rules) and Vite.
// Usage: npm run e2e:explain   (run from PowerShell)
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { createHarness, root } from "./harness.mjs";

const evidence = join(root, "docs", "evidence");
mkdirSync(evidence, { recursive: true });
const h = createHarness({ apiPort: 8021, webPort: 5193 });

let failed = false;
const opened = new Set();
try {
  await h.startAll();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1500 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const nav = (name) => page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name }).click();
  const pop = page.getByTestId("info-pop");
  const settle = async () => {
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(600);
  };

  /** Open one (i) icon, check the popover, close it with Escape. Returns the popover text. */
  async function explain(button, where, { keep = false } = {}) {
    await button.scrollIntoViewIfNeeded();
    const term = await button.getAttribute("data-info");
    // opening must not move the label it sits next to (no layout shift)
    const before = await button.boundingBox();
    await button.click();
    await pop.waitFor({ timeout: 5000 });
    const after = await button.boundingBox();
    assert.deepEqual(after, before, `${where}: opening ${term} moved the page`);
    const text = (await pop.textContent()) ?? "";
    assert.ok(text.length > 60, `${where}: popover for ${term} is empty`);
    for (const k of ["Why it matters here", "In this project"]) assert.ok(text.includes(k), `${where}: ${term} lacks "${k}"`);
    const box = await pop.boundingBox();
    const vw = page.viewportSize().width;
    assert.ok(box.x >= 0 && box.x + box.width <= vw, `${where}: popover for ${term} leaves the viewport`);
    opened.add(`${where}:${term}`);
    if (!keep) {
      await page.keyboard.press("Escape");
      await pop.waitFor({ state: "detached", timeout: 3000 });
    }
    return text;
  }
  const liveText = async () => (await page.getByTestId("ip-live-text").textContent()) ?? "";
  const close = async () => {
    await page.keyboard.press("Escape");
    await pop.waitFor({ state: "detached", timeout: 3000 });
  };

  await page.goto(h.WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 60000 });
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor();

  // ---- Dashboard: Demo A (UPF congestion), KPI, risk and interval explainers ----
  await page.getByLabel("Fault type").selectOption("congestion");
  await page.getByLabel("Node", { exact: true }).selectOption("upf_1");
  await page.getByLabel("Duration").selectOption("900");
  await page.getByRole("button", { name: "Inject fault" }).click();
  await page.getByTestId("incident-progress").getByText(/Action simulated/).waitFor({ timeout: 60000 });
  await page.getByLabel("Reduce motion").check(); // stops the twin's render loop so the numbers hold still
  await explain(page.getByTestId("hero-tiles").getByTestId("info-latency_ms"), "Dashboard");
  await explain(page.getByTestId("info-digital_twin").first(), "Dashboard");
  // live risk: the popover quotes the number on screen (read both close together; it ticks)
  let riskOk = false;
  for (let i = 0; i < 5 && !riskOk; i++) {
    await explain(page.getByLabel("Summary").getByTestId("info-risk"), "Dashboard", { keep: true });
    const shown = (await page.getByTestId("risk").textContent()).trim();
    riskOk = (await liveText()).includes(`Risk ${shown}`);
    await close();
  }
  assert.ok(riskOk, "Dashboard risk popover does not quote the risk on screen");
  const interval = page.getByTestId("interval");
  if (await interval.count()) {
    await explain(interval.getByTestId("info-conformal_interval"), "Dashboard", { keep: true });
    const m = /(\d+)% interval ([\d.]+) to ([\d.]+)/.exec(await interval.textContent());
    assert.ok(m, "interval text not found");
    assert.ok((await liveText()).includes(`from ${m[2]} to ${m[3]}`), "interval popover does not match the interval on screen");
    await close();
  }
  await settle();
  await page.screenshot({ path: join(evidence, "stage11-dashboard.png"), fullPage: true, timeout: 90000 });

  // ---- Topology: KPI tile explainer ----
  await nav("Topology and twin");
  await page.getByTestId("node-detail").waitFor({ timeout: 20000 });
  await explain(page.getByTestId("node-detail").getByTestId("info-cpu"), "Topology");
  await explain(page.getByTestId("info-localisation"), "Topology");

  // ---- Diagnosis: gate decision, each check, confidence, interval, diagnosis card ----
  await nav("Diagnosis");
  const dx = page.getByTestId("diagnosis-page");
  await dx.waitFor({ timeout: 30000 });
  const decision = await dx.getAttribute("data-decision");
  await explain(page.getByTestId("gate-decision").locator("[data-info]"), "Diagnosis", { keep: true });
  const checks = await page.locator("tr[data-check]").count();
  assert.ok(
    (await liveText()).includes(decision === "permitted" ? `All ${checks} safety checks passed` : "Escalated to human review"),
    `decision popover does not match ${decision}`,
  );
  await close();
  for (const name of ["Confidence", "Blast radius", "Uncertainty", "Downtime"]) {
    const row = page.locator(`tr[data-check="${name}"]`);
    const value = (await row.locator("td").nth(1).textContent()).trim();
    const limit = (await row.locator("td").nth(2).textContent()).trim();
    await explain(row.locator("[data-info]"), "Diagnosis", { keep: true });
    const t = await liveText();
    assert.ok(t.includes(`value ${value}, limit ${limit}`), `${name} popover "${t}" does not quote ${value} / ${limit}`);
    await close();
  }
  const conf = /Confidence ([\d.]+)/.exec(await page.getByTestId("diagnosis-card").getByText(/^Confidence /).textContent())[1];
  await explain(page.getByTestId("diagnosis-card").getByTestId("info-confidence"), "Diagnosis", { keep: true });
  assert.ok((await liveText()).includes(`confidence ${conf}`), "confidence popover does not match");
  await close();
  // the rephrase button never shows while Offline rules answers
  await page.waitForTimeout(800);
  assert.equal(await page.getByTestId("ip-rephrase").count(), 0, "rephrase button shown with Offline rules");
  // Demo A diagnosis popover stays open for the screenshot
  await explain(page.getByTestId("diagnosis-card").getByTestId("info-diagnosis"), "Diagnosis", { keep: true });
  const node = (await page.getByTestId("diagnosis-card").locator(".mono").first().textContent()).trim();
  assert.ok((await liveText()).includes(node), "diagnosis popover does not name the suspected component");
  assert.equal(await page.getByTestId("ip-rephrase").count(), 0, "rephrase button shown with Offline rules");
  await settle();
  await page.screenshot({ path: join(evidence, "stage11-diagnosis-demo-a.png"), fullPage: true, timeout: 90000 });
  await close();

  // ---- Intelligence: uncertainty, forecast and time to breach ----
  await nav("Intelligence");
  await page.getByTestId("uncertainty").waitFor({ timeout: 20000 });
  await explain(page.getByTestId("uncertainty").getByTestId("info-conformal_interval"), "Intelligence");
  await page.getByRole("tab", { name: "Forecast" }).click();
  const fc = page.getByTestId("forecast");
  await fc.waitFor({ timeout: 20000 });
  if (await fc.getByTestId("info-forecast").count()) {
    await explain(fc.getByTestId("info-forecast"), "Intelligence", { keep: true });
    assert.ok((await liveText()).includes("upf_1"), "forecast popover does not name the node");
    await close();
  }
  if (await fc.getByTestId("info-time_to_breach").count()) await explain(fc.getByTestId("info-time_to_breach"), "Intelligence");

  // ---- Data sources ----
  await nav("Data sources");
  await page.getByTestId("llm-card").waitFor({ timeout: 20000 });
  await explain(page.getByTestId("info-source_simulation").first(), "Data sources");
  await explain(page.getByTestId("info-metric_quality"), "Data sources");

  // ---- Validation and audit ----
  await nav("Validation and audit");
  await page.getByTestId("audit-record").or(page.getByTestId("detection-compare-card")).first().waitFor({ timeout: 30000 });
  if (await page.getByTestId("info-audit_entry").count()) await explain(page.getByTestId("info-audit_entry").first(), "Validation");
  await page.getByRole("tab", { name: "Offline benchmarks" }).click();
  await page.getByTestId("detection-compare-card").waitFor({ timeout: 30000 });
  await explain(page.getByTestId("info-threshold_baseline"), "Validation");
  await explain(page.getByTestId("info-precision"), "Validation");
  await settle();
  await page.screenshot({ path: join(evidence, "stage11-validation.png"), fullPage: true, timeout: 90000 });

  // ---- narrower windows: the popover stays inside the viewport, even from the header's right edge ----
  // 1024 px is the narrowest width the app renders; below it the existing notice replaces the app.
  for (const width of [1280, 1024]) {
    await page.setViewportSize({ width, height: 900 });
    await explain(page.locator("header").getByTestId("info-source_simulation"), `Header@${width}`);
    await explain(page.getByTestId("info-recall"), `Validation@${width}`);
  }
  await page.setViewportSize({ width: 1000, height: 900 });
  await page.getByRole("note").filter({ hasText: "best on a laptop" }).waitFor();
  assert.equal(await page.getByTestId("info-pop").count(), 0, "a popover is left open at 1000 px");

  const terms = new Set([...opened].map((k) => k.split(":")[1]));
  const pages = new Set([...opened].map((k) => k.split(":")[0].split("@")[0]));
  assert.ok(terms.size >= 10, `only ${terms.size} different icons opened`);
  for (const p of ["Dashboard", "Topology", "Diagnosis", "Intelligence", "Data sources", "Validation"]) assert.ok(pages.has(p), `no icon opened on ${p}`);
  assert.deepEqual(errors, [], `page errors: ${errors.join("; ")}`);
  console.log(`PASS: ${opened.size} popovers opened (${terms.size} different terms) on six pages; live values match, Escape closes, no layout shift, fits at 1440/1280/1024 (1000 px shows the narrow notice), no rephrase button with Offline rules (Demo A ${decision}); screenshots docs/evidence/stage11-*.png`);
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  h.stopAll();
  process.exit(failed ? 1 : 0);
}
