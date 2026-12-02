"""Clean-clone test: prove the README alone reproduces Demo A from a fresh clone.

Run:   python scripts/clean_clone_test.py        (or powershell -File scripts\\clean_clone_test.ps1)

1. `git clone --local` this repository (committed HEAD only, so uncommitted files cannot help) into a new
   temporary folder.
2. Run the commands in the README "Install" code block, exactly as written (the `git clone` and `cd` lines
   are replaced by step 1). Nothing else is installed or configured.
3. Start both apps with the README "Run" command (`python scripts/dev.py`).
4. Run the README headless Demo A (`scripts/demo.py demo_a`) and assert the incident ended in a permitted,
   simulated action with a stored audit record, via the API.
5. Stop everything, write results/clean_clone.json (commit, date, steps, seconds) and exit 0 or 1.
Ports 8000 and 5173 (the README defaults) must be free.
"""

import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000"
WEB = "http://127.0.0.1:5173"
steps: list[dict] = []


def readme_block(text: str, heading: str) -> list[str]:
    m = re.search(rf"^## {heading}\s*\n+```powershell\n(.*?)```", text, re.S | re.M)
    if not m:
        raise SystemExit(f"README has no '## {heading}' powershell block")
    return [ln for ln in m.group(1).splitlines() if ln.strip()]


def port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def ps(command: str, cwd: Path, name: str, timeout: int = 1800) -> subprocess.CompletedProcess:
    t0 = time.time()
    wrapped = f"$ErrorActionPreference='Stop'; {command}; if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) {{ exit $LASTEXITCODE }}"
    print(f"[{name}] {command}", flush=True)
    p = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", wrapped],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    steps.append({"step": name, "command": command, "ok": p.returncode == 0, "seconds": round(time.time() - t0, 1)})
    if p.returncode != 0:
        print(p.stdout[-2000:], p.stderr[-2000:], sep="\n")
    return p


def wait(url: str, secs: int = 180) -> bool:
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            if urllib.request.urlopen(url, timeout=3).status == 200:
                return True
        except Exception:
            time.sleep(1)
    return False


def kill_tree(p: subprocess.Popen) -> None:
    subprocess.run(["taskkill", "/pid", str(p.pid), "/T", "/F"], capture_output=True)


def main() -> int:
    for port in (8000, 5173):
        if not port_free(port):
            print(f"Port {port} is in use. Stop your dev servers first (the README uses the default ports).")
            return 1
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    tmp = Path(tempfile.mkdtemp(prefix="nexus-clean-"))
    clone = tmp / "nexus-5g"
    ok = False
    dev: subprocess.Popen | None = None
    detail = ""
    try:
        subprocess.run(["git", "clone", "--local", "--quiet", str(ROOT), str(clone)], check=True)
        steps.append({"step": "clone", "command": f"git clone {ROOT} (HEAD {head[:8]})", "ok": True, "seconds": 0})
        readme = (clone / "README.md").read_text(encoding="utf-8")
        install = [ln for ln in readme_block(readme, "Install") if not ln.startswith(("git clone", "cd nexus-5g"))]
        for ln in install:
            cmd = ln.split("   #")[0].strip()
            if ps(cmd, clone, "install").returncode != 0:
                detail = f"README install step failed: {cmd}"
                return 1
        run_cmd = readme_block(readme, "Run")[0].strip()
        print(f"[run] {run_cmd}", flush=True)
        assert run_cmd == "python scripts/dev.py", run_cmd
        dev = subprocess.Popen(
            ["python", "scripts/dev.py"], cwd=clone, stdout=open(tmp / "dev.log", "w"), stderr=subprocess.STDOUT
        )
        if not wait(f"{API}/api/health") or not wait(WEB):
            detail = "apps did not start from the README command; see " + str(tmp / "dev.log")
            return 1
        steps.append({"step": "start", "command": run_cmd, "ok": True, "seconds": 0})
        # let the simulator finish its warm-up pre-roll, then Demo A exactly as the README says
        demo = re.search(r"`(uv run --project backend python scripts/demo.py demo_a)`", readme)
        if not demo:
            detail = "README does not document the headless Demo A command"
            return 1
        p = ps(demo.group(1), clone, "demo_a")
        print(p.stdout)
        if p.returncode != 0 or "PERMITTED" not in p.stdout or "PASS" not in p.stdout:
            detail = "Demo A did not end PASS and PERMITTED"
            return 1
        decisions = json.load(urllib.request.urlopen(f"{API}/api/audit/decisions"))["decisions"]
        good = [d for d in decisions if d["decision"] == "permitted" and (d.get("simulation") or {}).get("simulated") is True]
        if not good:
            detail = "no permitted, simulated audit record in the API"
            return 1
        detail = f"{good[0]['id']} {good[0]['action']} permitted and simulated, audit record stored"
        ok = True
        return 0
    finally:
        if dev:
            kill_tree(dev)
        time.sleep(2)
        out = {
            "date": datetime.now(UTC).isoformat(timespec="seconds"),
            "commit": head,
            "passed": ok,
            "detail": detail,
            "steps": steps,
        }
        (ROOT / "results").mkdir(exist_ok=True)
        (ROOT / "results" / "clean_clone.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
        print(("PASS: " if ok else "FAIL: ") + detail)
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
