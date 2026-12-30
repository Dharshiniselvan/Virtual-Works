"""Structured SimulationResult output contract (Section 11 & Section 13)."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from .events import SimulationEvent
from .production import Position3D, ProductionConfig
from .state import JobStatus, MachineState, MachineStateTransition


class MachineOutput(BaseModel):
    """Per-machine simulation summary and full state history."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    stage_id: str
    current_state: MachineState
    state_history: List[MachineStateTransition] = Field(default_factory=list)
    current_job_id: Optional[str] = None
    current_operation_id: Optional[str] = None
    processing_progress: float = Field(default=0.0, ge=0.0, le=1.0)
    downtime_hours: float = Field(default=0.0, ge=0.0)
    planned_maintenance_downtime_hours: float = Field(default=0.0, ge=0.0)
    unexpected_failure_downtime_hours: float = Field(default=0.0, ge=0.0)
    processing_time_hours: float = Field(default=0.0, ge=0.0)
    idle_time_hours: float = Field(default=0.0, ge=0.0)
    utilization: float = Field(default=0.0, ge=0.0, le=1.0)
    position_3d: Optional[Position3D] = None


class JobOutput(BaseModel):
    """Per-job simulation outcome and progress summary."""

    model_config = ConfigDict(extra="forbid")

    job_id: str
    product_id: str
    current_operation_id: Optional[str] = None
    current_stage_id: Optional[str] = None
    assigned_machine_id: Optional[str] = None
    job_status: JobStatus
    completed: bool
    processing_progress: float = Field(default=0.0, ge=0.0, le=1.0)
    completed_operations: int = Field(default=0, ge=0)
    total_operations: int = Field(..., ge=1)
    planned_end_time: Optional[str] = None
    delay_hours: float = Field(default=0.0, ge=0.0)
    delay_reasons: List[str] = Field(default_factory=list)
    completion_timestamp: Optional[str] = None


class MaterialOutput(BaseModel):
    """Per-stage / buffer material and WIP summary."""

    model_config = ConfigDict(extra="forbid")

    stage_id: str
    buffer_id: Optional[str] = None
    material_quantity: int = Field(default=0, ge=0)
    wip_quantity: int = Field(default=0, ge=0)
    buffer_capacity: Optional[int] = Field(default=None, ge=0)
    material_movement_event_ids: List[str] = Field(default_factory=list)
    shortage_event_ids: List[str] = Field(default_factory=list)


class ProductionMetrics(BaseModel):
    """Aggregate metrics derived strictly from actual simulation events."""

    model_config = ConfigDict(extra="forbid")

    throughput_jobs_per_hour: float = Field(default=0.0, ge=0.0)
    completed_jobs_count: int = Field(default=0, ge=0)
    total_jobs_count: int = Field(default=0, ge=0)
    machine_utilization: Dict[str, float] = Field(default_factory=dict)
    average_machine_utilization: float = Field(default=0.0, ge=0.0, le=1.0)
    total_production_time_hours: float = Field(default=0.0, ge=0.0)
    makespan_hours: float = Field(default=0.0, ge=0.0)
    job_completion_times: Dict[str, Optional[str]] = Field(default_factory=dict)
    job_delays_hours: Dict[str, float] = Field(default_factory=dict)
    total_job_delay_hours: float = Field(default=0.0, ge=0.0)
    planned_maintenance_downtime_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Accumulated planned maintenance downtime across all machines (machine-hours).",
    )
    unexpected_failure_downtime_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Accumulated unexpected failure/repair downtime across all machines (machine-hours).",
    )
    total_downtime_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Total accumulated machine downtime (machine-hours).",
    )
    elapsed_factory_planned_maintenance_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Elapsed wall-clock hours where at least one machine was in planned maintenance (interval union).",
    )
    elapsed_factory_unexpected_failure_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Elapsed wall-clock hours where at least one machine was in failure/repair (interval union).",
    )
    elapsed_factory_any_downtime_hours: float = Field(
        default=0.0,
        ge=0.0,
        description="Elapsed wall-clock hours where at least one machine was in any downtime state (interval union).",
    )
    machine_idle_time_hours: Dict[str, float] = Field(default_factory=dict)
    total_machine_idle_time_hours: float = Field(default=0.0, ge=0.0)
    planned_maintenance_executions: int = Field(default=0, ge=0)
    unexpected_failure_count: int = Field(default=0, ge=0)
    suppressed_failure_count: int = Field(default=0, ge=0)
    suppressed_alert_count: int = Field(default=0, ge=0)


class SuppressedAlertRecord(BaseModel):
    """Explicit record of a post-maintenance suppressed alert (original risk score preserved)."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    timestamp: str
    time_step: int = Field(..., ge=0)
    alert_type: str
    risk_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    maintenance_id: str
    suppressed_until: str
    reason: str


class SuppressedFailureRecord(BaseModel):
    """Explicit record of a historical failure suppressed under counterfactual maintenance."""

    model_config = ConfigDict(extra="forbid")

    failure_id: str
    failure_timestamp: str
    machine_id: str
    component: str
    maintenance_id: str
    maintenance_completed_at: str
    serviced_components: List[str] = Field(default_factory=list)
    prevention_window_hours: float = Field(..., gt=0.0)
    counterfactual_assumption: str


class MissingRiskObservation(BaseModel):
    """Explicit record of an unavailable/missing risk prediction query."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    timestamp: str
    time_step: int = Field(..., ge=0)
    scenario_id: str
    status: str = Field(default="UNAVAILABLE_MISSING_FEATURE_ROW")


class RiskSignalSnapshot(BaseModel):
    """Serializable snapshot of RiskSignal inputs observed during simulation."""

    model_config = ConfigDict(extra="forbid")

    machine_id: str
    risk_score: float = Field(..., ge=0.0, le=1.0)
    timestamp: str
    time_step: int = Field(..., ge=0)
    scenario_id: str
    horizon: Optional[int] = Field(default=None, ge=0)
    source: str
    model_version: str


class ScenarioMetadata(BaseModel):
    """Scenario execution metadata for reproducibility and comparison."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    strategy_name: str = "baseline"
    scenario_configuration: Dict[str, Any] = Field(default_factory=dict)
    initial_conditions: Dict[str, Any] = Field(default_factory=dict)
    random_seed: int = 42
    start_time: str
    end_time: str
    simulation_period_hours: float = Field(..., ge=0.0)
    execution_status: str = "COMPLETED"
    notes: List[str] = Field(default_factory=list)


class SimulationResult(BaseModel):
    """Complete structured output from a ProductionSimulator execution."""

    model_config = ConfigDict(extra="forbid")

    scenario_metadata: ScenarioMetadata
    production_config: ProductionConfig
    machines: List[MachineOutput] = Field(default_factory=list)
    jobs: List[JobOutput] = Field(default_factory=list)
    materials: List[MaterialOutput] = Field(default_factory=list)
    events: List[SimulationEvent] = Field(default_factory=list)
    metrics: ProductionMetrics
    risk_signals_observed: List[RiskSignalSnapshot] = Field(default_factory=list)
    missing_risk_observations: List[MissingRiskObservation] = Field(default_factory=list)
    suppressed_failures: List[SuppressedFailureRecord] = Field(default_factory=list)
    suppressed_alerts: List[SuppressedAlertRecord] = Field(default_factory=list)
    maintenance_records: List[Dict[str, Any]] = Field(default_factory=list)

    def to_json(self, indent: int = 2) -> str:
        """Serialize SimulationResult to JSON string."""
        return self.model_dump_json(indent=indent)
