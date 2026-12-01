"""Start the backend (and the frontend if frontend/ has a package.json). Cross-platform (T16).

Usage: python scripts/dev.py
Stops both when you press Ctrl+C.
"""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def load_env() -> dict[str, str]:
    env = dict(os.environ)
    # Real environment wins, then .env; .env.example only supplies HOST and PORT defaults.
    for name in (".env", ".env.example"):
        path = ROOT / name
        if path.exists():
            for line in path.read_text(encoding="utf-8-sig").splitlines():
                if "=" in line and not line.lstrip().startswith("#"):
                    k, v = line.split("=", 1)
                    if name == ".env" or k.strip() in ("HOST", "PORT"):
                        env.setdefault(k.strip(), v.strip())
    return env


def need(tool: str) -> str:
    exe = shutil.which(tool)
    if exe is None:
        sys.exit(f"'{tool}' was not found on PATH. Install it and try again.")
    return exe


def main() -> int:
    env = load_env()
    host = env.get("HOST", "127.0.0.1")
    port = env.get("PORT", "8000")
    uv = need("uv")
    procs: list[subprocess.Popen] = []

    print("Applying database migrations...")
    subprocess.run([uv, "run", "alembic", "upgrade", "head"], cwd=BACKEND, check=True)

    procs.append(subprocess.Popen([uv, "run", "python", "-m", "app.main"], cwd=BACKEND, env=env))
    print(f"\nBackend:  http://{host}:{port}   (health: http://{host}:{port}/api/health)")

    if (FRONTEND / "package.json").exists():
        npm = need("npm")
        if not (FRONTEND / "node_modules").exists():
            subprocess.run([npm, "ci"], cwd=FRONTEND, check=True)
        procs.append(subprocess.Popen([npm, "run", "dev"], cwd=FRONTEND, env=env))
        print("Frontend: http://127.0.0.1:5173   (open this one; try ?incident=INC-001)")
    else:
        print("Frontend: not created yet (arrives in Stage 0B)")

    print("\nPress Ctrl+C to stop.\n")
    try:
        while all(p.poll() is None for p in procs):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            if p.poll() is None:
                p.terminate()
        for p in procs:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
    return 0


if __name__ == "__main__":
    sys.exit(main())
