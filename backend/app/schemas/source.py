from .common import ApiModel, UtcDatetime
from .enums import DataSource, SourceHealth


class SourceStatus(ApiModel):
    source: DataSource
    label: str  # "Simulation data", "Open5GS live", ...
    health: SourceHealth
    active: bool
    last_frame_at: UtcDatetime | None = None
    detail: str | None = None
    fallback_active: bool = False  # true means the data is NOT live telemetry
