"""Approved action catalogue: effect assumptions, recommendations and blast radius (T10, T44)."""

from ..config_loader import ActionSpec, EffectsConfig
from ..schemas.enums import ActionName, FaultType, NodeType
from ..topology.graph import DependencyGraph


class ActionCatalogue:
    def __init__(self, cfg: EffectsConfig, graph: DependencyGraph) -> None:
        self.cfg = cfg
        self.graph = graph

    def spec(self, action: ActionName) -> ActionSpec:
        return self.cfg.actions[action]

    def recommend(self, fault: FaultType, node_type: NodeType) -> ActionName:
        return self.cfg.recommendations[fault][node_type]

    def valid_for(self, action: ActionName, fault: FaultType | None) -> bool:
        return fault is not None and fault in self.cfg.actions[action].valid_for

    def affected_nodes(self, action: ActionName, node_id: str) -> list[str]:
        """Nodes the action would touch, read from the topology, not from a flag on the incident.

        `downstream` scope: the target plus everything that depends on it. The router fabric is
        symmetric, so a router action reaches the other routers and every slice behind them.
        """
        nodes = {node_id}
        if self.spec(action).blast_scope == "downstream":
            nodes |= set(self.graph.downstream(node_id))
        return sorted(nodes)

    def blast_radius(self, action: ActionName, node_id: str) -> int:
        return len(self.affected_nodes(action, node_id))
