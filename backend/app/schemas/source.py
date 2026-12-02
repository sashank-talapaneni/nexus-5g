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
    offer_fallback: bool = False  # the active source is down: the UI offers to switch to simulation
    placeholder: bool = False  # recorded session is a generated placeholder, not a real capture
    selectable: bool = False  # can be made the active source from the UI


class SwitchRequest(ApiModel):
    source: DataSource
    fallback: bool = False  # true when switching to simulation because Open5GS was unavailable
