"""Structured JSON export for the Operational Evidence Graph."""

from __future__ import annotations

from typing import Any, Dict, List

import networkx as nx

from oeg.evidence import EvidenceStore
from oeg.models import (
    EvidenceTier,
    OEGEdge,
    OEGEdgeType,
    OEGExport,
    OEGNode,
    OEGNodeType,
    ProvenanceCategory,
)


def export_oeg_to_model(graph: nx.MultiDiGraph) -> OEGExport:
    """Convert a NetworkX OEG into a validated Pydantic ``OEGExport``."""
    store: EvidenceStore = graph.graph["evidence_store"]

    nodes: List[OEGNode] = []
    for nid, data in sorted(graph.nodes(data=True), key=lambda item: item[0]):
        nodes.append(
            OEGNode(
                node_id=nid,
                node_type=OEGNodeType(data["node_type"]),
                label=data["label"],
                tier=EvidenceTier(data["tier"]),
                provenance=ProvenanceCategory(data["provenance"]),
                timestamp=data.get("timestamp"),
                attributes=data.get("attributes", {}),
                evidence_ids=list(data.get("evidence_ids", [])),
            )
        )

    edges: List[OEGEdge] = []
    for src, dst, _key, data in sorted(
        graph.edges(keys=True, data=True),
        key=lambda e: (e[0], e[1], e[3].get("relationship", "")),
    ):
        edges.append(
            OEGEdge(
                source_id=src,
                target_id=dst,
                relationship=OEGEdgeType(data["relationship"]),
                tier=EvidenceTier(data["tier"]),
                provenance=ProvenanceCategory(data["provenance"]),
                supporting_event_ids=list(data.get("supporting_event_ids", [])),
                evidence_ids=list(data.get("evidence_ids", [])),
                confidence=data.get("confidence"),
                rationale=data.get("rationale", ""),
            )
        )

    node_type_counts: Dict[str, int] = {}
    for n in nodes:
        node_type_counts[n.node_type.value] = node_type_counts.get(n.node_type.value, 0) + 1

    edge_type_counts: Dict[str, int] = {}
    for e in edges:
        edge_type_counts[e.relationship.value] = (
            edge_type_counts.get(e.relationship.value, 0) + 1
        )

    return OEGExport(
        scenario_id=str(graph.graph.get("scenario_id", "")),
        strategy_name=str(graph.graph.get("strategy_name", "")),
        nodes=nodes,
        edges=edges,
        evidence_items=store.all_items(),
        summary={
            "node_count": len(nodes),
            "edge_count": len(edges),
            "evidence_count": len(store.all_items()),
            "node_type_counts": node_type_counts,
            "edge_type_counts": edge_type_counts,
        },
    )


def export_oeg_to_dict(graph: nx.MultiDiGraph) -> Dict[str, Any]:
    """Export OEG as a plain JSON-compatible dictionary."""
    return export_oeg_to_model(graph).model_dump()


def export_oeg_to_json(graph: nx.MultiDiGraph, *, indent: int = 2) -> str:
    """Export OEG as a structured JSON string."""
    return export_oeg_to_model(graph).model_dump_json(indent=indent)
