"""Traversal and evidence query functions for the Operational Evidence Graph."""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Optional, Set, Tuple

import networkx as nx

from oeg.builder import (
    node_id_for_event,
    node_id_for_job,
    node_id_for_machine,
)
from oeg.evidence import EvidenceStore
from oeg.models import (
    AffectedImpactSummary,
    EvidenceItem,
    OEGEdgeType,
    OEGNodeType,
    PropagationPath,
)

_IMPACT_EDGE_TYPES = {
    OEGEdgeType.OCCURRED_ON.value,
    OEGEdgeType.AFFECTED.value,
    OEGEdgeType.INTERRUPTED.value,
    OEGEdgeType.DELAYED.value,
    OEGEdgeType.PROPAGATED_TO.value,
}


def _resolve_node_id(graph: nx.MultiDiGraph, identifier: str, prefix: str) -> str:
    if identifier in graph:
        return identifier
    candidate = f"{prefix}{identifier}"
    if candidate in graph:
        return candidate
    raise KeyError(f"Node {identifier!r} (or {candidate!r}) not found in OEG.")


def get_machine_evidence(
    graph: nx.MultiDiGraph, machine_id: str
) -> Dict[str, Any]:
    """Retrieve all nodes, edges, and evidence items directly linked to ``machine_id``."""
    m_nid = _resolve_node_id(graph, machine_id, "machine:")
    store: EvidenceStore = graph.graph["evidence_store"]

    connected_nodes: List[Dict[str, Any]] = [dict(graph.nodes[m_nid])]
    related_edges: List[Dict[str, Any]] = []
    evidence_ids: Set[str] = set(graph.nodes[m_nid].get("evidence_ids", []))

    for src, dst, _key, data in graph.in_edges(m_nid, keys=True, data=True):
        connected_nodes.append(dict(graph.nodes[src]))
        related_edges.append(dict(data))
        evidence_ids.update(data.get("evidence_ids", []))
        evidence_ids.update(graph.nodes[src].get("evidence_ids", []))

    for src, dst, _key, data in graph.out_edges(m_nid, keys=True, data=True):
        connected_nodes.append(dict(graph.nodes[dst]))
        related_edges.append(dict(data))
        evidence_ids.update(data.get("evidence_ids", []))

    items: List[EvidenceItem] = [store.get(eid) for eid in sorted(evidence_ids)]
    return {
        "machine_id": machine_id,
        "machine_node_id": m_nid,
        "nodes": connected_nodes,
        "edges": related_edges,
        "evidence_items": [item.model_dump() for item in items],
    }


def get_job_evidence(graph: nx.MultiDiGraph, job_id: str) -> Dict[str, Any]:
    """Retrieve all nodes, edges, and evidence items linked to ``job_id``."""
    j_nid = _resolve_node_id(graph, job_id, "job:")
    store: EvidenceStore = graph.graph["evidence_store"]

    seen_nodes: Set[str] = {j_nid}
    related_edges: List[Dict[str, Any]] = []
    evidence_ids: Set[str] = set(graph.nodes[j_nid].get("evidence_ids", []))

    for src, _dst, _key, data in graph.in_edges(j_nid, keys=True, data=True):
        seen_nodes.add(src)
        related_edges.append(dict(data))
        evidence_ids.update(data.get("evidence_ids", []))
        evidence_ids.update(graph.nodes[src].get("evidence_ids", []))
        # Also include causal predecessors of operation/event nodes impacting this job
        for c_src, _c_dst, _c_key, c_data in graph.in_edges(src, keys=True, data=True):
            if c_data.get("relationship") in _IMPACT_EDGE_TYPES:
                seen_nodes.add(c_src)
                related_edges.append(dict(c_data))
                evidence_ids.update(c_data.get("evidence_ids", []))
                evidence_ids.update(graph.nodes[c_src].get("evidence_ids", []))

    for _src, dst, _key, data in graph.out_edges(j_nid, keys=True, data=True):
        seen_nodes.add(dst)
        related_edges.append(dict(data))
        evidence_ids.update(data.get("evidence_ids", []))

    items: List[EvidenceItem] = [store.get(eid) for eid in sorted(evidence_ids)]
    return {
        "job_id": job_id,
        "job_node_id": j_nid,
        "nodes": [dict(graph.nodes[nid]) for nid in sorted(seen_nodes)],
        "edges": related_edges,
        "evidence_items": [item.model_dump() for item in items],
    }


def get_supporting_events_for_edge(
    graph: nx.MultiDiGraph,
    source_id: str,
    target_id: str,
    relationship: Optional[str] = None,
) -> List[str]:
    """Return supporting simulation event IDs backing relationship(s) between two nodes."""
    if not graph.has_edge(source_id, target_id):
        return []
    event_ids: List[str] = []
    edge_dict = graph.get_edge_data(source_id, target_id) or {}
    for data in edge_dict.values():
        if relationship is None or data.get("relationship") == relationship:
            for eid in data.get("supporting_event_ids", []):
                if eid not in event_ids:
                    event_ids.append(eid)
    return event_ids


def get_propagation_paths(
    graph: nx.MultiDiGraph,
    disruption_id: str,
) -> List[PropagationPath]:
    """Trace all forward disruption propagation paths from ``disruption_id``."""
    start_nid = _resolve_node_id(graph, disruption_id, "event:")
    paths: List[PropagationPath] = []
    queue: deque[Tuple[str, List[str], List[str], List[str]]] = deque(
        [(start_nid, [start_nid], [], [])]
    )
    visited_states: Set[Tuple[str, str]] = set()

    while queue:
        cur, node_path, rels, ev_ids = queue.popleft()
        expanded = False
        for _src, dst, _key, data in graph.out_edges(cur, keys=True, data=True):
            rel = data.get("relationship", "")
            if rel not in _IMPACT_EDGE_TYPES:
                continue
            if dst in node_path:
                continue
            state_key = (dst, rel)
            if state_key in visited_states and len(node_path) > 1:
                # Allow distinct paths to leaf entities, avoid combinatorial explosion
                pass
            visited_states.add(state_key)
            expanded = True
            next_ev = list(ev_ids)
            for eid in data.get("supporting_event_ids", []):
                if eid not in next_ev:
                    next_ev.append(eid)
            new_nodes = node_path + [dst]
            new_rels = rels + [rel]
            paths.append(
                PropagationPath(
                    source_node_id=start_nid,
                    target_node_id=dst,
                    node_path=new_nodes,
                    edge_relationships=new_rels,
                    supporting_event_ids=next_ev,
                )
            )
            # Continue propagating through event/shortage/delay/operation nodes
            dst_type = graph.nodes[dst].get("node_type")
            if dst_type in (
                OEGNodeType.FAILURE_EVENT.value,
                OEGNodeType.MATERIAL_SHORTAGE.value,
                OEGNodeType.PRODUCTION_DELAY.value,
                OEGNodeType.SIMULATION_EVENT.value,
                OEGNodeType.OPERATION.value,
            ):
                queue.append((dst, new_nodes, new_rels, next_ev))
        _ = expanded
    return paths


def trace_disruption_impact(
    graph: nx.MultiDiGraph,
    disruption_id: str,
) -> AffectedImpactSummary:
    """Trace downstream impact and affected entities for a single disruption."""
    start_nid = _resolve_node_id(graph, disruption_id, "event:")
    paths = get_propagation_paths(graph, start_nid)

    machines: Set[str] = set()
    operations: Set[str] = set()
    jobs: Set[str] = set()
    stages: Set[str] = set()
    shortages: Set[str] = set()
    delays: Set[str] = set()

    for path in paths:
        target = path.target_node_id
        ndata = graph.nodes[target]
        ntype = ndata.get("node_type")
        attrs = ndata.get("attributes", {})
        if ntype == OEGNodeType.MACHINE.value:
            machines.add(attrs.get("machine_id", target))
        elif ntype == OEGNodeType.OPERATION.value:
            operations.add(attrs.get("operation_id", target))
            if attrs.get("job_id"):
                jobs.add(attrs["job_id"])
            if attrs.get("stage_id"):
                stages.add(attrs["stage_id"])
        elif ntype == OEGNodeType.JOB.value:
            jobs.add(attrs.get("job_id", target))
        elif ntype == OEGNodeType.PRODUCTION_STAGE.value:
            stages.add(attrs.get("stage_id", target))
        elif ntype == OEGNodeType.MATERIAL_SHORTAGE.value:
            shortages.add(attrs.get("event_id", target))
            if attrs.get("stage_id"):
                stages.add(attrs["stage_id"])
        elif ntype == OEGNodeType.PRODUCTION_DELAY.value:
            delays.add(attrs.get("event_id", target))
            if attrs.get("stage_id"):
                stages.add(attrs["stage_id"])

    return AffectedImpactSummary(
        disruption_ids=[start_nid],
        affected_machines=sorted(machines),
        affected_operations=sorted(operations),
        affected_jobs=sorted(jobs),
        affected_stages=sorted(stages),
        material_shortages=sorted(shortages),
        production_delays=sorted(delays),
        propagation_paths=paths,
    )


def calculate_affected_jobs_and_stages(
    graph: nx.MultiDiGraph,
    disruption_id: Optional[str] = None,
) -> AffectedImpactSummary:
    """Calculate affected jobs and stages for one disruption or all failures in OEG."""
    if disruption_id is not None:
        return trace_disruption_impact(graph, disruption_id)

    failure_nodes = [
        nid
        for nid, data in graph.nodes(data=True)
        if data.get("node_type") == OEGNodeType.FAILURE_EVENT.value
    ]
    machines: Set[str] = set()
    operations: Set[str] = set()
    jobs: Set[str] = set()
    stages: Set[str] = set()
    shortages: Set[str] = set()
    delays: Set[str] = set()
    all_paths: List[PropagationPath] = []

    for fnid in failure_nodes:
        sub = trace_disruption_impact(graph, fnid)
        machines.update(sub.affected_machines)
        operations.update(sub.affected_operations)
        jobs.update(sub.affected_jobs)
        stages.update(sub.affected_stages)
        shortages.update(sub.material_shortages)
        delays.update(sub.production_delays)
        all_paths.extend(sub.propagation_paths)

    return AffectedImpactSummary(
        disruption_ids=sorted(failure_nodes),
        affected_machines=sorted(machines),
        affected_operations=sorted(operations),
        affected_jobs=sorted(jobs),
        affected_stages=sorted(stages),
        material_shortages=sorted(shortages),
        production_delays=sorted(delays),
        propagation_paths=all_paths,
    )
