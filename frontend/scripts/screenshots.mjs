// Playwright screenshots of all six pages at 1440 x 1100 (Stage 0B).
// Usage: start the app (npm run dev), then: npm run screenshots
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const base = process.env.BASE_URL ?? "http://127.0.0.1:5173";
const out = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "docs", "design", "screenshots");
mkdirSync(out, { recursive: true });

const inc = "?incident=INC-001";
const shots = [
  ["1-dashboard", `/${inc}`],
  ["1b-dashboard-healthy", "/"],
  ["2-topology", `/topology${inc}`],
  ["3-diagnosis", `/diagnosis${inc}`],
  ["3b-diagnosis-escalated", "/diagnosis?incident=INC-000"],
  ["4-intelligence", `/intelligence${inc}`],
  ["5-sources", `/sources${inc}`],
  ["6-audit", `/audit${inc}`],
];

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 1100 } });
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
page.on("pageerror", (e) => errors.push(String(e)));
for (const [name, path] of shots) {
  await page.goto(base + path, { waitUntil: "networkidle" });
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: join(out, `${name}.png`) });
  console.log("saved", name);
}
// Intelligence tabs switch on the client: capture the other three tabs as well.
await page.goto(`${base}/intelligence${inc}`, { waitUntil: "networkidle" });
for (const [tab, file] of [["Causal evidence", "4b-intelligence-causal"], ["Forecast", "4c-intelligence-forecast"], ["Provenance", "4d-intelligence-provenance"]]) {
  await page.getByRole("tab", { name: tab }).click();
  await page.screenshot({ path: join(out, `${file}.png`) });
}
await page.goto(`${base}/audit${inc}`, { waitUntil: "networkidle" });
await page.getByRole("tab", { name: "Live monitoring" }).click();
await page.screenshot({ path: join(out, "6b-audit-live.png") });
await browser.close();
if (errors.length) {
  console.error("Console errors:\n" + errors.join("\n"));
  process.exit(1);
}
