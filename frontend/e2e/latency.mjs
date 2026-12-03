// Playwright test (Stage 7b): UI update latency, from a WebSocket "frames" message arriving in the page
// to the Dashboard DOM showing that frame (data-latest-frame on the Summary section).
// Target: p95 <= 1 s. With RECORD=1 the result is merged into results/performance.json as ui_update_latency.
// Usage: npm run e2e:latency   (PowerShell, from frontend/; to record: $env:RECORD="1" first)
import { chromium } from "playwright";
import { readFileSync, writeFileSync, existsSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { createHarness, root } from "./harness.mjs";

const h = createHarness({ apiPort: 8014, webPort: 5186, speed: "10" });
const FRAMES = 60;
let failed = false;
try {
  await h.startAll();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
  await page.addInitScript(() => {
    window.__recv = new Map(); // frame timestamp (ms) -> performance.now() when the message arrived
    window.__dom = new Map(); // frame timestamp (ms) -> performance.now() when the DOM showed it
    const Native = window.WebSocket;
    window.WebSocket = class extends Native {
      constructor(...a) {
        super(...a);
        this.addEventListener("message", (ev) => {
          const now = performance.now();
          try {
            const m = JSON.parse(String(ev.data));
            if (m.type === "frames" && m.frames?.length) window.__recv.set(Date.parse(m.frames[0].timestamp), now);
          } catch {
            /* not JSON */
          }
        });
      }
    };
    const watch = () => {
      const el = document.querySelector("[data-latest-frame]");
      if (!el) return false;
      const read = () => {
        const v = el.getAttribute("data-latest-frame");
        const t = v ? Date.parse(v) : NaN;
        if (!Number.isNaN(t) && !window.__dom.has(t)) window.__dom.set(t, performance.now());
      };
      read();
      new MutationObserver(read).observe(el, { attributes: true, attributeFilter: ["data-latest-frame"] });
      return true;
    };
    const poll = setInterval(() => watch() && clearInterval(poll), 20);
  });
  await page.goto(h.WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 60000 });
  await page.evaluate(() => {
    window.__recv.clear();
    window.__dom.clear();
  });
  await page.waitForFunction((n) => window.__dom.size >= n, FRAMES, { timeout: 120000 });
  const lat = await page.evaluate(() => {
    const out = [];
    for (const [t, d] of window.__dom) {
      const r = window.__recv.get(t);
      if (r !== undefined && d >= r) out.push(d - r);
    }
    return out;
  });
  assert.ok(lat.length >= 30, `only ${lat.length} frames could be matched`);
  const sorted = [...lat].sort((a, b) => a - b);
  const q = (p) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))];
  const result = {
    median_ms: +q(0.5).toFixed(1),
    p95_ms: +q(0.95).toFixed(1),
    max_ms: +sorted[sorted.length - 1].toFixed(1),
    runs: lat.length,
    target_ms: 1000,
    method:
      "Headless Chromium on the build machine; a page-side listener stamps each WebSocket frames message, a MutationObserver stamps data-latest-frame on the Dashboard summary changing to that frame; backend collector at 10x speed (one tick every 0.5 s).",
    measured_at: new Date().toISOString(),
  };
  // The committed result is what the docs quote, so a plain test run must not overwrite it.
  if (process.env.RECORD === "1") {
    const file = join(root, "results", "performance.json");
    const perf = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : {};
    perf.ui_update_latency = result;
    writeFileSync(file, JSON.stringify(perf, null, 2));
    console.log("recorded in results/performance.json; update the figures quoted in docs/");
  }
  console.log(`UI update latency over ${result.runs} frames: median ${result.median_ms} ms, p95 ${result.p95_ms} ms, max ${result.max_ms} ms (target <= 1000 ms)`);
  assert.ok(result.p95_ms <= 1000, "p95 UI update latency above 1 s");
  await browser.close();
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  h.stopAll();
}
process.exit(failed ? 1 : 0);
