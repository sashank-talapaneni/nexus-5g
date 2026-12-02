"""Incident knowledge base and deterministic retrieval (T9, T24).

Embeddings are token hashing: lowercase word unigrams and bigrams are hashed (blake2b, stable across
processes and machines) into a fixed number of buckets with a +/- sign, weighted 1 + log(count) and
L2-normalised. Similarity is the cosine of two such vectors. There is no model, no network and no
FAISS, so the same query always returns the same ranking.
"""

import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
from pydantic import Field

from ..schemas.common import ApiModel
from ..schemas.diagnosis import SimilarIncident
from ..schemas.enums import ActionName, FaultType, NodeType
from ..settings import get_settings

DIM = 512
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    {"a", "an", "the", "of", "and", "to", "in", "on", "at", "by", "for", "with", "was", "is"}
)


class KbIncident(ApiModel):
    id: str
    title: str
    fault_type: FaultType
    description: str
    component_types: list[NodeType]
    symptoms: list[str]
    known_cause: str
    action: ActionName
    corrective_action: str
    synthetic: bool = True


class KbFile(ApiModel):
    version: int
    note: str
    incidents: list[KbIncident] = Field(min_length=1)


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower().replace("_", " ")) if t not in _STOP]


def _bucket(token: str) -> tuple[int, float]:
    h = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    n = int.from_bytes(h, "big")
    return n % DIM, 1.0 if (n >> 40) & 1 else -1.0


def embed(text: str) -> np.ndarray:
    toks = tokens(text)
    grams = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:], strict=False)]
    counts: dict[str, int] = {}
    for g in grams:
        counts[g] = counts.get(g, 0) + 1
    vec = np.zeros(DIM)
    for g, c in counts.items():
        i, sign = _bucket(g)
        vec[i] += sign * (1.0 + math.log(c))
    norm = float(np.linalg.norm(vec))
    return vec / norm if norm > 0 else vec


def incident_text(inc: KbIncident) -> str:
    comps = " ".join(f"component {c.value}" for c in inc.component_types)
    return f"{inc.title}. {comps}. " + ". ".join(inc.symptoms) + f". {inc.description}"


def load_kb(path: Path | None = None) -> list[KbIncident]:
    path = path or get_settings().config_dir / "incidents.json"
    return KbFile.model_validate(json.loads(path.read_text(encoding="utf-8"))).incidents


class KnowledgeBase:
    def __init__(self, incidents: list[KbIncident] | None = None) -> None:
        self.incidents = incidents if incidents is not None else load_kb()
        self._matrix = np.vstack([embed(incident_text(i)) for i in self.incidents])

    def search(self, query: str, k: int = 3) -> list[tuple[KbIncident, float]]:
        """Top-k by cosine similarity. Ties are broken by id so the order is stable."""
        sims = self._matrix @ embed(query)
        order = sorted(
            range(len(self.incidents)),
            key=lambda i: (-round(float(sims[i]), 9), self.incidents[i].id),
        )
        return [(self.incidents[i], max(0.0, min(1.0, float(sims[i])))) for i in order[:k]]

    def similar(self, query: str, k: int = 3) -> list[SimilarIncident]:
        return [
            SimilarIncident(kb_id=i.id, title=i.title, match=round(m, 3))
            for i, m in self.search(query, k)
        ]

    def get(self, kb_id: str) -> KbIncident | None:
        return next((i for i in self.incidents if i.id == kb_id), None)
