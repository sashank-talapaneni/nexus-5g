"""Run every quality check: ruff, pytest, and the frontend lint/test/build if present.

Usage: uv run --project backend python scripts/check.py   (or: python scripts/check.py)
"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


# T103: a global guard per step. The suite once stalled for over an hour with the CPU idle; now a
# step that runs past its limit is killed with its whole process tree and reported as a failure.
LIMIT_S = 900
PYTEST_LIMIT_S = 1800  # the suite takes about 5 min; each test also has its own 300 s timeout


def kill_tree(proc: subprocess.Popen) -> None:
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/pid", str(proc.pid), "/T", "/F"], capture_output=True)
    else:
        proc.kill()


def run(label: str, cmd: list[str], cwd: Path, limit_s: int = LIMIT_S) -> bool:
    print(f"\n=== {label}: {' '.join(cmd)}", flush=True)
    exe = shutil.which(cmd[0])
    if exe is None:
        print(f"FAILED: {cmd[0]} not found on PATH")
        return False
    t0 = time.monotonic()
    proc = subprocess.Popen([exe, *cmd[1:]], cwd=cwd)
    try:
        code = proc.wait(timeout=limit_s)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        proc.wait()
        print(f"\nFAILED: {label} ran past its {limit_s} s limit and was stopped")
        return False
    print(f"--- {label}: {time.monotonic() - t0:.0f} s", flush=True)
    return code == 0


def stay_awake() -> None:
    """T103: ask Windows not to idle into sleep or Modern Standby while the checks run.

    In Modern Standby Windows suspends desktop processes, so a running pytest stops at 0% CPU. The
    request ends with this process; closing the lid still sleeps.
    """
    if sys.platform == "win32":
        import ctypes

        es_continuous, es_system, es_display = 0x80000000, 0x00000001, 0x00000002
        ctypes.windll.kernel32.SetThreadExecutionState(es_continuous | es_system | es_display)


def main() -> int:
    results: dict[str, bool] = {}
    stay_awake()
    results["ruff check"] = run("ruff", ["uv", "run", "ruff", "check"], BACKEND)
    results["ruff format"] = run("ruff format", ["uv", "run", "ruff", "format", "--check"], BACKEND)
    results["pytest"] = run(
        "pytest", ["uv", "run", "pytest", "-q", "--durations=5"], BACKEND, PYTEST_LIMIT_S
    )

    if (FRONTEND / "package.json").exists():
        if not (FRONTEND / "node_modules").exists():
            results["npm ci"] = run("npm ci", ["npm", "ci"], FRONTEND)
        # T3: regenerating the API types must not change the committed file.
        gen = FRONTEND / "src" / "api" / "generated.ts"
        before = gen.read_bytes() if gen.exists() else b""
        ok = run("gen:api", ["npm", "run", "gen:api"], FRONTEND)

        # Compare without line endings: git may check out CRLF; the generator writes LF.
        def lf(b: bytes) -> bytes:
            return b.replace(bytes([13, 10]), bytes([10]))

        same = gen.exists() and lf(gen.read_bytes()) == lf(before)
        results["api types up to date"] = ok and same
        for name in ("lint", "test", "build"):
            pkg = (FRONTEND / "package.json").read_text(encoding="utf-8")
            if f'"{name}"' in pkg:
                args = ["npm", "run", name] if name != "test" else ["npm", "test", "--", "--run"]
                results[f"npm {name}"] = run(f"frontend {name}", args, FRONTEND)
    else:
        print("\n(no frontend/package.json yet, skipping frontend checks)")

    print("\n=== summary")
    for name, ok in results.items():
        print(f"{'PASS' if ok else 'FAIL'}  {name}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
