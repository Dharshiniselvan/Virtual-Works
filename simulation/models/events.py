"""Timestamped discrete simulation event schemas."""

from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class EventType(str, Enum):
    """All discrete operational events emitted by the simulator."""

    OPERATION_START = "OPERATION_START"
    OPERATION_COMPLETION = "OPERATION_COMPLETION"
    OPERATION_INTERRUPTED = "OPERATION_INTERRUPTED"
    OPERATION_RESUMED = "OPERATION_RESUMED"
    MACHINE_FAILURE = "MACHINE_FAILURE"
    FAILURE_SUPPRESSED_COUNTERFACTUAL = "FAILURE_SUPPRESSED_COUNTERFACTUAL"
    ALERT_SUPPRESSED_POST_MAINTENANCE = "ALERT_SUPPRESSED_POST_MAINTENANCE"
    MAINTENANCE_RECOMMENDED = "MAINTENANCE_RECOMMENDED"
    MAINTENANCE_SCHEDULED = "MAINTENANCE_SCHEDULED"
    MAINTENANCE_START = "MAINTENANCE_START"
    MAINTENANCE_COMPLETION = "MAINTENANCE_COMPLETION"
    REPAIR_START = "REPAIR_START"
    REPAIR_COMPLETION = "REPAIR_COMPLETION"
    JOB_MOVEMENT = "JOB_MOVEMENT"
    MATERIAL_MOVEMENT = "MATERIAL_MOVEMENT"
    BUFFER_CHANGE = "BUFFER_CHANGE"
    MATERIAL_SHORTAGE = "MATERIAL_SHORTAGE"
    PRODUCTION_DELAY = "PRODUCTION_DELAY"
    RISK_WARNING = "RISK_WARNING"
    MACHINE_IDLE_WAIT = "MACHINE_IDLE_WAIT"


class EventSource(str, Enum):
    """Origin/provenance source of a simulation event."""

    SIMULATOR = "simulator"
    HISTORICAL_DATASET = "historical_dataset"
    SCHEDULE_ADAPTER = "schedule_adapter"
    MAINTENANCE_ENGINE = "maintenance_engine"
    RISK_SIGNAL = "risk_signal"


class SimulationEvent(BaseModel):
    """Structured timestamped simulation event with stable ID and provenance."""

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(..., min_length=1)
    event_type: EventType
    timestamp: str = Field(..., min_length=1)
    time_step: int = Field(..., ge=0)
    machine_id: Optional[str] = None
    job_id: Optional[str] = None
    operation_id: Optional[str] = None
    stage_id: Optional[str] = None
    related_entities: List[str] = Field(default_factory=list)
    description: str = Field(..., min_length=1)
    source: EventSource = EventSource.SIMULATOR
    causal_event_ids: List[str] = Field(
        default_factory=list,
        description="Explicit upstream event IDs directly causing this event.",
    )
    metadata: Dict[str, Any] = Field(default_factory=dict)
