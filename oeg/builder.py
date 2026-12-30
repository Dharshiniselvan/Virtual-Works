"""Build a NetworkX Operational Evidence Graph from a SimulationResult."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set

import networkx as nx

from oeg.evidence import EvidenceStore
from oeg.models import (
    EvidenceTier,
    OEGEdgeType,
    OEGNodeType,
    ProvenanceCategory,
)
from simulation.models.events import EventType, SimulationEvent
from simulation.models.results import SimulationResult

_FAILURE_PREFIX = "event:"
_SCENARIO_NODE_PREFIX = "scenario:"


def node_id_for_machine(machine_id: str) -> str:
    return f"machine:{machine_id}"


def node_id_for_stage(stage_id: str) -> str:
    return f"stage:{stage_id}"


def node_id_for_job(job_id: str) -> str:
    return f"job:{job_id}"


def node_id_for_operation(operation_id: str) -> str:
    return f"operation:{operation_id}"


def node_id_for_event(event_id: str) -> str:
    return f"{_FAILURE_PREFIX}{event_id}"


def node_id_for_risk(machine_id: str, time_step: int) -> str:
    return f"risk:{machine_id}:{time_step}"


def _classify_event_node(event: SimulationEvent) -> tuple[OEGNodeType, EvidenceTier, ProvenanceCategory]:
    if event.event_type == EventType.MACHINE_FAILURE:
        return (
            OEGNodeType.FAILURE_EVENT,
            EvidenceTier.DIRECT_EVENT,
            ProvenanceCategory.OBSERVED,
        )
    if event.event_type == EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL:
        return (
            OEGNodeType.COUNTERFACTUAL_SUPPRESSION,
            EvidenceTier.DERIVED_RELATIONSHIP,
            ProvenanceCategory.ASSUMPTION,
        )
    if event.event_type == EventType.ALERT_SUPPRESSED_POST_MAINTENANCE:
        return (
            OEGNodeType.SIMULATION_EVENT,
            EvidenceTier.DERIVED_RELATIONSHIP,
            ProvenanceCategory.ASSUMPTION,
        )
    if event.event_type in (
        EventType.MAINTENANCE_RECOMMENDED,
        EventType.MAINTENANCE_SCHEDULED,
        EventType.MAINTENANCE_START,
        EventType.MAINTENANCE_COMPLETION,
    ):
        prov = (
            ProvenanceCategory.RECOMMENDATION
            if event.event_type == EventType.MAINTENANCE_RECOMMENDED
            else ProvenanceCategory.SIMULATED_OUTCOME
        )
        return OEGNodeType.MAINTENANCE_EVENT, EvidenceTier.DIRECT_EVENT, prov
    if event.event_type in (EventType.REPAIR_START, EventType.REPAIR_COMPLETION):
        return (
            OEGNodeType.REPAIR_EVENT,
            EvidenceTier.DIRECT_EVENT,
            ProvenanceCategory.SIMULATED_OUTCOME,
        )
    if event.event_type == EventType.MATERIAL_SHORTAGE:
        return (
            OEGNodeType.MATERIAL_SHORTAGE,
            EvidenceTier.OBSERVED_CONSEQUENCE,
            ProvenanceCategory.SIMULATED_OUTCOME,
        )
    if event.event_type == EventType.PRODUCTION_DELAY:
        return (
            OEGNodeType.PRODUCTION_DELAY,
            EvidenceTier.OBSERVED_CONSEQUENCE,
            ProvenanceCategory.SIMULATED_OUTCOME,
        )
    if event.event_type == EventType.RISK_WARNING:
        return (
            OEGNodeType.RISK_SIGNAL,
            EvidenceTier.UNCERTAIN_EXPLANATION,
            ProvenanceCategory.MODEL_OUTPUT,
        )
    return (
        OEGNodeType.SIMULATION_EVENT,
        EvidenceTier.DIRECT_EVENT,
        ProvenanceCategory.SIMULATED_OUTCOME,
    )


def build_oeg_from_simulation(result: SimulationResult) -> nx.MultiDiGraph:
    """Construct an evidence-grounded NetworkX ``MultiDiGraph`` from ``SimulationResult``.

    Strictly enforces:
    - All nodes and edges are derived from actual ``SimulationResult`` records.
    - No causal edges are created solely from temporal proximity.
    - Uses ``EVALUATED_BY`` (never ``VALIDATED_BY``).
    - Preserves ``EvidenceStore`` in ``graph.graph["evidence_store"]``.
    """
    graph = nx.MultiDiGraph()
    store = EvidenceStore()
    scenario_id = result.scenario_metadata.scenario_id
    strategy_name = result.scenario_metadata.strategy_name

    graph.graph["scenario_id"] = scenario_id
    graph.graph["strategy_name"] = strategy_name
    graph.graph["evidence_store"] = store

    def ensure_node(
        nid: str,
        *,
        node_type: OEGNodeType,
        label: str,
        tier: EvidenceTier,
        provenance: ProvenanceCategory,
        timestamp: Optional[str] = None,
        attributes: Optional[Dict[str, Any]] = None,
        evidence_id: Optional[str] = None,
    ) -> None:
        if nid not in graph:
            graph.add_node(
                nid,
                node_id=nid,
                node_type=node_type.value,
                label=label,
                tier=tier.value,
                provenance=provenance.value,
                timestamp=timestamp,
                attributes=attributes or {},
                evidence_ids=[evidence_id] if evidence_id else [],
            )
        elif evidence_id and evidence_id not in graph.nodes[nid]["evidence_ids"]:
            graph.nodes[nid]["evidence_ids"].append(evidence_id)

    def add_edge_with_evidence(
        src: str,
        dst: str,
        *,
        relationship: OEGEdgeType,
        tier: EvidenceTier,
        provenance: ProvenanceCategory,
        supporting_event_ids: List[str],
        timestamp: str,
        source_name: str,
        rationale: str,
        confidence: Optional[float] = None,
    ) -> None:
        if not supporting_event_ids and relationship in (
            OEGEdgeType.CAUSED_BY,
            OEGEdgeType.INTERRUPTED,
            OEGEdgeType.PROPAGATED_TO,
            OEGEdgeType.DELAYED,
            OEGEdgeType.AFFECTED,
        ):
            raise ValueError(
                f"Causal/impact edge {relationship.value} ({src} -> {dst}) requires "
                "explicit supporting_event_ids."
            )
        ev_item = store.add(
            source=source_name,
            timestamp=timestamp,
            related_entity=f"{src}->{dst}",
            evidence_type=relationship.value,
            supporting_event=", ".join(supporting_event_ids)
            if supporting_event_ids
            else rationale,
            tier=tier,
            provenance=provenance,
            confidence=confidence,
            details={"rationale": rationale},
        )
        # Avoid exact duplicate edges with the same relationship and supporting events
        for _, _, existing in graph.out_edges(src, data=True):
            if (
                existing.get("target_id") == dst
                and existing.get("relationship") == relationship.value
                and set(existing.get("supporting_event_ids", []))
                == set(supporting_event_ids)
            ):
                return

        graph.add_edge(
            src,
            dst,
            source_id=src,
            target_id=dst,
            relationship=relationship.value,
            tier=tier.value,
            provenance=provenance.value,
            supporting_event_ids=list(supporting_event_ids),
            evidence_ids=[ev_item.evidence_id],
            confidence=confidence,
            rationale=rationale,
        )

    # 1. Scenario Evaluation root node
    scenario_nid = f"{_SCENARIO_NODE_PREFIX}{scenario_id}"
    sc_ev = store.add(
        source="simulation_engine",
        timestamp=result.scenario_metadata.end_time,
        related_entity=scenario_id,
        evidence_type="ScenarioEvaluation",
        supporting_event=result.scenario_metadata.execution_status,
        tier=EvidenceTier.OBSERVED_CONSEQUENCE,
        provenance=ProvenanceCategory.SIMULATED_OUTCOME,
        confidence=1.0,
    )
    ensure_node(
        scenario_nid,
        node_type=OEGNodeType.SCENARIO_EVALUATION,
        label=f"{scenario_id} ({strategy_name})",
        tier=EvidenceTier.OBSERVED_CONSEQUENCE,
        provenance=ProvenanceCategory.SIMULATED_OUTCOME,
        timestamp=result.scenario_metadata.end_time,
        attributes=result.metrics.model_dump(),
        evidence_id=sc_ev.evidence_id,
    )

    # 2. Structural Production Nodes (Stages, Machines, Jobs)
    ordered_stages = result.production_config.ordered_stage_ids()
    for stage in result.production_config.stages:
        st_ev = store.add(
            source="production_config",
            timestamp=result.scenario_metadata.start_time,
            related_entity=stage.stage_id,
            evidence_type="StageDefinition",
            supporting_event=stage.name,
            tier=EvidenceTier.DIRECT_EVENT,
            provenance=ProvenanceCategory.ASSUMPTION,
            confidence=1.0,
        )
        ensure_node(
            node_id_for_stage(stage.stage_id),
            node_type=OEGNodeType.PRODUCTION_STAGE,
            label=stage.name,
            tier=EvidenceTier.DIRECT_EVENT,
            provenance=ProvenanceCategory.ASSUMPTION,
            timestamp=result.scenario_metadata.start_time,
            attributes={"stage_id": stage.stage_id, "sequence_order": stage.sequence_order},
            evidence_id=st_ev.evidence_id,
        )

    for idx in range(len(ordered_stages) - 1):
        add_edge_with_evidence(
            node_id_for_stage(ordered_stages[idx]),
            node_id_for_stage(ordered_stages[idx + 1]),
            relationship=OEGEdgeType.ASSOCIATED_WITH,
            tier=EvidenceTier.DIRECT_EVENT,
            provenance=ProvenanceCategory.ASSUMPTION,
            supporting_event_ids=[],
            timestamp=result.scenario_metadata.start_time,
            source_name="production_config",
            rationale="Configured sequential stage flow",
            confidence=1.0,
        )

    for m_out in result.machines:
        m_ev = store.add(
            source="simulation_engine",
            timestamp=result.scenario_metadata.end_time,
            related_entity=m_out.machine_id,
            evidence_type="MachineOutcome",
            supporting_event=m_out.current_state.value,
            tier=EvidenceTier.OBSERVED_CONSEQUENCE,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            confidence=1.0,
        )
        m_nid = node_id_for_machine(m_out.machine_id)
        ensure_node(
            m_nid,
            node_type=OEGNodeType.MACHINE,
            label=m_out.machine_id,
            tier=EvidenceTier.OBSERVED_CONSEQUENCE,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            timestamp=result.scenario_metadata.end_time,
            attributes={
                "machine_id": m_out.machine_id,
                "stage_id": m_out.stage_id,
                "utilization": m_out.utilization,
                "planned_maintenance_downtime_hours": m_out.planned_maintenance_downtime_hours,
                "unexpected_failure_downtime_hours": m_out.unexpected_failure_downtime_hours,
            },
            evidence_id=m_ev.evidence_id,
        )
        add_edge_with_evidence(
            m_nid,
            node_id_for_stage(m_out.stage_id),
            relationship=OEGEdgeType.ASSOCIATED_WITH,
            tier=EvidenceTier.DIRECT_EVENT,
            provenance=ProvenanceCategory.ASSUMPTION,
            supporting_event_ids=[],
            timestamp=result.scenario_metadata.start_time,
            source_name="production_config",
            rationale="Machine assigned to production stage",
            confidence=1.0,
        )
        add_edge_with_evidence(
            m_nid,
            scenario_nid,
            relationship=OEGEdgeType.EVALUATED_BY,
            tier=EvidenceTier.DERIVED_RELATIONSHIP,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            supporting_event_ids=[],
            timestamp=result.scenario_metadata.end_time,
            source_name="simulation_engine",
            rationale="Machine metrics evaluated in simulation scenario",
            confidence=1.0,
        )

    for j_out in result.jobs:
        j_ev = store.add(
            source="simulation_engine",
            timestamp=j_out.completion_timestamp or result.scenario_metadata.end_time,
            related_entity=j_out.job_id,
            evidence_type="JobOutcome",
            supporting_event=j_out.job_status.value,
            tier=EvidenceTier.OBSERVED_CONSEQUENCE,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            confidence=1.0,
        )
        j_nid = node_id_for_job(j_out.job_id)
        ensure_node(
            j_nid,
            node_type=OEGNodeType.JOB,
            label=f"{j_out.job_id} ({j_out.product_id})",
            tier=EvidenceTier.OBSERVED_CONSEQUENCE,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            timestamp=j_out.completion_timestamp or result.scenario_metadata.end_time,
            attributes={
                "job_id": j_out.job_id,
                "status": j_out.job_status.value,
                "completed": j_out.completed,
                "delay_hours": j_out.delay_hours,
                "delay_reasons": j_out.delay_reasons,
            },
            evidence_id=j_ev.evidence_id,
        )
        add_edge_with_evidence(
            j_nid,
            scenario_nid,
            relationship=OEGEdgeType.EVALUATED_BY,
            tier=EvidenceTier.DERIVED_RELATIONSHIP,
            provenance=ProvenanceCategory.SIMULATED_OUTCOME,
            supporting_event_ids=[],
            timestamp=result.scenario_metadata.end_time,
            source_name="simulation_engine",
            rationale="Job execution evaluated in simulation scenario",
            confidence=1.0,
        )

    # 3. Event nodes and explicit causal / operational edges
    events_by_id: Dict[str, SimulationEvent] = {e.event_id: e for e in result.events}
    known_operations: Set[str] = set()

    for ev in result.events:
        node_type, tier, prov = _classify_event_node(ev)
        ev_item = store.add(
            source=ev.source.value,
            timestamp=ev.timestamp,
            related_entity=ev.machine_id or ev.job_id or ev.stage_id or ev.event_id,
            evidence_type=ev.event_type.value,
            supporting_event=ev.event_id,
            tier=tier,
            provenance=prov,
            confidence=ev.metadata.get("risk_score")
            if ev.event_type == EventType.RISK_WARNING
            else 1.0,
            details=ev.metadata,
        )
        ev_nid = node_id_for_event(ev.event_id)
        ensure_node(
            ev_nid,
            node_type=node_type,
            label=f"{ev.event_type.value} ({ev.event_id})",
            tier=tier,
            provenance=prov,
            timestamp=ev.timestamp,
            attributes={
                "event_id": ev.event_id,
                "event_type": ev.event_type.value,
                "time_step": ev.time_step,
                "machine_id": ev.machine_id,
                "job_id": ev.job_id,
                "operation_id": ev.operation_id,
                "stage_id": ev.stage_id,
                "description": ev.description,
                "metadata": ev.metadata,
            },
            evidence_id=ev_item.evidence_id,
        )

        # Ensure Operation node if referenced
        if ev.operation_id:
            op_nid = node_id_for_operation(ev.operation_id)
            if op_nid not in known_operations:
                known_operations.add(op_nid)
                op_ev = store.add(
                    source="simulation_engine",
                    timestamp=ev.timestamp,
                    related_entity=ev.operation_id,
                    evidence_type="OperationReference",
                    supporting_event=ev.event_id,
                    tier=EvidenceTier.DIRECT_EVENT,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    confidence=1.0,
                )
                ensure_node(
                    op_nid,
                    node_type=OEGNodeType.OPERATION,
                    label=ev.operation_id,
                    tier=EvidenceTier.DIRECT_EVENT,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    timestamp=ev.timestamp,
                    attributes={
                        "operation_id": ev.operation_id,
                        "job_id": ev.job_id,
                        "stage_id": ev.stage_id,
                    },
                    evidence_id=op_ev.evidence_id,
                )
                if ev.job_id:
                    add_edge_with_evidence(
                        op_nid,
                        node_id_for_job(ev.job_id),
                        relationship=OEGEdgeType.ASSOCIATED_WITH,
                        tier=EvidenceTier.DIRECT_EVENT,
                        provenance=ProvenanceCategory.ASSUMPTION,
                        supporting_event_ids=[ev.event_id],
                        timestamp=ev.timestamp,
                        source_name="simulation_engine",
                        rationale="Operation belongs to job route",
                        confidence=1.0,
                    )
                if ev.stage_id:
                    add_edge_with_evidence(
                        op_nid,
                        node_id_for_stage(ev.stage_id),
                        relationship=OEGEdgeType.ASSOCIATED_WITH,
                        tier=EvidenceTier.DIRECT_EVENT,
                        provenance=ProvenanceCategory.ASSUMPTION,
                        supporting_event_ids=[ev.event_id],
                        timestamp=ev.timestamp,
                        source_name="simulation_engine",
                        rationale="Operation executes at production stage",
                        confidence=1.0,
                    )

        # Link event to entities based strictly on event semantics
        if ev.event_type == EventType.RISK_WARNING and ev.machine_id:
            # Probabilistic signal: ASSOCIATED_WITH (never causal!)
            add_edge_with_evidence(
                ev_nid,
                node_id_for_machine(ev.machine_id),
                relationship=OEGEdgeType.ASSOCIATED_WITH,
                tier=EvidenceTier.UNCERTAIN_EXPLANATION,
                provenance=ProvenanceCategory.MODEL_OUTPUT,
                supporting_event_ids=[ev.event_id],
                timestamp=ev.timestamp,
                source_name=ev.source.value,
                rationale="Model risk warning associated with machine (probabilistic, non-causal)",
                confidence=float(ev.metadata.get("risk_score", 0.5)),
            )

        elif ev.event_type in (
            EventType.MACHINE_FAILURE,
            EventType.MAINTENANCE_START,
            EventType.MAINTENANCE_COMPLETION,
            EventType.REPAIR_START,
            EventType.REPAIR_COMPLETION,
            EventType.MAINTENANCE_RECOMMENDED,
            EventType.MAINTENANCE_SCHEDULED,
        ):
            if ev.machine_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_machine(ev.machine_id),
                    relationship=OEGEdgeType.OCCURRED_ON,
                    tier=EvidenceTier.DIRECT_EVENT,
                    provenance=prov,
                    supporting_event_ids=[ev.event_id],
                    timestamp=ev.timestamp,
                    source_name=ev.source.value,
                    rationale=f"{ev.event_type.value} occurred directly on {ev.machine_id}",
                    confidence=1.0,
                )
            if ev.event_type == EventType.MACHINE_FAILURE and ev.operation_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_operation(ev.operation_id),
                    relationship=OEGEdgeType.INTERRUPTED,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale="Failure interrupted active operation on machine",
                    confidence=1.0,
                )
            if ev.event_type == EventType.MACHINE_FAILURE and ev.job_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_job(ev.job_id),
                    relationship=OEGEdgeType.AFFECTED,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale="Failure directly affected active job",
                    confidence=1.0,
                )

        elif ev.event_type == EventType.OPERATION_INTERRUPTED:
            if ev.operation_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_operation(ev.operation_id),
                    relationship=OEGEdgeType.INTERRUPTED,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id] + ev.causal_event_ids,
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale="Operation interrupted during execution",
                    confidence=1.0,
                )
            if ev.job_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_job(ev.job_id),
                    relationship=OEGEdgeType.AFFECTED,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id] + ev.causal_event_ids,
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale="Job affected by interrupted operation",
                    confidence=1.0,
                )

        elif ev.event_type in (EventType.MATERIAL_SHORTAGE, EventType.PRODUCTION_DELAY):
            rel = (
                OEGEdgeType.DELAYED
                if ev.event_type == EventType.PRODUCTION_DELAY
                else OEGEdgeType.AFFECTED
            )
            if ev.operation_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_operation(ev.operation_id),
                    relationship=rel,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id] + ev.causal_event_ids,
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=ev.description,
                    confidence=1.0,
                )
            if ev.job_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_job(ev.job_id),
                    relationship=rel,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id] + ev.causal_event_ids,
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=ev.description,
                    confidence=1.0,
                )
            if ev.stage_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_stage(ev.stage_id),
                    relationship=OEGEdgeType.AFFECTED,
                    tier=EvidenceTier.OBSERVED_CONSEQUENCE,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[ev.event_id] + ev.causal_event_ids,
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=ev.description,
                    confidence=1.0,
                )

        elif ev.event_type == EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL:
            if ev.machine_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_machine(ev.machine_id),
                    relationship=OEGEdgeType.OCCURRED_ON,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.ASSUMPTION,
                    supporting_event_ids=[ev.event_id],
                    timestamp=ev.timestamp,
                    source_name=ev.source.value,
                    rationale="Counterfactual suppression recorded on machine under explicit prevention assumption",
                    confidence=None,
                )

        elif ev.event_type == EventType.ALERT_SUPPRESSED_POST_MAINTENANCE:
            if ev.machine_id:
                add_edge_with_evidence(
                    ev_nid,
                    node_id_for_machine(ev.machine_id),
                    relationship=OEGEdgeType.OCCURRED_ON,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.ASSUMPTION,
                    supporting_event_ids=[ev.event_id],
                    timestamp=ev.timestamp,
                    source_name=ev.source.value,
                    rationale="Post-maintenance alert suppression applied on machine while preserving raw risk signal",
                    confidence=None,
                )

        elif ev.machine_id:
            add_edge_with_evidence(
                ev_nid,
                node_id_for_machine(ev.machine_id),
                relationship=OEGEdgeType.OCCURRED_ON,
                tier=EvidenceTier.DIRECT_EVENT,
                provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                supporting_event_ids=[ev.event_id],
                timestamp=ev.timestamp,
                source_name=ev.source.value,
                rationale=ev.description,
                confidence=1.0,
            )

        # Explicit upstream causal & propagation links (ONLY from simulator causal_event_ids)
        _disruption_target_types = {
            EventType.OPERATION_INTERRUPTED,
            EventType.MATERIAL_SHORTAGE,
            EventType.PRODUCTION_DELAY,
            EventType.MACHINE_IDLE_WAIT,
        }
        _disruption_source_types = {
            EventType.MACHINE_FAILURE,
            EventType.MAINTENANCE_START,
            EventType.OPERATION_INTERRUPTED,
            EventType.MATERIAL_SHORTAGE,
            EventType.PRODUCTION_DELAY,
            EventType.MACHINE_IDLE_WAIT,
        }
        _recovery_target_types = {
            EventType.REPAIR_START,
            EventType.REPAIR_COMPLETION,
            EventType.MAINTENANCE_COMPLETION,
        }
        for cause_id in ev.causal_event_ids:
            if cause_id not in events_by_id:
                continue
            cause_ev = events_by_id[cause_id]
            cause_nid = node_id_for_event(cause_id)
            if cause_nid not in graph:
                continue

            if ev.event_type in _disruption_target_types and (
                cause_ev.event_type in _disruption_source_types
                or (
                    ev.event_type == EventType.PRODUCTION_DELAY
                    and cause_ev.event_type == EventType.OPERATION_COMPLETION
                )
            ):
                add_edge_with_evidence(
                    ev_nid,
                    cause_nid,
                    relationship=OEGEdgeType.CAUSED_BY,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[cause_id, ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=f"Disruption consequence {ev.event_id} caused by {cause_id}",
                    confidence=1.0,
                )
                add_edge_with_evidence(
                    cause_nid,
                    ev_nid,
                    relationship=OEGEdgeType.PROPAGATED_TO,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[cause_id, ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=f"Disruption propagated from {cause_id} to {ev.event_id}",
                    confidence=1.0,
                )
            elif ev.event_type in (
                EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL,
                EventType.ALERT_SUPPRESSED_POST_MAINTENANCE,
            ):
                add_edge_with_evidence(
                    ev_nid,
                    cause_nid,
                    relationship=OEGEdgeType.CAUSED_BY,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.ASSUMPTION,
                    supporting_event_ids=[cause_id, ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=(
                        f"Post-maintenance counterfactual handling {ev.event_id} "
                        f"linked to executed maintenance completion {cause_id}"
                    ),
                    confidence=None,
                )
            elif ev.event_type in _recovery_target_types:
                add_edge_with_evidence(
                    ev_nid,
                    cause_nid,
                    relationship=OEGEdgeType.CAUSED_BY,
                    tier=EvidenceTier.DERIVED_RELATIONSHIP,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[cause_id, ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=f"Recovery event {ev.event_id} triggered by {cause_id}",
                    confidence=1.0,
                )
            else:
                add_edge_with_evidence(
                    cause_nid,
                    ev_nid,
                    relationship=OEGEdgeType.ASSOCIATED_WITH,
                    tier=EvidenceTier.DIRECT_EVENT,
                    provenance=ProvenanceCategory.SIMULATED_OUTCOME,
                    supporting_event_ids=[cause_id, ev.event_id],
                    timestamp=ev.timestamp,
                    source_name="simulation_engine",
                    rationale=f"Operational sequence link from {cause_id} to {ev.event_id}",
                    confidence=1.0,
                )

    # 4. Also add non-warning RiskSignalSnapshot nodes if present and not already emitted
    emitted_risk_keys = {
        (e.machine_id, e.time_step)
        for e in result.events
        if e.event_type == EventType.RISK_WARNING and e.machine_id is not None
    }
    for snap in result.risk_signals_observed:
        if (snap.machine_id, snap.time_step) in emitted_risk_keys:
            continue
        r_nid = node_id_for_risk(snap.machine_id, snap.time_step)
        r_ev = store.add(
            source=snap.source,
            timestamp=snap.timestamp,
            related_entity=snap.machine_id,
            evidence_type="RiskSignalObservation",
            supporting_event=f"risk_score={snap.risk_score:.6f}",
            tier=EvidenceTier.UNCERTAIN_EXPLANATION,
            provenance=ProvenanceCategory.MODEL_OUTPUT,
            confidence=snap.risk_score,
            details=snap.model_dump(),
        )
        ensure_node(
            r_nid,
            node_type=OEGNodeType.RISK_SIGNAL,
            label=f"RiskSignal {snap.machine_id} @ step {snap.time_step}",
            tier=EvidenceTier.UNCERTAIN_EXPLANATION,
            provenance=ProvenanceCategory.MODEL_OUTPUT,
            timestamp=snap.timestamp,
            attributes=snap.model_dump(),
            evidence_id=r_ev.evidence_id,
        )
        m_nid = node_id_for_machine(snap.machine_id)
        if m_nid in graph:
            add_edge_with_evidence(
                r_nid,
                m_nid,
                relationship=OEGEdgeType.ASSOCIATED_WITH,
                tier=EvidenceTier.UNCERTAIN_EXPLANATION,
                provenance=ProvenanceCategory.MODEL_OUTPUT,
                supporting_event_ids=[],
                timestamp=snap.timestamp,
                source_name=snap.source,
                rationale="Observed RiskSignal associated with machine",
                confidence=snap.risk_score,
            )

    return graph
