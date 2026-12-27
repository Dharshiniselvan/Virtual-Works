"""Runtime state models for machines, jobs, operations, and maintenance."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


class MachineState(str, Enum):
    """Permitted machine operational states (Section 5)."""

    IDLE = "IDLE"
    PROCESSING = "PROCESSING"
    FAILED = "FAILED"
    MAINTENANCE = "MAINTENANCE"
    REPAIR = "REPAIR"


class JobStatus(str, Enum):
    """Lifecycle status of a production job."""

    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    INTERRUPTED = "INTERRUPTED"
    WAITING_MATERIAL = "WAITING_MATERIAL"
    WAITING_BUFFER = "WAITING_BUFFER"
    COMPLETED = "COMPLETED"


class OperationStatus(str, Enum):
    """Lifecycle status of an individual job operation."""

    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    INTERRUPTED = "INTERRUPTED"
    WAITING_MATERIAL = "WAITING_MATERIAL"
    WAITING_BUFFER = "WAITING_BUFFER"
    COMPLETED = "COMPLETED"


class MaintenanceStatus(str, Enum):
    """Strict distinction between recommendation, schedule, and execution."""

    RECOMMENDED = "RECOMMENDED"
    SCHEDULED = "SCHEDULED"
    EXECUTED = "EXECUTED"


class MachineStateTransition(BaseModel):
    """Immutable record of a single machine state transition."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    stage_id: str
    from_state: MachineState
    to_state: MachineState
    timestamp: str
    time_step: int = Field(..., ge=0)
    reason: str
    event_id: str
    job_id: Optional[str] = None
    operation_id: Optional[str] = None


class OperationRuntime(BaseModel):
    """Mutable runtime progress state for a single operation."""

    model_config = ConfigDict(extra="forbid")

    operation_id: str
    job_id: str
    stage_id: str
    operation_type: str
    assigned_machine_id: Optional[str] = None
    planned_start_time: Optional[str] = None
    planned_end_time: Optional[str] = None
    actual_start_time: Optional[str] = None
    actual_end_time: Optional[str] = None
    nominal_duration_hours: float = Field(..., gt=0.0)
    elapsed_work_hours: float = Field(default=0.0, ge=0.0)
    remaining_work_hours: float = Field(..., ge=0.0)
    status: OperationStatus = OperationStatus.PENDING
    interruption_count: int = Field(default=0, ge=0)
    last_started_work_time: Optional[str] = None
    delay_hours: float = Field(default=0.0, ge=0.0)


class JobRuntime(BaseModel):
    """Mutable runtime tracking state for a job."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    product_id: str
    status: JobStatus = JobStatus.PENDING
    current_operation_id: Optional[str] = None
    current_stage_id: Optional[str] = None
    assigned_machine_id: Optional[str] = None
    completed_operations: int = Field(default=0, ge=0)
    total_operations: int = Field(..., ge=1)
    planned_end_time: Optional[str] = None
    actual_completion_time: Optional[str] = None
    delay_hours: float = Field(default=0.0, ge=0.0)
    delay_reasons: list[str] = Field(default_factory=list)
    is_completed: bool = False
