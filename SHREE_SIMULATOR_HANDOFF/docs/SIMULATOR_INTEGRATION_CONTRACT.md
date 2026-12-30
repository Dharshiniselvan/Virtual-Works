# KAIROS 2027 — Simulator Integration Contract

**Producer / Consumer Boundary:** Shree (Impact Analysis & Scheduling Optimization) ↔ Dharshini (Production Simulation Engine)  
**Status:** Simulator boundary **Implemented**; Shree's `ScheduleResult` adapter **Pending integration**

---

## 1. Design Principle

Shree is independently implementing the Production Impact Analysis and Scheduling Optimization module (`ScheduleResult`). Her final schema is not yet available. To avoid brittle assumptions or engine rewrites:

1. `ProductionSimulator` accepts only its own internal contract: `SimulatorScheduleInput` (`simulation/adapters/schedule_adapter.py`).
2. External schedule representations enter strictly through a `ScheduleAdapter` subclass.
3. During parallel development, `TemporaryScheduleAdapter` translates `TemporarySchedulePayload` (or auto-builds a feasible baseline schedule) into `SimulatorScheduleInput`.
4. When Shree delivers `ScheduleResult`, integration requires **only** adding a new `ShreeScheduleAdapter(ScheduleAdapter)` class—zero changes to `ProductionSimulator`.

---

## 2. What the Simulator Requires as Input (`SimulatorScheduleInput`)

Defined in `simulation/adapters/schedule_adapter.py`:

| Field | Type | Required | Meaning |
|---|---|---:|---|
| `schedule_id` | `str` | Yes | Unique schedule identifier |
| `jobs` | `list[JobSpec]` | Yes | Ordered job routes, operations, durations, eligible machines, precedences |
| `assignments` | `list[PlannedOperationAssignment]` | Yes | Exact operation-to-machine assignments with `planned_start_time` and `planned_end_time` (`YYYY-MM-DD HH:MM:SS`) |
| `scheduled_maintenances` | `list[ScheduledMaintenanceWindow]` | No | Planned maintenance windows (`maintenance_id`, `machine_id`, `scheduled_start_time`, optional `duration_hours` inheriting shared `ProductionConfig.default_maintenance_duration_hours`, `serviced_components` defaulting to `["comp1", "comp2", "comp3", "comp4"]`, optional `prevention_window_hours`). Scenario validation requires all preventive windows across strategies to match the shared configured duration. |
| `source_adapter` | `str` | Yes | Provenance label identifying which adapter produced the input |
| `constraints_validated` | `bool` | Yes | Validation flag |

`SimulatorScheduleInput.validate_against_production(ProductionConfig)` enforces before execution:
- Every operation belongs to a known stage and an eligible, capable machine.
- Every operation in `jobs` has exactly one assignment.
- Precedence constraints hold (`planned_start_time >= predecessor.planned_end_time`).
- No two operations or scheduled maintenance windows overlap on the same machine.

---

## 3. What the Simulator Returns (`SimulationResult`)

Defined in `simulation/models/results.py` (fully JSON-serializable via `.to_json()` / `SimulationResult.model_validate_json(...)`):

- **`scenario_metadata`**: `scenario_id`, `strategy_name`, `random_seed`, `start_time`, `end_time`, `simulation_period_hours`, `execution_status`, `initial_conditions`, `scenario_configuration`.
- **`production_config`**: Full stage, machine, buffer, repair, and restart configuration (including optional `position_3d` for 3D visualization).
- **`machines`** (`list[MachineOutput]`): `machine_id`, `stage_id`, `current_state`, `state_history`, `current_job_id`, `current_operation_id`, `processing_progress`, `downtime_hours`, `planned_maintenance_downtime_hours`, `unexpected_failure_downtime_hours`, `processing_time_hours`, `idle_time_hours`, `utilization`, `position_3d`.
- **`jobs`** (`list[JobOutput]`): `job_id`, `product_id`, `current_operation_id`, `current_stage_id`, `assigned_machine_id`, `job_status`, `completed`, `processing_progress`, `completed_operations`, `total_operations`, `planned_end_time`, `delay_hours`, `delay_reasons`, `completion_timestamp`.
- **`materials`** (`list[MaterialOutput]`): `stage_id`, `buffer_id`, `material_quantity`, `wip_quantity`, `buffer_capacity`, `material_movement_event_ids`, `shortage_event_ids`.
- **`events`** (`list[SimulationEvent]`): Chronological timestamped events with `event_id`, `event_type`, `timestamp`, `time_step`, `machine_id`, `job_id`, `operation_id`, `stage_id`, `related_entities`, `description`, `source`, `causal_event_ids`, `metadata`.
- **`metrics`** (`ProductionMetrics`): `throughput_jobs_per_hour`, `completed_jobs_count`, `total_jobs_count`, `machine_utilization`, `average_machine_utilization`, `total_production_time_hours`, `makespan_hours`, `job_completion_times`, `job_delays_hours`, `total_job_delay_hours`, `planned_maintenance_downtime_hours`, `unexpected_failure_downtime_hours`, `total_downtime_hours`, `machine_idle_time_hours`, `total_machine_idle_time_hours`, `planned_maintenance_executions`, `unexpected_failure_count`.
- **`risk_signals_observed`** & **`missing_risk_observations`**: Observed `RiskSignalSnapshot` entries (with scenario ID aligned to the active scenario) and explicit unavailable queries.
- **`suppressed_failures`**: Explicit `SuppressedFailureRecord` entries (`failure_id`, `failure_timestamp`, `machine_id`, `component`, `maintenance_id`, `maintenance_completed_at`, `serviced_components`, `prevention_window_hours`, `counterfactual_assumption`) when `enable_counterfactual_maintenance_prevention=True` and executed preventive maintenance satisfied `0 < failure_time - maintenance_end_time <= prevention_window_hours`.
- **`suppressed_alerts`**: Explicit `SuppressedAlertRecord` entries (`machine_id`, `timestamp`, `time_step`, `alert_type`, `risk_score`, `maintenance_id`, `suppressed_until`, `reason`) when post-maintenance alert suppression prevents duplicate `RISK_WARNING` or `MaintenanceRecommendation` triggers without modifying `risk_signals_observed`.
- **`maintenance_records`**: Tracked `RECOMMENDED`, `SCHEDULED`, and `EXECUTED` records with `serviced_components` and `historical_replay_note`.

---

## 4. How the Temporary Adapter Works

`TemporaryScheduleAdapter` (`simulation/adapters/schedule_adapter.py`) accepts `TemporarySchedulePayload`:
- If `assignments` are provided explicitly, it validates and converts them into `SimulatorScheduleInput`.
- If `assignments` is `None`, it deterministically constructs a feasible baseline schedule respecting job release times, operation precedence, machine eligibility, machine non-overlap, and `scheduled_maintenances`.

---

## 5. What Shree Must Provide (Pending Integration)

When Shree finalizes her `ScheduleResult` model, she must provide:
1. **Job & operation identifiers** matching `JobSpec.job_id` / `OperationSpec.operation_id` (or a mapping table).
2. **Assigned machine IDs** normalized to `"M1"`..`"M100"` (or integer IDs convertible via `format_machine_id`).
3. **Planned start and end timestamps** (or hour offsets relative to `start_time` so the adapter can add `start_time`).
4. **Scheduled maintenance windows** included in the revised schedule (if the strategy schedules maintenance).
5. **Feasibility / solver metadata** (preserved in `SimulatorScheduleInput.metadata`).

**Pending items until Shree's `ScheduleResult` arrives:**
- Exact field names and time representation (`datetime` string vs. integer hour offset) in `ScheduleResult`.
- Whether `ScheduleResult` embeds `JobSpec` definitions or references external `JobSpec` IDs.
- Exact representation of maintenance windows inside `ScheduleResult`.

---

## 6. Replacing the Temporary Adapter Without Rewriting the Simulator

1. Create `simulation/adapters/shree_schedule_adapter.py` implementing `ScheduleAdapter`:

```python
from typing import Optional
from simulation.adapters.schedule_adapter import (
    PlannedOperationAssignment,
    ScheduleAdapter,
    SimulatorScheduleInput,
)
from simulation.maintenance.handler import ScheduledMaintenanceWindow
from simulation.models.production import ProductionConfig


class ShreeScheduleAdapter(ScheduleAdapter):
    def adapt(
        self,
        schedule_payload,  # Shree's ScheduleResult instance
        production_config: ProductionConfig,
        *,
        start_time: Optional[str] = None,
    ) -> SimulatorScheduleInput:
        assignments = [
            PlannedOperationAssignment(
                job_id=op.job_id,
                operation_id=op.operation_id,
                assigned_machine_id=op.machine_id,
                planned_start_time=op.planned_start_timestamp,
                planned_end_time=op.planned_end_timestamp,
            )
            for op in schedule_payload.assignments
        ]
        maintenances = [
            ScheduledMaintenanceWindow(
                maintenance_id=mw.maintenance_id,
                machine_id=mw.machine_id,
                scheduled_start_time=mw.start_timestamp,
                duration_hours=mw.duration_hours,
            )
            for mw in schedule_payload.scheduled_maintenances
        ]
        result = SimulatorScheduleInput(
            schedule_id=schedule_payload.schedule_id,
            jobs=schedule_payload.jobs,
            assignments=assignments,
            scheduled_maintenances=maintenances,
            source_adapter="shree_schedule_adapter",
        )
        result.validate_against_production(production_config)
        return result
```

2. Pass `ShreeScheduleAdapter()` into `ScenarioRunner(schedule_adapter=ShreeScheduleAdapter())` or pass the adapted `SimulatorScheduleInput` directly to `ProductionSimulator.run(...)`.
3. `ProductionSimulator`, `MachineManager`, `MaterialFlowTracker`, `ProductionMetrics`, and `oeg` remain **100% unchanged**.
