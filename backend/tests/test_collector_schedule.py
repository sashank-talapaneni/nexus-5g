"""The live collector must poll once in every interval slot. A skipped slot is a gap in every
node's window, which stops all scoring for 12 ticks.

Seen in a real lab run: no frame between 14:03:35 and 14:03:45."""

import asyncio
from types import SimpleNamespace

import pytest

from app import collector as collector_module
from app.collector import Collector
from app.schemas.enums import DataSource


class Stop(BaseException):
    pass


def slots_polled(monkeypatch, work_s: list[float], source: DataSource, n: int = 60) -> list[int]:
    """Run the real loop on a fake clock. A tick is stamped when its poll returns (like the
    Prometheus adapter, which floors `now` after collecting)."""
    clock = [1_000_000.3]
    slots: list[int] = []

    async def sleep(delay: float) -> None:
        assert delay > 0
        clock[0] += delay + 0.01  # a real sleep returns slightly late

    async def tick_once() -> None:
        clock[0] += work_s[len(slots) % len(work_s)]
        slots.append(int(clock[0] // 5))
        if len(slots) == n:
            raise Stop

    monkeypatch.setattr(collector_module.asyncio, "sleep", sleep)
    monkeypatch.setattr(collector_module.time, "time", lambda: clock[0])
    c = Collector(SimpleNamespace(interval_s=5.0, speed=1.0, source=source))
    monkeypatch.setattr(c, "tick_once", tick_once)
    with pytest.raises(Stop):
        asyncio.run(c._run())
    return slots


def test_live_polling_never_skips_or_repeats_a_slot_when_collection_takes_time(monkeypatch):
    slots = slots_polled(monkeypatch, [0.4, 1.8, 0.2, 0.9], DataSource.OPEN5GS_LIVE)
    assert [b - a for a, b in zip(slots, slots[1:], strict=False)] == [1] * (len(slots) - 1)
