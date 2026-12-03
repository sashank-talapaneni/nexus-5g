"""Background collector: poll the source adapter, ingest, broadcast.

`interval_s` is simulated time between frames. Real waiting is `interval_s / speed`, so a speed
of 100 makes a run 100x faster, and `tick_once` lets tests advance without sleeping at all.
"""

import asyncio
import logging
from typing import TYPE_CHECKING

from .ingest.open5gs import SourceUnavailable
from .ingest.service import IngestResult

if TYPE_CHECKING:
    from .runtime import Runtime

import time

log = logging.getLogger("nexus.collector")


class Collector:
    def __init__(self, runtime: "Runtime") -> None:
        self.rt = runtime
        self._task: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def _poll_and_ingest(self) -> IngestResult:
        adapter = self.rt.adapter
        if adapter is None:
            return IngestResult()
        try:
            with self.rt.lock:
                raws = adapter.poll()
        except SourceUnavailable as e:
            # T62: an unreachable source yields no frames. It is never replaced by synthetic data.
            log.warning("source unavailable: %s", e)
            return IngestResult()
        return self.rt.ingestion.ingest(raws)

    async def tick_once(self) -> IngestResult:
        result = await asyncio.to_thread(self._poll_and_ingest)
        if result.accepted:
            self.rt.last_tick_wall = time.monotonic()
            self.rt.tick_times.append(self.rt.last_tick_wall)
            await self.rt.publish(result.accepted)
            await self.rt.detect(result.accepted)
        return result

    async def _run(self) -> None:
        while True:
            try:
                await self.tick_once()
            except Exception:  # noqa: BLE001  keep collecting after a bad tick
                log.exception("collector tick failed")
            await asyncio.sleep(self.rt.interval_s / max(self.rt.speed, 1e-6))

    def start(self) -> None:
        if not self.running:
            self._task = asyncio.create_task(self._run(), name="collector")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
