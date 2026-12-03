"""Start, stop and check the lab from the app.

The only place the backend starts a process (T28, Stage 9): a fixed table of three scripts in
scripts/lab, run with a fixed argument list and no shell. Nothing from a request reaches the command
line; the request only picks one of the three keys.
"""

import logging
import subprocess
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from ..schemas.common import utcnow
from ..schemas.lab import LabJob
from ..settings import REPO_ROOT

log = logging.getLogger("nexus.lab")

SCRIPT_DIR = REPO_ROOT / "scripts" / "lab"
SCRIPTS = {"start": "up.ps1", "stop": "down.ps1", "check": "check_lab.ps1"}
TIMEOUT_S = 900
TAIL_LINES = 14


def command_for(action: str) -> list[str]:
    script = SCRIPTS[action]  # KeyError for anything not allow-listed
    return [
        "powershell",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT_DIR / script),
    ]


def _run_script(argv: list[str], log_path: Path) -> int:
    with log_path.open("wb") as fh:
        return subprocess.run(  # noqa: S603  fixed argv from command_for, no shell
            argv, stdout=fh, stderr=subprocess.STDOUT, timeout=TIMEOUT_S, check=False
        ).returncode


class LabControl:
    def __init__(self, runner: Callable[[list[str], Path], int] = _run_script) -> None:
        self._runner = runner
        self._lock = threading.Lock()
        self._job: LabJob | None = None
        self._log: Path | None = None

    def start(self, action: str) -> LabJob:
        argv = command_for(action)
        with self._lock:
            if self._job is not None and self._job.running:
                raise RuntimeError(f"'{self._job.action}' is still running; wait for it to finish")
            self._log = Path(tempfile.gettempdir()) / f"nexus-lab-{action}.log"
            self._job = LabJob(action=action, running=True, started_at=utcnow())
        threading.Thread(target=self._work, args=(argv, self._log), daemon=True).start()
        return self.job()

    def _work(self, argv: list[str], log_path: Path) -> None:
        try:
            code = self._runner(argv, log_path)
        except (OSError, subprocess.TimeoutExpired) as e:
            log.warning("lab script failed: %s", e)
            log_path.write_text(f"{type(e).__name__}: {e}\n", encoding="utf-8")
            code = 1
        with self._lock:
            self._job = self._job.model_copy(
                update={"running": False, "finished_at": utcnow(), "exit_code": code}
            )

    def job(self) -> LabJob | None:
        with self._lock:
            job, path = self._job, self._log
        if job is None or path is None:
            return None
        try:
            raw = path.read_bytes()
        except OSError:
            raw = b""
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8"
        text = raw.decode(encoding, errors="replace").replace("\x00", "")
        lines = [ln.rstrip() for ln in text.splitlines() if ln.strip()]
        return job.model_copy(update={"output": lines[-TAIL_LINES:]})
