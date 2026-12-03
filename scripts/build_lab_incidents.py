"""Turn the recorded lab sessions into knowledge-graph incidents (T84).

Only faulted sessions of the train, validation and calibration splits are used; test sessions are
held out for the benchmark. Symptoms are what the injected node actually showed: the median
deviation from its quiet baseline while the fault ran.

Run:  cd backend; uv run python ../scripts/build_lab_incidents.py
Writes config/lab_incidents.json.
"""

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config_loader import load_scoring, load_topology  # noqa: E402
from app.detect.engine import DetectionEngine  # noqa: E402
from app.diagnosis.context import phrase  # noqa: E402
from app.diagnosis.graphrag import LabIncident, LabIncidentFile, parse_symptom  # noqa: E402
from app.diagnosis.providers import FAULT_LABEL  # noqa: E402
from app.lab.dataset import INTERVAL_S, load_split  # noqa: E402
from app.schemas.enums import DataSource  # noqa: E402
from app.topology.graph import DependencyGraph  # noqa: E402

SPLITS = ("train", "val", "calibration")


def main() -> None:
    topology, cfg = load_topology(), load_scoring()
    graph = DependencyGraph(topology)
    out: list[LabIncident] = []
    for split in SPLITS:
        for s in load_split(ROOT / "data" / "lab", split, topology):
            if s.truth is None:
                continue
            node = s.truth.node_id
            engine = DetectionEngine(
                graph, cfg, interval_s=INTERVAL_S, source=DataSource.OPEN5GS_RECORDED
            )
            zs: dict[str, list[float]] = {}
            for t, frames in enumerate(s.frames):
                engine.process_tick(frames)
                if s.active[t] and t > s.start:
                    for m in engine.node_evidence(node):
                        if m.z is not None:
                            zs.setdefault(m.metric, []).append(m.z)
            med = {m: float(np.median(v)) for m, v in zs.items()}
            # every measured metric, "normal" ones included: what stayed normal also tells
            # faults apart. Graph symptom edges are made only from the abnormal phrases.
            symptoms = [phrase(m, z) for m, z in sorted(med.items(), key=lambda kv: -abs(kv[1]))]
            if not any(abs(z) >= 3 and parse_symptom(phrase(m, z)) for m, z in med.items()):
                print(f"{s.id}: the injected node showed no symptom at |z| >= 3; skipped")
                continue
            fault = s.truth.fault_type
            out.append(
                LabIncident(
                    id=s.id,
                    title=f"Lab {FAULT_LABEL[fault]} on {node}",
                    fault_type=fault,
                    component_types=[graph.types[node]],
                    symptoms=symptoms,
                    node_id=node,
                    session=s.id,
                    split=split,
                    severity=s.truth.severity,
                )
            )
    doc = LabIncidentFile(
        version=1,
        note="Real lab faults with ground truth (train, validation and calibration splits only; "
        "test sessions are held out). Built by scripts/build_lab_incidents.py.",
        incidents=sorted(out, key=lambda i: i.id),
    )
    path = ROOT / "config" / "lab_incidents.json"
    path.write_text(json.dumps(doc.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8")
    print(f"wrote {len(out)} lab incidents to {path}")


if __name__ == "__main__":
    main()
