"""Production model Pydantic contracts for KAIROS 2027.

Defines configurable production stages, machines, WIP buffers, jobs,
operations, and failure/repair/restart policies without hardcoding factory
layouts or dataset-specific assumptions.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class RestartPolicy(str, Enum):
    """Policy governing how an operation interrupted by failure continues."""

    RESUME_REMAINING = "resume_remaining"
    RESTART_OPERATION = "restart_operation"


class RepairPolicy(BaseModel):
    """Configurable repair timing policy after an unexpected machine failure."""

    model_config = ConfigDict(extra="forbid")

    repair_delay_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Delay in hours between machine failure and repair start.",
    )
    default_repair_duration_hours: float = Field(
        default=4.0,
        gt=0.0,
        description="Default repair duration in hours when no per-machine/component override applies.",
    )
    component_repair_durations_hours: Dict[str, float] = Field(
        default_factory=dict,
        description="Optional per-component (e.g. 'comp1') repair duration overrides in hours.",
    )

    @field_validator("component_repair_durations_hours")
    @classmethod
    def _validate_component_durations(cls, value: Dict[str, float]) -> Dict[str, float]:
        for comp, duration in value.items():
            if not comp.strip():
                raise ValueError("Component name in repair durations must be non-empty.")
            if duration <= 0:
                raise ValueError(
                    f"Repair duration for {comp!r} must be > 0, got {duration}."
                )
        return value

    def get_repair_duration(self, component: Optional[str] = None) -> float:
        """Return repair duration in hours for the given component or default."""
        if component and component in self.component_repair_durations_hours:
            return self.component_repair_durations_hours[component]
        return self.default_repair_duration_hours


class Position3D(BaseModel):
    """Optional 3D coordinates for future production visualization."""

    model_config = ConfigDict(extra="forbid")

    x: float = 0.0
    y: float = 0.0
    z: float = 0.0


class StageConfig(BaseModel):
    """Configurable production stage definition."""

    model_config = ConfigDict(extra="forbid")

    stage_id: str = Field(..., min_length=1, description="Stable stage identifier.")
    name: str = Field(..., min_length=1, description="Configurable human-readable stage name.")
    sequence_order: int = Field(..., ge=1, description="1-based stage order in the process.")
    position_3d: Optional[Position3D] = Field(
        default=None,
        description="Optional 3D stage coordinates for future visualization.",
    )

    @field_validator("stage_id", "name")
    @classmethod
    def _strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Stage identifier/name must not be blank.")
        return cleaned


class BufferConfig(BaseModel):
    """Configurable material / WIP buffer capacity between or at stages."""

    model_config = ConfigDict(extra="forbid")

    buffer_id: str = Field(..., min_length=1)
    from_stage_id: Optional[str] = Field(
        default=None,
        description="Upstream stage ID, or None for raw material input buffer.",
    )
    to_stage_id: str = Field(..., min_length=1, description="Downstream consumer stage ID.")
    capacity: int = Field(
        ...,
        ge=1,
        description="Maximum WIP/material units the buffer can hold.",
    )
    initial_quantity: int = Field(
        default=0,
        ge=0,
        description="Initial material/WIP units present at simulation start.",
    )

    @model_validator(mode="after")
    def _check_initial_le_capacity(self) -> "BufferConfig":
        if self.initial_quantity > self.capacity:
            raise ValueError(
                f"Buffer {self.buffer_id!r} initial_quantity ({self.initial_quantity}) "
                f"exceeds capacity ({self.capacity})."
            )
        return self


class MachineConfig(BaseModel):
    """Configurable machine belonging to a production stage."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str = Field(..., min_length=1, description="Stable machine ID (e.g. 'M1').")
    stage_id: str = Field(..., min_length=1, description="Assigned production stage ID.")
    capable_operations: List[str] = Field(
        default_factory=list,
        description="Operation types this machine is eligible to perform.",
    )
    capacity: int = Field(
        default=1,
        ge=1,
        le=1,
        description="Simultaneous job capacity (must be 1 per single-job rule).",
    )
    model_type: Optional[str] = Field(
        default=None,
        description="Optional machine model metadata (e.g. 'model3' from PdM_machines.csv).",
    )
    age: Optional[int] = Field(
        default=None,
        ge=0,
        description="Optional machine age metadata from PdM_machines.csv.",
    )
    position_3d: Optional[Position3D] = Field(
        default=None,
        description="Optional 3D machine coordinates for future visualization.",
    )

    @field_validator("machine_id", "stage_id")
    @classmethod
    def _validate_ids(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("machine_id and stage_id must not be blank.")
        return cleaned

    @field_validator("capable_operations")
    @classmethod
    def _validate_capable_ops(cls, value: List[str]) -> List[str]:
        cleaned = [op.strip() for op in value if op.strip()]
        if not cleaned:
            raise ValueError("capable_operations must contain at least one operation type.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("capable_operations must not contain duplicates.")
        return cleaned


class OperationSpec(BaseModel):
    """Explicit operation step inside a job's production route."""

    model_config = ConfigDict(extra="forbid")

    operation_id: str = Field(..., min_length=1)
    job_id: str = Field(..., min_length=1)
    stage_id: str = Field(..., min_length=1)
    operation_type: str = Field(..., min_length=1)
    sequence_index: int = Field(..., ge=0, description="0-based index in the job route.")
    duration_hours: float = Field(..., gt=0.0, description="Nominal processing duration in hours.")
    eligible_machines: List[str] = Field(
        ...,
        min_length=1,
        description="Explicit list of machines permitted to execute this operation.",
    )
    predecessor_operation_ids: List[str] = Field(
        default_factory=list,
        description="Operation IDs that must complete before this operation can start.",
    )
    material_required: int = Field(
        default=1,
        ge=0,
        description="Material/WIP units consumed at operation start.",
    )
    material_produced: int = Field(
        default=1,
        ge=0,
        description="Material/WIP units released to downstream buffer upon completion.",
    )

    @field_validator("operation_id", "job_id", "stage_id", "operation_type")
    @classmethod
    def _validate_non_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Identifier fields on OperationSpec must not be blank.")
        return cleaned

    @field_validator("eligible_machines")
    @classmethod
    def _validate_eligible_machines(cls, value: List[str]) -> List[str]:
        cleaned = [m.strip() for m in value if m.strip()]
        if not cleaned or len(set(cleaned)) != len(cleaned):
            raise ValueError("eligible_machines must contain unique non-empty machine IDs.")
        return cleaned


class JobSpec(BaseModel):
    """Production order represented as an ordered sequence of operations."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    product_id: str = Field(..., min_length=1)
    quantity: int = Field(default=1, ge=1)
    operations: List[OperationSpec] = Field(..., min_length=1)
    release_time: Optional[str] = Field(
        default=None,
        description="Optional earliest release timestamp (YYYY-MM-DD HH:MM:SS).",
    )
    due_time: Optional[str] = Field(
        default=None,
        description="Optional explicit due timestamp if tardiness is evaluated.",
    )

    @model_validator(mode="after")
    def _validate_operations_route(self) -> "JobSpec":
        op_ids = [op.operation_id for op in self.operations]
        if len(set(op_ids)) != len(op_ids):
            raise ValueError(f"Job {self.job_id!r} contains duplicate operation IDs.")

        seq_indices = [op.sequence_index for op in self.operations]
        if seq_indices != sorted(seq_indices) or len(set(seq_indices)) != len(seq_indices):
            raise ValueError(
                f"Job {self.job_id!r} operation sequence_index values must be unique and sorted."
            )

        seen_ids = set()
        for op in self.operations:
            if op.job_id != self.job_id:
                raise ValueError(
                    f"Operation {op.operation_id!r} has job_id {op.job_id!r}, expected {self.job_id!r}."
                )
            for pred_id in op.predecessor_operation_ids:
                if pred_id not in seen_ids:
                    raise ValueError(
                        f"Operation {op.operation_id!r} references predecessor {pred_id!r} "
                        "which is not an earlier operation in the job route."
                    )
            seen_ids.add(op.operation_id)
        return self


class ProductionConfig(BaseModel):
    """Complete configurable production system topology."""

    model_config = ConfigDict(extra="forbid")

    stages: List[StageConfig] = Field(..., min_length=1)
    machines: List[MachineConfig] = Field(..., min_length=1)
    buffers: List[BufferConfig] = Field(default_factory=list)
    default_maintenance_duration_hours: float = Field(default=2.0, gt=0.0)
    repair_policy: RepairPolicy = Field(default_factory=RepairPolicy)
    restart_policy: RestartPolicy = Field(default=RestartPolicy.RESUME_REMAINING)
    enable_counterfactual_maintenance_prevention: bool = Field(
        default=False,
        description=(
            "Explicit counterfactual simulation assumption: when True, executed maintenance "
            "completed strictly before a historical failure and within "
            "counterfactual_prevention_window_hours on the matching machine and serviced "
            "component suppresses that component failure within that simulation run only."
        ),
    )
    counterfactual_prevention_window_hours: float = Field(
        default=24.0,
        gt=0.0,
        description=(
            "Configurable prevention window in hours for counterfactual suppression: "
            "0 < failure_time - maintenance_end_time <= counterfactual_prevention_window_hours."
        ),
    )

    @model_validator(mode="after")
    def _validate_topology(self) -> "ProductionConfig":
        stage_ids = [s.stage_id for s in self.stages]
        if len(set(stage_ids)) != len(stage_ids):
            raise ValueError("Stage IDs must be unique.")

        orders = [s.sequence_order for s in self.stages]
        if len(set(orders)) != len(orders):
            raise ValueError("Stage sequence_order values must be unique.")

        stage_id_set = set(stage_ids)
        machine_ids = [m.machine_id for m in self.machines]
        if len(set(machine_ids)) != len(machine_ids):
            raise ValueError("Machine IDs must be unique.")

        for m in self.machines:
            if m.stage_id not in stage_id_set:
                raise ValueError(
                    f"Machine {m.machine_id!r} references unknown stage_id {m.stage_id!r}."
                )

        buffer_ids = [b.buffer_id for b in self.buffers]
        if len(set(buffer_ids)) != len(buffer_ids):
            raise ValueError("Buffer IDs must be unique.")

        for b in self.buffers:
            if b.from_stage_id is not None and b.from_stage_id not in stage_id_set:
                raise ValueError(
                    f"Buffer {b.buffer_id!r} references unknown from_stage_id {b.from_stage_id!r}."
                )
            if b.to_stage_id not in stage_id_set:
                raise ValueError(
                    f"Buffer {b.buffer_id!r} references unknown to_stage_id {b.to_stage_id!r}."
                )
        return self

    def get_stage(self, stage_id: str) -> StageConfig:
        for stage in self.stages:
            if stage.stage_id == stage_id:
                return stage
        raise KeyError(f"Unknown stage_id: {stage_id!r}")

    def get_machine(self, machine_id: str) -> MachineConfig:
        for machine in self.machines:
            if machine.machine_id == machine_id:
                return machine
        raise KeyError(f"Unknown machine_id: {machine_id!r}")

    def ordered_stage_ids(self) -> List[str]:
        return [s.stage_id for s in sorted(self.stages, key=lambda s: s.sequence_order)]

    def validate_job(self, job: JobSpec) -> None:
        """Validate a JobSpec against configured stages and machine capabilities."""
        stage_ids = {s.stage_id for s in self.stages}
        machine_map = {m.machine_id: m for m in self.machines}
        for op in job.operations:
            if op.stage_id not in stage_ids:
                raise ValueError(
                    f"Operation {op.operation_id!r} references unknown stage {op.stage_id!r}."
                )
            for mid in op.eligible_machines:
                if mid not in machine_map:
                    raise ValueError(
                        f"Operation {op.operation_id!r} lists unknown machine {mid!r}."
                    )
                machine = machine_map[mid]
                if machine.stage_id != op.stage_id:
                    raise ValueError(
                        f"Machine {mid!r} belongs to stage {machine.stage_id!r}, "
                        f"cannot perform operation {op.operation_id!r} at stage {op.stage_id!r}."
                    )
                if op.operation_type not in machine.capable_operations:
                    raise ValueError(
                        f"Machine {mid!r} does not support operation_type {op.operation_type!r}."
                    )
