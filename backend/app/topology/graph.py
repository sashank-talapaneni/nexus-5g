"""Topology as a property graph in SQLite, plus a pure in-memory view for the detection engine.

Edges in `config/topology.json` point in the direction traffic flows (gnb -> router -> upf -> app),
which is also the dependency direction: a node depends on whatever sits upstream of it. Router
fabric links are symmetric. `PropertyGraph` stores nodes and edges in SQLite and answers
bounded-hop neighbourhood queries with a recursive CTE; `DependencyGraph` is the same graph in
memory (used per tick by localisation, and in tests to check the SQL).
"""

from collections import deque
from dataclasses import dataclass

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from ..config_loader import Topology
from ..models import GraphEdgeRow, GraphNodeRow
from ..schemas.detect import DependencyPath, Neighbourhood
from ..schemas.enums import NodeType
from ..schemas.graph import GraphNeighbour

FABRIC = "router_fabric"

Route = tuple[int, list[str], str, list[str]]  # hops, path, dirs, kinds


def classify_relationship(dirs: str, path: list[str]) -> str:
    """dirs: one char per hop, 'd' downstream, 'u' upstream, 'f' fabric."""
    if "f" in dirs:
        return "shared router fabric"
    if set(dirs) == {"d"}:
        return "downstream"
    if set(dirs) == {"u"}:
        return "upstream"
    return f"related via {path[1]}" if len(path) > 2 else "related"


@dataclass(frozen=True)
class _Step:
    dst: str
    kind: str
    dir: str


class DependencyGraph:
    """In-memory view. Pure Python, no I/O."""

    def __init__(self, topology: Topology) -> None:
        self.topology = topology
        self.types = {n.id: n.type for n in topology.nodes}
        self.slices = {n.id: n.slice_id for n in topology.nodes}
        self.adj: dict[str, list[_Step]] = {n.id: [] for n in topology.nodes}
        for e in topology.edges:
            if e.kind == FABRIC:
                self.adj[e.source].append(_Step(e.target, e.kind, "f"))
                self.adj[e.target].append(_Step(e.source, e.kind, "f"))
            else:
                self.adj[e.source].append(_Step(e.target, e.kind, "d"))
                self.adj[e.target].append(_Step(e.source, e.kind, "u"))
        for steps in self.adj.values():
            steps.sort(key=lambda s: s.dst)
        self._down: dict[str, frozenset[str]] = {}
        self._up: dict[str, frozenset[str]] = {}

    def hops(self, a: str, b: str) -> int | None:
        if a == b:
            return 0
        seen = {a}
        queue: deque[tuple[str, int]] = deque([(a, 0)])
        while queue:
            cur, d = queue.popleft()
            for s in self.adj[cur]:
                if s.dst == b:
                    return d + 1
                if s.dst not in seen:
                    seen.add(s.dst)
                    queue.append((s.dst, d + 1))
        return None

    def _reach(self, start: str, allowed: str) -> frozenset[str]:
        seen = {start}
        queue = deque([start])
        while queue:
            cur = queue.popleft()
            for s in self.adj[cur]:
                if s.dir in allowed and s.dst not in seen:
                    seen.add(s.dst)
                    queue.append(s.dst)
        seen.discard(start)
        return frozenset(seen)

    def downstream(self, node: str) -> frozenset[str]:
        """Nodes reachable following the traffic direction (fabric links count both ways)."""
        if node not in self._down:
            self._down[node] = self._reach(node, "df")
        return self._down[node]

    def upstream(self, node: str) -> frozenset[str]:
        if node not in self._up:
            self._up[node] = self._reach(node, "uf")
        return self._up[node]

    def neighbourhood(self, node: str, max_hops: int) -> dict[str, Route]:
        """node -> shortest route. Ties are broken by path order, exactly as the SQL does."""
        best: dict[str, Route] = {}
        queue: deque[tuple[str, list[str], str, list[str]]] = deque([(node, [node], "", [])])
        while queue:
            cur, path, dirs, kinds = queue.popleft()
            if len(path) - 1 >= max_hops:
                continue
            for s in self.adj[cur]:
                if s.dst in path:
                    continue
                npath, ndirs, nkinds = [*path, s.dst], dirs + s.dir, [*kinds, s.kind]
                cand: Route = (len(npath) - 1, npath, ndirs, nkinds)
                if s.dst not in best or (cand[0], ",".join(npath)) < (
                    best[s.dst][0],
                    ",".join(best[s.dst][1]),
                ):
                    best[s.dst] = cand
                queue.append((s.dst, npath, ndirs, nkinds))
        return best


class PropertyGraph:
    """SQLite property graph (graph_nodes, graph_edges) with CTE neighbourhood queries."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def load(self, topology: Topology) -> None:
        """Replace the stored graph with the topology (idempotent)."""
        self.session.execute(delete(GraphEdgeRow))
        self.session.execute(delete(GraphNodeRow))
        for n in topology.nodes:
            self.session.add(
                GraphNodeRow(id=n.id, node_type=n.type.value, slice_id=n.slice_id, props={})
            )
        self.session.flush()
        for e in topology.edges:
            self.session.add(
                GraphEdgeRow(
                    source=e.source,
                    target=e.target,
                    kind=e.kind,
                    directed=e.kind != FABRIC,
                    props={},
                )
            )
        self.session.commit()

    _QUERY = text(
        """
        WITH RECURSIVE trav(src, dst, kind, dir) AS (
            SELECT source, target, kind, CASE WHEN directed THEN 'd' ELSE 'f' END FROM graph_edges
            UNION ALL
            SELECT target, source, kind, CASE WHEN directed THEN 'u' ELSE 'f' END FROM graph_edges
        ),
        walk(node, hops, path, dirs, kinds) AS (
            SELECT :start, 0, ',' || :start || ',', '', ''
            UNION ALL
            SELECT t.dst, w.hops + 1, w.path || t.dst || ',', w.dirs || t.dir,
                   w.kinds || t.kind || ','
            FROM walk w JOIN trav t ON t.src = w.node
            WHERE w.hops < :max_hops AND instr(w.path, ',' || t.dst || ',') = 0
        )
        SELECT node, hops, path, dirs, kinds FROM walk WHERE hops > 0
        ORDER BY node, hops, path
        """
    )

    def neighbourhood(
        self, node_id: str, max_hops: int = 2, risks: dict[str, float] | None = None
    ) -> Neighbourhood:
        types = {r.id: NodeType(r.node_type) for r in self.session.scalars(select(GraphNodeRow))}
        if node_id not in types:
            raise KeyError(node_id)
        rows = self.session.execute(self._QUERY, {"start": node_id, "max_hops": max_hops}).all()
        best: dict[str, Route] = {}
        for node, hops, path, dirs, kinds in rows:  # ordered, so the first row per node wins
            if node not in best:
                best[node] = (
                    hops,
                    [p for p in path.split(",") if p],
                    dirs,
                    [k for k in kinds.split(",") if k],
                )
        neighbours, paths = [], []
        for node, (hops, path, dirs, kinds) in sorted(
            best.items(), key=lambda kv: (kv[1][0], kv[0])
        ):
            neighbours.append(
                GraphNeighbour(
                    node_id=node,
                    node_type=types[node],
                    relationship=classify_relationship(dirs, path),
                    hops=hops,
                    risk=(risks or {}).get(node),
                    path=path,
                )
            )
            paths.append(DependencyPath(target=node, nodes=path, kinds=kinds, hops=hops))
        return Neighbourhood(node_id=node_id, max_hops=max_hops, neighbours=neighbours, paths=paths)
