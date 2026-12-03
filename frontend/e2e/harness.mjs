// Shared helpers for the Stage 7b browser tests: start a private backend and Vite, wait, stop.
import { spawn, spawnSync } from "node:child_process";
import { mkdtempSync, openSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
export const root = join(here, "..", "..");
export const shots = join(root, "docs", "design", "screenshots");

export function createHarness({ apiPort, webPort, speed = "10", extraEnv = {} }) {
  const API = `http://127.0.0.1:${apiPort}`;
  const WEB = `http://127.0.0.1:${webPort}`;
  const tmp = mkdtempSync(join(tmpdir(), "nexus-e2e7b-"));
  const children = [];
  // E2E_LOG=<file> keeps the output of the backend and Vite for debugging a failed run
  const out = process.env.E2E_LOG ? openSync(process.env.E2E_LOG, "a") : "ignore";
  const start = (cmd, args, cwd, env) => {
    const p = spawn(cmd, args, { cwd, env: { ...process.env, ...env }, shell: true, stdio: ["ignore", out, out] });
    children.push(p);
  };
  const stopAll = () => {
    for (const p of children) {
      if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(p.pid), "/T", "/F"]);
      else p.kill();
    }
  };
  const waitFor = async (url, ms = 240000) => {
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
  };
  const startAll = async () => {
    start("uv", ["run", "python", "-m", "app.main"], join(root, "backend"), {
      PORT: String(apiPort),
      DATABASE_URL: `sqlite:///${join(tmp, "e2e.sqlite").replaceAll("\\", "/")}`,
      COLLECTOR_SPEED: speed,
      FRONTEND_ORIGINS: JSON.stringify([WEB]),
      LAB_AGENT_URL: "http://127.0.0.1:9",
      PROMETHEUS_URL: "http://127.0.0.1:9",
      LLM_PROVIDER: "offline", // a run opts in to the local model through extraEnv
      ...extraEnv,
    });
    start("npx", ["vite", "--host", "127.0.0.1", "--port", String(webPort), "--strictPort", "--bypass-lock"], join(root, "frontend"), {
      VITE_API_URL: API,
    });
    await waitFor(`${API}/api/health`);
    await waitFor(WEB);
  };
  const json = async (path) => (await fetch(API + path)).json();
  return { API, WEB, startAll, stopAll, json };
}
