"""Pydantic models for Operational Evidence Graph (OEG) nodes, edges, and evidence."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class OEGNodeType(str, Enum):
    """Supported OEG node categories (Section 12)."""

    MACHINE = "Machine"
    PRODUCTION_STAGE = "ProductionStage"
    JOB = "Job"
    OPERATION = "Operation"
    FAILURE_EVENT = "FailureEvent"
    COUNTERFACTUAL_SUPPRESSION = "CounterfactualSuppression"
    MAINTENANCE_EVENT = "MaintenanceEvent"
    REPAIR_EVENT = "RepairEvent"
    MATERIAL_SHORTAGE = "MaterialShortage"
    PRODUCTION_DELAY = "ProductionDelay"
    RISK_SIGNAL = "RiskSignal"
    SIMULATION_EVENT = "SimulationEvent"
    SCENARIO_EVALUATION = "ScenarioEvaluation"


class OEGEdgeType(str, Enum):
    """Supported OEG relationship types (Section 12).

    Note: Uses ``EVALUATED_BY`` rather than ``VALIDATED_BY``.
    """

    OCCURRED_ON = "OCCURRED_ON"
    AFFECTED = "AFFECTED"
    INTERRUPTED = "INTERRUPTED"
    DELAYED = "DELAYED"
    PROPAGATED_TO = "PROPAGATED_TO"
    CAUSED_BY = "CAUSED_BY"
    ASSOCIATED_WITH = "ASSOCIATED_WITH"
    EVALUATED_BY = "EVALUATED_BY"


class EvidenceTier(str, Enum):
    """Epistemic distinction required by Section 12."""

    DIRECT_EVENT = "direct_operational_event"
    OBSERVED_CONSEQUENCE = "observed_consequence"
    DERIVED_RELATIONSHIP = "derived_relationship"
    UNCERTAIN_EXPLANATION = "uncertain_explanation"


class ProvenanceCategory(str, Enum):
    """Provenance classification aligned with TRD Section 8."""

    OBSERVED = "observed"
    MODEL_OUTPUT = "model_output"
    ASSUMPTION = "assumption"
    INFERENCE = "inference"
    RECOMMENDATION = "recommendation"
    SIMULATED_OUTCOME = "simulated_outcome"


class EvidenceItem(BaseModel):
    """Immutable evidence record preserving full provenance."""

    model_config = ConfigDict(extra="forbid")

    evidence_id: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    timestamp: str = Field(..., min_length=1)
    related_entity: str = Field(..., min_length=1)
    evidence_type: str = Field(..., min_length=1)
    supporting_event: str = Field(..., min_length=1)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    tier: EvidenceTier
    provenance: ProvenanceCategory
    details: Dict[str, Any] = Field(default_factory=dict)


class OEGNode(BaseModel):
    """Typed node stored in the NetworkX OEG."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    node_type: OEGNodeType
    label: str
    tier: EvidenceTier
    provenance: ProvenanceCategory
    timestamp: Optional[str] = None
    attributes: Dict[str, Any] = Field(default_factory=dict)
    evidence_ids: List[str] = Field(default_factory=list)


class OEGEdge(BaseModel):
    """Typed directed edge stored in the NetworkX OEG."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    target_id: str
    relationship: OEGEdgeType
    tier: EvidenceTier
    provenance: ProvenanceCategory
    supporting_event_ids: List[str] = Field(default_factory=list)
    evidence_ids: List[str] = Field(default_factory=list)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    rationale: str = ""


class PropagationPath(BaseModel):
    """Ordered disruption propagation path from source node to affected node."""

    model_config = ConfigDict(extra="forbid")

    source_node_id: str
    target_node_id: str
    node_path: List[str]
    edge_relationships: List[str]
    supporting_event_ids: List[str]


class AffectedImpactSummary(BaseModel):
    """Calculated impact summary derived from OEG traversal."""

    model_config = ConfigDict(extra="forbid")

    disruption_ids: List[str] = Field(default_factory=list)
    affected_machines: List[str] = Field(default_factory=list)
    affected_operations: List[str] = Field(default_factory=list)
    affected_jobs: List[str] = Field(default_factory=list)
    affected_stages: List[str] = Field(default_factory=list)
    material_shortages: List[str] = Field(default_factory=list)
    production_delays: List[str] = Field(default_factory=list)
    propagation_paths: List[PropagationPath] = Field(default_factory=list)


class OEGExport(BaseModel):
    """Structured JSON-serializable representation of an OEG."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    strategy_name: str
    nodes: List[OEGNode] = Field(default_factory=list)
    edges: List[OEGEdge] = Field(default_factory=list)
    evidence_items: List[EvidenceItem] = Field(default_factory=list)
    summary: Dict[str, Any] = Field(default_factory=dict)
