"""Run every quality check: ruff, pytest, and the frontend lint/test/build if present.

Usage: uv run --project backend python scripts/check.py   (or: python scripts/check.py)
"""

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def run(label: str, cmd: list[str], cwd: Path) -> bool:
    print(f"\n=== {label}: {' '.join(cmd)}", flush=True)
    exe = shutil.which(cmd[0])
    if exe is None:
        print(f"FAILED: {cmd[0]} not found on PATH")
        return False
    return subprocess.run([exe, *cmd[1:]], cwd=cwd).returncode == 0


def main() -> int:
    results: dict[str, bool] = {}
    results["ruff check"] = run("ruff", ["uv", "run", "ruff", "check"], BACKEND)
    results["ruff format"] = run("ruff format", ["uv", "run", "ruff", "format", "--check"], BACKEND)
    results["pytest"] = run("pytest", ["uv", "run", "pytest", "-q"], BACKEND)

    if (FRONTEND / "package.json").exists():
        if not (FRONTEND / "node_modules").exists():
            results["npm ci"] = run("npm ci", ["npm", "ci"], FRONTEND)
        # T3: regenerating the API types must not change the committed file.
        gen = FRONTEND / "src" / "api" / "generated.ts"
        before = gen.read_bytes() if gen.exists() else b""
        ok = run("gen:api", ["npm", "run", "gen:api"], FRONTEND)
        results["api types up to date"] = ok and gen.exists() and gen.read_bytes() == before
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
