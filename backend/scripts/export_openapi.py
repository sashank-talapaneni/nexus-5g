"""Export the OpenAPI schema to backend/openapi.json (input for `npm run gen:api`, T3).

Schemas that no endpoint uses yet are attached to components so the generated TS types
include every contract model from day one.
"""

import json
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from pydantic import TypeAdapter  # noqa: E402

from app import schemas  # noqa: E402
from app.main import create_app  # noqa: E402
from app.schemas import api as _api  # noqa: E402,F401
from app.schemas import detect as _detect  # noqa: E402,F401

app = create_app(runtime=False)

CONTRACT_MODELS = [
    schemas.TelemetryFrame,
    schemas.Prediction,
    schemas.Alert,
    schemas.Incident,
    schemas.GraphContext,
    schemas.Diagnosis,
    schemas.SafetyCheck,
    schemas.SafetyResult,
    schemas.ActionSimulation,
    schemas.AuditEvent,
    schemas.SourceStatus,
    schemas.Forecast,
    schemas.api.HelloMessage,
    schemas.api.FramesMessage,
    schemas.api.EventMessage,
    schemas.api.PredictionsMessage,
    schemas.api.AlertMessage,
    schemas.api.IncidentMessage,
    schemas.detect.RankedCandidate,
    schemas.detect.Localisation,
    schemas.detect.NodeDetail,
    schemas.detect.Neighbourhood,
    schemas.simulation.GroundTruth,
]


def build_schema() -> dict:
    spec = app.openapi()
    components = spec.setdefault("components", {}).setdefault("schemas", {})
    for model in CONTRACT_MODELS:
        js = TypeAdapter(model).json_schema(ref_template="#/components/schemas/{model}")
        defs = js.pop("$defs", {})
        components.update(defs)
        components[model.__name__] = js
    return spec


def main() -> None:
    out = BACKEND / "openapi.json"
    out.write_text(json.dumps(build_schema(), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
