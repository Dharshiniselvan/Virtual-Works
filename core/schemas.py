
from typing import Literal, Optional
from pydantic import BaseModel, Field, ConfigDict


class Machine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine_id: str
    machine_name: str
    production_line: str
    status: Literal["running", "warning", "failed", "maintenance"]
    capacity_per_hour: float = Field(gt=0)
    supported_operations: list[str] = Field(default_factory=list)


class RiskSignal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    machine_id: str
    risk_score: float = Field(ge=0, le=1)
    time_step: int = Field(ge=0)
    scenario_id: str
    source: Literal["mock", "model"]
    model_version: str
    horizon: Optional[int] = Field(default=None, ge=0)


class SimulationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    machine_id: str
    production_rate: float = Field(ge=0)
    output_quantity: int = Field(ge=0)
    defect_count: int = Field(ge=0)
    downtime_hours: float = Field(ge=0)
    simulation_status: Literal["completed", "failed"]


class ImpactResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    affected_machine_ids: list[str]
    production_loss: float = Field(ge=0)
    delay_hours: float = Field(ge=0)
    affected_orders: list[str] = Field(default_factory=list)
    severity: Literal["low", "medium", "high", "critical"]
    explanation: str


class ScheduleTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    operation_id: str
    machine_id: str
    start_time: int = Field(ge=0)
    end_time: int = Field(gt=0)
    assigned_quantity: int = Field(ge=0)


class ScheduleResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    strategy: str
    tasks: list[ScheduleTask]
    total_delay_hours: float = Field(ge=0)
    production_achieved: int = Field(ge=0)
    status: Literal["success", "partial", "failed"]


class ProductionOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    order_id: str
    required_machine_ids: list[str]
    remaining_quantity: int = Field(ge=0)
    due_in_hours: float = Field(ge=0)
    priority: Literal["low", "medium", "high", "urgent"]
    operation_id: str | None = None


class KAIROSResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    risk_signals: list[RiskSignal]
    impact: ImpactResult
    schedule: ScheduleResult
    pipeline_status: Literal["completed", "partial", "failed"]

class KAIROSComparisonResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    pipeline_status: Literal["completed", "partial", "failed"]

    risk_signals: list[RiskSignal]

    maintenance_recommendations: list[dict]
    maintenance_decisions: list[dict]
    approved_maintenance_windows: list[dict]

    optimized_assignments: list[dict]

    baseline_results: dict
    optimized_results: dict
    
    baseline_oeg: dict
    optimized_oeg: dict

    baseline_impact: ImpactResult
    optimized_impact: ImpactResult
