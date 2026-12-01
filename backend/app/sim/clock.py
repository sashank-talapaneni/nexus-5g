"""The simulator's own clock (T30). Time is start + tick * interval, never the wall clock."""

from datetime import UTC, datetime, timedelta

SIM_START = datetime(2026, 1, 1, 0, 0, 0, tzinfo=UTC)


class SimClock:
    def __init__(self, start: datetime = SIM_START, interval_s: float = 5.0) -> None:
        if start.tzinfo is None:
            raise ValueError("clock start must be timezone-aware UTC")
        self.start = start.astimezone(UTC)
        self.interval_s = interval_s
        self.tick = 0

    def time_at(self, tick: int) -> datetime:
        return self.start + timedelta(seconds=tick * self.interval_s)

    def now(self) -> datetime:
        return self.time_at(self.tick)

    def advance(self) -> None:
        self.tick += 1
