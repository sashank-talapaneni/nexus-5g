// Optional Playwright test (T102): the (i) "Rephrase with local model" button against the REAL local model.
//   Demo A (UPF congestion) is injected; then three explainers are rephrased by Ollama: the diagnosis card and
//   the confidence figure on Diagnosis, and the time-to-breach figure on Intelligence > Forecast (where that
//   figure lives). Each rephrase must either keep exactly the numbers of the template and show the
//   "local model" chip, or fall back to the template with the labelled warning.
//   Then two injected failures through a proxy in this script (the real Ollama server is never touched):
//     tamper: the proxy changes one figure in the model's real reply  -> template text + "Rejected" warning
//     hang:   the proxy never answers                                -> template text + "timed out after 90 s"
//   Timings are real wall-clock times in the browser, written to results/explain_llm.json.
// Skipped (exit 0, clear message) when Ollama is not running or the model is not pulled.
// Usage: powershell -File scripts\ollama.ps1, then from frontend/: npm run e2e:explain-llm
import { chromium } from "playwright";
import { createServer, request } from "node:http";
import { mkdirSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import assert from "node:assert/strict";
import { createHarness, root } from "./harness.mjs";

const MODEL = process.env.OLLAMA_MODEL ?? "qwen2.5:3b";
const BUDGET_S = 90; // settings.llm_budget_s; this test does not shorten it
const evidence = join(root, "docs", "evidence");
mkdirSync(evidence, { recursive: true });

// ---- skip cleanly when the local model is not available ----
try {
  const tags = await (await fetch("http://127.0.0.1:11434/api/tags", { signal: AbortSignal.timeout(3000) })).json();
  if (!(tags.models ?? []).some((m) => m.name === MODEL || m.model === MODEL)) {
    console.log(`SKIP: Ollama is running but ${MODEL} is not pulled. Run scripts\\ollama.ps1 first.`);
    process.exit(0);
  }
} catch {
  console.log("SKIP: Ollama is not running at 127.0.0.1:11434. Start it with: powershell -ExecutionPolicy Bypass -File scripts\\ollama.ps1");
  process.exit(0);
}

// ---- proxy between the backend and Ollama: pass, tamper or hang ----
let mode = "pass";
const NUM = /\d+(?:\.\d+)?/g;
/** Change one figure so it differs in every digit (0.82 -> 1.93); the real reply is otherwise kept. */
const bump = (s) => s.replace(/\d/g, (d) => String((Number(d) + 1) % 10));
const PROXY_PORT = 11556;
const proxy = createServer((req, res) => {
  const chat = req.method === "POST" && req.url.startsWith("/api/chat");
  if (chat && mode === "hang") return; // never answer; the backend's 90 s budget must end it
  const up = request({ host: "127.0.0.1", port: 11434, path: req.url, method: req.method, headers: req.headers }, (r) => {
    if (!(chat && mode === "tamper")) {
      res.writeHead(r.statusCode, r.headers);
      return r.pipe(res);
    }
    const parts = [];
    r.on("data", (c) => parts.push(c));
    r.on("end", () => {
      let body = Buffer.concat(parts).toString("utf8");
      try {
        const j = JSON.parse(body);
        const c = j.message.content;
        const first = c.match(NUM)?.[0];
        if (first) j.message.content = c.replace(first, bump(first));
        body = JSON.stringify(j);
      } catch {
        /* not JSON: pass it on */
      }
      const headers = { ...r.headers, "content-length": String(Buffer.byteLength(body)) };
      delete headers["transfer-encoding"];
      res.writeHead(r.statusCode, headers);
      res.end(body);
    });
  });
  up.on("error", () => res.destroy());
  req.pipe(up);
});
await new Promise((ok) => proxy.listen(PROXY_PORT, "127.0.0.1", ok));

const h = createHarness({
  apiPort: 8022,
  webPort: 5194,
  extraEnv: { LLM_PROVIDER: "auto", OLLAMA_URL: `http://127.0.0.1:${PROXY_PORT}`, OLLAMA_MODEL: MODEL },
});
const numbers = (t) => [...new Set(t.match(NUM) ?? [])].sort();
const runs = [];
let failed = false;
try {
  await h.startAll();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  const nav = (name) => page.getByRole("navigation", { name: "Sections" }).getByRole("link", { name }).click();
  const pop = page.getByTestId("info-pop");
  const close = async () => {
    await page.keyboard.press("Escape");
    await pop.waitFor({ state: "detached", timeout: 3000 });
  };

  /** Open the (i) icon, press Rephrase, wait for the answer. Returns what happened, with the real time. */
  async function rephrase(button, what, expect) {
    await button.scrollIntoViewIfNeeded();
    await button.click();
    await pop.waitFor({ timeout: 5000 });
    const liveEl = pop.getByTestId("ip-live-text");
    await pop.getByTestId("ip-rephrase").waitFor({ timeout: 15000 });
    // wait until the template stops changing (explanation data can arrive after the popover opens)
    let template = "";
    for (let i = 0; i < 20; i++) {
      const a = ((await liveEl.textContent()) ?? "").trim();
      await page.waitForTimeout(1500);
      template = ((await liveEl.textContent()) ?? "").trim();
      if (a === template) break;
    }
    const t0 = Date.now();
    await pop.getByTestId("ip-rephrase").click();
    const done = pop.getByTestId("ip-fallback").or(pop.locator(".chip", { hasText: "local model" }));
    await done.first().waitFor({ timeout: (BUDGET_S + 60) * 1000 });
    const seconds = (Date.now() - t0) / 1000;
    const text = ((await liveEl.textContent()) ?? "").trim();
    const fellBack = (await pop.getByTestId("ip-fallback").count()) > 0;
    const warning = fellBack ? ((await pop.getByTestId("ip-fallback").textContent()) ?? "").trim() : null;
    const r = { what, mode, seconds: Number(seconds.toFixed(1)), outcome: fellBack ? "template_fallback" : "rephrased", template, text, warning };
    if (fellBack) {
      assert.equal(text, template, `${what}: a fallback must show the template text unchanged`);
      assert.ok(warning.startsWith("Local model text not used, showing template text."), `${what}: warning label missing`);
      assert.equal(await pop.locator(".chip", { hasText: "template" }).count(), 1, `${what}: template chip missing`);
    } else {
      assert.notEqual(text, template, `${what}: rephrased text equals the template`);
      assert.deepEqual(numbers(text), numbers(template), `${what}: rephrase changed the numbers`);
      assert.equal(await pop.locator(".chip", { hasText: "local model" }).count(), 1, `${what}: local model chip missing`);
    }
    if (expect === "rejected") assert.ok(fellBack && /Rejected: the model (dropped or changed|added the figure|dropped the word)/.test(warning), `${what}: tampered figure was not rejected: ${warning}`);
    if (expect === "timeout") {
      assert.ok(fellBack && warning.includes(`timed out after ${BUDGET_S} s`), `${what}: no timeout warning: ${warning}`);
      assert.ok(seconds >= BUDGET_S - 1 && seconds < BUDGET_S + 30, `${what}: timeout took ${seconds} s`);
    }
    runs.push(r);
    console.log(`${what} [${mode}]: ${r.outcome} in ${r.seconds} s${warning ? ` (${warning})` : ""}`);
    return r;
  }

  await page.goto(h.WEB, { waitUntil: "domcontentloaded" });
  await page.getByText("12 of 12 nodes reporting").waitFor({ timeout: 60000 });
  await page.getByTestId("link-status").filter({ hasText: "Live" }).waitFor();
  const llm = await h.json("/api/llm");
  assert.equal(llm.selected, "ollama", `the local model is not selected: ${JSON.stringify(llm)}`);

  // ---- Demo A ----
  await page.getByLabel("Fault type").selectOption("congestion");
  await page.getByLabel("Node", { exact: true }).selectOption("upf_1");
  await page.getByLabel("Duration").selectOption("900");
  await page.getByRole("button", { name: "Inject fault" }).click();
  await page.getByTestId("incident-progress").getByText(/Action simulated|Escalated/).waitFor({ timeout: 180000 });
  await page.getByLabel("Reduce motion").check();

  // ---- Diagnosis: diagnosis card and confidence, real model ----
  await nav("Diagnosis");
  const card = page.getByTestId("diagnosis-card");
  await card.waitFor({ timeout: 30000 });
  await rephrase(card.getByTestId("info-diagnosis"), "diagnosis card");
  await page.screenshot({ path: join(evidence, "explain-llm-diagnosis.png") });
  await close();
  await rephrase(card.getByTestId("info-confidence"), "confidence");
  await page.screenshot({ path: join(evidence, "explain-llm-confidence.png") });
  await close();

  // ---- Intelligence > Forecast: time to breach, real model ----
  await nav("Intelligence");
  await page.getByRole("tab", { name: "Forecast" }).click();
  const fc = page.getByTestId("forecast");
  await fc.getByTestId("info-time_to_breach").waitFor({ timeout: 60000 });
  await rephrase(fc.getByTestId("info-time_to_breach"), "time to breach");
  await page.screenshot({ path: join(evidence, "explain-llm-time-to-breach.png") });
  await close();

  // ---- injected failure 1: the reply's first figure is changed -> rejected, template kept ----
  await nav("Diagnosis");
  await card.waitFor({ timeout: 30000 });
  mode = "tamper";
  await rephrase(card.getByTestId("info-confidence"), "confidence", "rejected");
  await page.screenshot({ path: join(evidence, "explain-llm-rejected.png") });
  await close();

  // ---- injected failure 2: no answer -> template kept after the 90 s budget ----
  mode = "hang";
  await rephrase(card.getByTestId("info-confidence"), "confidence", "timeout");
  await page.screenshot({ path: join(evidence, "explain-llm-timeout.png") });
  await close();
  mode = "pass";

  assert.deepEqual(errors, [], `page errors: ${errors.join("; ")}`);
  await browser.close();
  console.log(`PASS: ${runs.length} rephrase requests; real model ${MODEL}; screenshots docs/evidence/explain-llm-*.png; timings results/explain_llm.json`);
} catch (e) {
  failed = true;
  console.error("FAIL:", e);
} finally {
  writeFileSync(
    join(root, "results", "explain_llm.json"),
    JSON.stringify({ model: `ollama/${MODEL}`, budget_s: BUDGET_S, generated_at: new Date().toISOString(), passed: !failed, runs }, null, 2) + "\n",
  );
  h.stopAll();
  proxy.closeAllConnections();
  proxy.close();
  process.exit(failed ? 1 : 0);
}
