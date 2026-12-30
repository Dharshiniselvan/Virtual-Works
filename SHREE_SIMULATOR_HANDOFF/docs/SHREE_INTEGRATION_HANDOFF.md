# KAIROS 2027 — Shree Scheduling Integration Handoff

**From:** Dharshini (Production Simulation & OEG)  
**To:** Shreenithi / Shree (Impact Analysis, Scheduling Optimization & Integration)  
**Related Contract:** [docs/SIMULATOR_INTEGRATION_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_INTEGRATION_CONTRACT.md)

---

## 1. Purpose

This handoff guide explains exactly what the Production Simulation Engine (`simulation/`) requires from your Scheduling Optimization module, what it returns, how errors are surfaced, and how your upcoming `ScheduleResult` will connect via `ScheduleAdapter` without changing simulator internals.

**Important:** This document does **not** assume or invent your final `ScheduleResult` schema.

---

## 2. Boundary Overview

```text
Shree's ScheduleResult  ──►  ShreeScheduleAdapter(ScheduleAdapter)  ──►  SimulatorScheduleInput  ──►  ProductionSimulator.run(...)  ──►  SimulationResult
```

Until your `ScheduleResult` is ready, the simulator runs independently using `TemporaryScheduleAdapter` (`simulation/adapters/schedule_adapter.py`).

---

## 3. Required Inputs from Scheduling

Your adapter must translate your `ScheduleResult` into `SimulatorScheduleInput`:

1. **Production configuration (`ProductionConfig`)** — Passed to the simulator and adapter for validation:
   - `stages`: `list[StageConfig]` (`stage_id`, `name`, `sequence_order`, optional `position_3d`).
   - `machines`: `list[MachineConfig]` (`machine_id` e.g. `"M1"`, `stage_id`, `capable_operations`, `capacity=1`).
   - `buffers`: optional `list[BufferConfig]` (`buffer_id`, `from_stage_id`, `to_stage_id`, `capacity`, `initial_quantity`).
   - `repair_policy` (`RepairPolicy`) and `restart_policy` (`RestartPolicy`).
2. **Jobs & operations (`list[JobSpec]`)**:
   - Each `JobSpec` requires `job_id`, `product_id`, `quantity`, ordered `operations: list[OperationSpec]`, and optional `release_time` / `due_time`.
   - Each `OperationSpec` requires `operation_id`, `job_id`, `stage_id`, `operation_type`, `sequence_index`, `duration_hours > 0`, `eligible_machines` (non-empty), `predecessor_operation_ids` (only earlier operations in the job), `material_required`, `material_produced`.
3. **Schedule assignments (`list[PlannedOperationAssignment]`)**:
   - One assignment per operation in `jobs` (unless `jobs` and `assignments` are both empty):
     - `job_id: str`
     - `operation_id: str`
     - `assigned_machine_id: str` (normalized like `"M1"`)
     - `planned_start_time: str` (`YYYY-MM-DD HH:MM:SS`, timezone-naive)
     - `planned_end_time: str` (`YYYY-MM-DD HH:MM:SS`, strictly after `planned_start_time`)
4. **Scheduled maintenance windows (`list[ScheduledMaintenanceWindow]`)**:
   - Only maintenance windows included here can cause planned downtime (recommendations alone never stop machines):
     - `maintenance_id: str`
     - `machine_id: str`
     - `scheduled_start_time: str` (`YYYY-MM-DD HH:MM:SS`)
     - `duration_hours: float > 0`
     - Optional: `recommendation_id`, `component`, `policy_reference`, `preempt_running_operation` (default `False`).

---

## 4. Simulator Output Format (`SimulationResult`)

`ProductionSimulator.run(...)` returns a Pydantic v2 `SimulationResult` (serializable via `.to_json()`):
- `scenario_metadata`: `scenario_id`, `strategy_name`, `random_seed`, `start_time`, `end_time`, `simulation_period_hours`, `execution_status`, `initial_conditions`.
- `machines`: per-machine state, `state_history`, `planned_maintenance_downtime_hours`, `unexpected_failure_downtime_hours`, `processing_time_hours`, `idle_time_hours`, `utilization`.
- `jobs`: per-job `job_status`, `completed`, `processing_progress`, `planned_end_time`, `delay_hours` (schedule-relative unless `due_time` is set), `delay_reasons`, `completion_timestamp`.
- `materials`: per-stage/buffer `material_quantity`, `wip_quantity`, `buffer_capacity`, movement & shortage event IDs.
- `events`: chronological `SimulationEvent` log (`event_id`, `event_type`, `timestamp`, `time_step`, entity IDs, `causal_event_ids`, `metadata`).
- `metrics`: `throughput_jobs_per_hour`, `makespan_hours`, `machine_utilization`, `total_job_delay_hours`, accumulated machine-hour downtimes (`planned_maintenance_downtime_hours`, `unexpected_failure_downtime_hours`), and wall-clock factory downtimes (`elapsed_factory_planned_maintenance_hours`, `elapsed_factory_unexpected_failure_hours`, `elapsed_factory_any_downtime_hours`).
- `risk_signals_observed` & `missing_risk_observations`.
- `maintenance_records`: `RECOMMENDED`, `SCHEDULED`, `EXECUTED` records with `historical_replay_note`.

---

## 5. Error Handling & Constraint Rejection

`SimulatorScheduleInput.validate_against_production(config)` and Pydantic validators **fail fast** (raising `ValueError` or `pydantic.ValidationError`) on:
- Unknown `stage_id` or `machine_id`.
- Assigning an operation to a machine on the wrong stage or lacking the required `operation_type`.
- Missing assignments for any operation in `jobs`, or duplicate `operation_id` assignments.
- Precedence violation (`planned_start_time < predecessor.planned_end_time`).
- Overlapping planned operations or scheduled maintenance windows on the same machine.
- Timezone-aware timestamps or `planned_end_time <= planned_start_time`.

---

## 6. Adapter Replacement Procedure

1. Keep `ProductionSimulator` and `TemporaryScheduleAdapter` untouched.
2. Add `simulation/adapters/shree_schedule_adapter.py` subclassing `ScheduleAdapter` (see template in [docs/SIMULATOR_INTEGRATION_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_INTEGRATION_CONTRACT.md)).
3. Translate your `ScheduleResult` into `SimulatorScheduleInput` and call `result.validate_against_production(production_config)`.
4. Pass `ShreeScheduleAdapter()` to `ScenarioRunner(schedule_adapter=ShreeScheduleAdapter())`.

---

## 7. Unresolved Interface Decisions (Pending Shree)

1. Exact field names and container type of `ScheduleResult`.
2. Whether `ScheduleResult` uses `YYYY-MM-DD HH:MM:SS` timestamps or integer hour offsets from `start_time`.
3. Whether `ScheduleResult` embeds `JobSpec` objects or references job/operation IDs defined externally.
4. How `ScheduleResult` encodes scheduled maintenance windows (separate list vs. pseudo-tasks on machine timelines).
5. Anti-leakage check: confirm your optimizer never reads `handoff/simulator_only/PdM_failures.csv`.
