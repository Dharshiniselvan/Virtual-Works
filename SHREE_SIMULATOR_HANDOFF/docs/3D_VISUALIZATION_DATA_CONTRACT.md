# KAIROS 2027 — 3D Visualization Backend Data Contract

**Producer:** `simulation/` (`SimulationResult` in `simulation/models/results.py`)  
**Consumer:** Future 3D Production Visualization Layer  
**Status:** Backend contract **Implemented & Frozen** (3D renderer out of scope for current phase)

---

## 1. Design Guarantee

A future 3D frontend can reconstruct every machine state, stage layout, active job, operation progress, WIP buffer level, maintenance window, failure, and predicted risk warning directly from `SimulationResult` (JSON via `result.to_json()`), without fabricating animations or guessing operational events.

**Strict separation rule:** Predicted risk warnings (`EventType.RISK_WARNING`, `risk_signals_observed`) and actual failures (`EventType.MACHINE_FAILURE`) are **never** merged into a single event type.

---

## 2. Field Mapping from `SimulationResult` to 3D Scene

| 3D Concept | Exact Source in `SimulationResult` | Notes |
|---|---|---|
| Scenario & timeline bounds | `scenario_metadata.scenario_id`, `strategy_name`, `start_time`, `end_time`, `simulation_period_hours` | All timestamps are `YYYY-MM-DD HH:MM:SS` (naive); `time_step` is whole hours from `start_time`. |
| Production stages & layout | `production_config.stages[]` (`stage_id`, `name`, `sequence_order`, `position_3d.{x,y,z}`) | Ordered 3D zones; `position_3d` is configurable (`None` if omitted). |
| Machines & positions | `production_config.machines[]` & `machines[]` (`machine_id`, `stage_id`, `position_3d.{x,y,z}`, `model_type`, `age`) | Stable IDs `"M1"`..`"M100"`. |
| Final & historical machine states | `machines[].current_state`, `machines[].state_history[]` (`from_state`, `to_state`, `timestamp`, `time_step`, `reason`, `job_id`, `operation_id`) | States are strictly `IDLE`, `PROCESSING`, `FAILED`, `MAINTENANCE`, `REPAIR`. |
| Active job & operation | `machines[].current_job_id`, `machines[].current_operation_id`; `jobs[]` (`job_id`, `current_operation_id`, `current_stage_id`, `assigned_machine_id`, `job_status`) | `JobStatus`: `PENDING`, `IN_PROGRESS`, `INTERRUPTED`, `WAITING_MATERIAL`, `WAITING_BUFFER`, `COMPLETED`. |
| Operation & job progress | `machines[].processing_progress` (`0.0–1.0`), `jobs[].processing_progress`, `completed_operations`, `total_operations`; plus `events[]` `metadata` on `OPERATION_START` / `OPERATION_RESUMED` / `OPERATION_COMPLETION` | Event `metadata` carries `nominal_duration_hours`, `elapsed_work_hours`, `remaining_work_hours`. |
| Material & WIP buffers | `production_config.buffers[]` (`buffer_id`, `from_stage_id`, `to_stage_id`, `capacity`, `initial_quantity`), `materials[]`, and `BUFFER_CHANGE` / `MATERIAL_MOVEMENT` events | `BUFFER_CHANGE.metadata` provides `buffer_id`, `quantity`, `capacity` (and `buffer_full: true` when blocked). |
| Actual failures | `events[]` where `event_type == "MACHINE_FAILURE"` | `source == "historical_dataset"`, `metadata.components`, `metadata.during_simulated_maintenance`. |
| Planned maintenance | `events[]` where `event_type` in `{"MAINTENANCE_RECOMMENDED", "MAINTENANCE_SCHEDULED", "MAINTENANCE_START", "MAINTENANCE_COMPLETION"}` & `maintenance_records[]` | Distinguishes `RECOMMENDED` (no stoppage) from `SCHEDULED`/`EXECUTED`. |
| Repairs | `events[]` where `event_type` in `{"REPAIR_START", "REPAIR_COMPLETION"}` | Triggered after `MACHINE_FAILURE`. |
| Predicted risk warnings | `events[]` where `event_type == "RISK_WARNING"` & `risk_signals_observed[]` & `missing_risk_observations[]` | `RISK_WARNING.metadata` contains `risk_score`, `horizon`, `model_version`, `signal_source`. Missing rows are marked `UNAVAILABLE_MISSING_FEATURE_ROW`. |
| Downstream disruptions | `events[]` where `event_type` in `{"OPERATION_INTERRUPTED", "MATERIAL_SHORTAGE", "PRODUCTION_DELAY", "MACHINE_IDLE_WAIT"}` | Linked via `causal_event_ids` for highlighting disrupted downstream stages/machines. |

---

## 3. Deterministic State Reconstruction at Any Timestamp `t`

To render a frame at any replay timestamp `t` (`start_time <= t <= end_time`):

1. **Machine state:** Start every machine in `IDLE` at `start_time`. Apply all `machines[m].state_history` transitions with `transition.timestamp <= t`.
2. **Operation progress bar on machine `m`:**
   - If reconstructed state at `t` is `PROCESSING`, find the latest `OPERATION_START` or `OPERATION_RESUMED` event on `m` at `t_start <= t`.
   - Compute `elapsed = elapsed_work_hours + (t - t_start)` from event `metadata` and `progress = min(1.0, elapsed / nominal_duration_hours)`.
   - If state is `FAILED` or `REPAIR`, freeze progress at the latest `OPERATION_INTERRUPTED.metadata.worked_before_failure_hours` / `remaining_work_hours`.
3. **WIP buffer levels:** Initialize each `buffer_id` to `production_config.buffers[].initial_quantity`, then apply `BUFFER_CHANGE` events with `timestamp <= t` that carry `metadata.quantity`.
4. **Overlays (Risk vs. Failure vs. Maintenance):**
   - Render warning badge from `RISK_WARNING` events (`risk_score`, `horizon`) independently of failure state.
   - Render failure alert from `MACHINE_FAILURE` / `FAILED` state.
   - Render maintenance indicator from `MAINTENANCE` state (never from `MAINTENANCE_RECOMMENDED`).
