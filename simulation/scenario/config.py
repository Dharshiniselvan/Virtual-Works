"""Scenario configuration and Azure PdM three-stage builder (Section 14)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from simulation.adapters.schedule_adapter import (
    ScheduleAdapter,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.failure.loader import format_machine_id
from simulation.maintenance.handler import (
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from simulation.models.production import (
    BufferConfig,
    JobSpec,
    MachineConfig,
    OperationSpec,
    Position3D,
    ProductionConfig,
    RepairPolicy,
    RestartPolicy,
    StageConfig,
)

DEFAULT_MACHINES_CSV_PATH = Path("handoff/data/PdM_machines.csv")


class ScenarioDefinition(BaseModel):
    """Matched scenario specification for reproducible comparisons."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str = Field(..., min_length=1)
    strategy_name: str = Field(..., min_length=1)
    start_time: str = Field(..., min_length=1)
    end_time: str = Field(..., min_length=1)
    random_seed: int = Field(default=42)
    production_config: ProductionConfig
    jobs: List[JobSpec] = Field(..., min_length=1)
    scheduled_maintenances: List[ScheduledMaintenanceWindow] = Field(
        default_factory=list
    )
    maintenance_recommendations: List[MaintenanceRecommendation] = Field(
        default_factory=list
    )
    preferred_machines: Dict[str, str] = Field(default_factory=dict)
    scenario_configuration: Dict[str, Any] = Field(default_factory=dict)


def build_three_stage_azure_config(
    *,
    machine_ids: Sequence[int | str] = ("M15", "M69", "M90", "M26", "M43", "M78"),
    stage_names: Sequence[str] = ("Stage 1 - Forming", "Stage 2 - Machining", "Stage 3 - Inspection"),
    machines_csv_path: str | Path = DEFAULT_MACHINES_CSV_PATH,
    buffer_capacity: int = 4,
    initial_raw_material: int = 50,
    repair_duration_hours: float = 4.0,
    maintenance_duration_hours: float = 2.0,
    restart_policy: RestartPolicy = RestartPolicy.RESUME_REMAINING,
    enable_counterfactual_maintenance_prevention: bool = False,
    counterfactual_prevention_window_hours: float = 24.0,
) -> ProductionConfig:
    """Build a configurable 3-stage ProductionConfig backed by Azure PdM machines.

    Machines are distributed across the 3 configured stages in order, preserving
    ``model`` and ``age`` from ``PdM_machines.csv`` when present.
    """
    if len(stage_names) != 3:
        raise ValueError(f"Expected 3 stage names, got {len(stage_names)}.")
    if len(machine_ids) < 3:
        raise ValueError("At least 3 machines are required to populate 3 stages.")

    meta_by_id: Dict[str, tuple[str, int]] = {}
    csv_path = Path(machines_csv_path)
    if csv_path.exists():
        df = pd.read_csv(csv_path)
        for row in df.itertuples(index=False):
            mid = format_machine_id(int(row.machineID))
            meta_by_id[mid] = (str(row.model), int(row.age))

    stages = [
        StageConfig(
            stage_id=f"STAGE_{idx}",
            name=name,
            sequence_order=idx,
            position_3d=Position3D(x=(idx - 1) * 10.0, y=0.0, z=0.0),
        )
        for idx, name in enumerate(stage_names, start=1)
    ]

    op_types = ["OP_STAGE_1", "OP_STAGE_2", "OP_STAGE_3"]
    machines: List[MachineConfig] = []
    stage_counters = [0, 0, 0]
    for i, raw_mid in enumerate(machine_ids):
        mid = format_machine_id(raw_mid)
        stage_idx = i % 3
        stage_id = stages[stage_idx].stage_id
        y_offset = stage_counters[stage_idx] * 4.0
        stage_counters[stage_idx] += 1
        model_type, age = meta_by_id.get(mid, (None, None))
        machines.append(
            MachineConfig(
                machine_id=mid,
                stage_id=stage_id,
                capable_operations=[op_types[stage_idx]],
                capacity=1,
                model_type=model_type,
                age=age,
                position_3d=Position3D(x=stage_idx * 10.0, y=y_offset, z=0.0),
            )
        )

    buffers = [
        BufferConfig(
            buffer_id="BUF_RAW_TO_STAGE_1",
            from_stage_id=None,
            to_stage_id="STAGE_1",
            capacity=max(initial_raw_material, buffer_capacity),
            initial_quantity=initial_raw_material,
        ),
        BufferConfig(
            buffer_id="BUF_STAGE_1_TO_2",
            from_stage_id="STAGE_1",
            to_stage_id="STAGE_2",
            capacity=buffer_capacity,
            initial_quantity=0,
        ),
        BufferConfig(
            buffer_id="BUF_STAGE_2_TO_3",
            from_stage_id="STAGE_2",
            to_stage_id="STAGE_3",
            capacity=buffer_capacity,
            initial_quantity=0,
        ),
    ]

    return ProductionConfig(
        stages=stages,
        machines=machines,
        buffers=buffers,
        default_maintenance_duration_hours=maintenance_duration_hours,
        repair_policy=RepairPolicy(
            repair_delay_hours=0.0,
            default_repair_duration_hours=repair_duration_hours,
        ),
        restart_policy=restart_policy,
        enable_counterfactual_maintenance_prevention=enable_counterfactual_maintenance_prevention,
        counterfactual_prevention_window_hours=counterfactual_prevention_window_hours,
    )


def build_sequential_jobs(
    config: ProductionConfig,
    *,
    job_count: int = 4,
    stage_durations_hours: Sequence[float] = (4.0, 4.0, 3.0),
    product_prefix: str = "PROD",
    release_times: Optional[Sequence[Optional[str]]] = None,
) -> List[JobSpec]:
    """Generate sequential 3-stage jobs respecting configured machine eligibility."""
    ordered_stages = config.ordered_stage_ids()
    if len(stage_durations_hours) != len(ordered_stages):
        raise ValueError(
            f"Expected {len(ordered_stages)} stage durations, got {len(stage_durations_hours)}."
        )

    machines_by_stage: Dict[str, List[str]] = {sid: [] for sid in ordered_stages}
    for m in config.machines:
        machines_by_stage[m.stage_id].append(m.machine_id)

    jobs: List[JobSpec] = []
    for j_idx in range(1, job_count + 1):
        job_id = f"JOB_{j_idx:03d}"
        ops: List[OperationSpec] = []
        prev_op_id: Optional[str] = None
        for s_idx, stage_id in enumerate(ordered_stages):
            op_id = f"{job_id}_OP_{s_idx + 1}"
            eligible = machines_by_stage[stage_id]
            op_type = config.get_machine(eligible[0]).capable_operations[0]
            ops.append(
                OperationSpec(
                    operation_id=op_id,
                    job_id=job_id,
                    stage_id=stage_id,
                    operation_type=op_type,
                    sequence_index=s_idx,
                    duration_hours=float(stage_durations_hours[s_idx]),
                    eligible_machines=eligible,
                    predecessor_operation_ids=[prev_op_id] if prev_op_id else [],
                    material_required=1,
                    material_produced=1,
                )
            )
            prev_op_id = op_id

        rel_time = release_times[j_idx - 1] if release_times else None
        jobs.append(
            JobSpec(
                job_id=job_id,
                product_id=f"{product_prefix}_{((j_idx - 1) % 2) + 1}",
                quantity=1,
                operations=ops,
                release_time=rel_time,
            )
        )
    return jobs


def resolve_and_validate_maintenance_durations(
    scenario: ScenarioDefinition,
    shared_duration_hours: Optional[float] = None,
) -> List[ScheduledMaintenanceWindow]:
    """Ensure every preventive maintenance window uses the shared configurable duration."""
    expected = (
        shared_duration_hours
        if shared_duration_hours is not None
        else scenario.production_config.default_maintenance_duration_hours
    )
    resolved: List[ScheduledMaintenanceWindow] = []
    for mw in scenario.scheduled_maintenances:
        if mw.duration_hours is None:
            resolved.append(mw.model_copy(update={"duration_hours": expected}))
        elif abs(mw.duration_hours - expected) > 1e-9:
            raise ValueError(
                f"Scenario {scenario.scenario_id!r} scheduled maintenance {mw.maintenance_id!r} "
                f"has duration_hours={mw.duration_hours}, expected shared preventive "
                f"maintenance duration {expected}h."
            )
        else:
            resolved.append(mw)
    return resolved


def adapt_scenario_schedule(
    scenario: ScenarioDefinition,
    adapter: Optional[ScheduleAdapter] = None,
) -> Any:
    """Adapt a ScenarioDefinition's jobs and maintenance into SimulatorScheduleInput."""
    active_adapter = adapter or TemporaryScheduleAdapter()
    resolved_maint = resolve_and_validate_maintenance_durations(scenario)
    payload = TemporarySchedulePayload(
        schedule_id=f"SCHED_{scenario.scenario_id}",
        jobs=scenario.jobs,
        assignments=None,
        scheduled_maintenances=resolved_maint,
        preferred_machines=scenario.preferred_machines,
    )
    return active_adapter.adapt(
        payload,
        scenario.production_config,
        start_time=scenario.start_time,
    )
