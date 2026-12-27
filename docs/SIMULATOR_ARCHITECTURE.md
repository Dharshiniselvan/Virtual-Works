# KAIROS 2027 — Production Simulator Architecture

**Module Owner:** Dharshini  
**Status:** Implemented (core discrete-event engine, machine state, failure/repair, maintenance tracking, WIP buffers, metrics, scenario runner)

---

## 1. Layered Architecture

```text
Production Model (simulation/models/production.py)
        │
        ▼
Machine-State Management (simulation/machine/manager.py)
        │
        ▼
Discrete-Event Handling (simulation/engine/simulator.py)
        │
        ├──► Failure & Repair Handling (simulation/failure/loader.py)
        ├──► Maintenance Lifecycle (simulation/maintenance/handler.py)
        └──► Material / WIP Tracking (simulation/material_flow/tracker.py)
        │
        ▼
Scenario Execution (simulation/scenario/config.py, runner.py)
        │
        ▼
Simulation Outputs (simulation/models/results.py, simulation/metrics/calculator.py)
        │
        ▼
Operational Evidence Graph (oeg/builder.py — separate module)
```

---

## 2. Implementation Status Summary

| Component | Status | Notes |
|---|---|---|
| Production model (`StageConfig`, `MachineConfig`, `BufferConfig`, `JobSpec`, `OperationSpec`) | **Implemented** | Supports configurable 3-stage (or N-stage) topologies, machine eligibility, and finite WIP buffers |
| Machine-state manager (`IDLE`, `PROCESSING`, `FAILED`, `MAINTENANCE`, `REPAIR`) | **Implemented** | Enforces single-job capacity, blocks failed machines, preserves full `state_history` |
| Failure & repair handling (`HistoricalFailureRepository`, `RepairPolicy`, `RestartPolicy`) | **Implemented** | Reads `handoff/simulator_only/PdM_failures.csv` in isolation from prediction/scheduling |
| Maintenance tracking (`RECOMMENDED`, `SCHEDULED`, `EXECUTED`) | **Implemented** | Recommendations never stop machines; planned vs. unexpected downtime separated |
| Material / WIP tracker (`MaterialFlowTracker`) | **Implemented** | Tracks per-stage WIP, finite buffer capacities, blocking (`WAITING_BUFFER`), and shortages |
| Discrete-event engine (`ProductionSimulator`) | **Implemented** | `heapq` event queue with deterministic `(timestamp, priority, seq)` ordering |
| `RiskSignalProvider` (`handoff/risk_signal`) | **Implemented** | Integrates Janani's schema/predictor without duplication; missing rows omitted (`skip_missing=True`) |
| `TemporaryScheduleAdapter` | **Implemented** | Temporary baseline adapter until Shree's `ScheduleResult` is finalized |
| Shree `ScheduleResult` adapter | **Pending integration** | Isolated behind `ScheduleAdapter` boundary |
| Dashboard / 3D rendering | **Out of scope** | `SimulationResult` includes `position_3d`, progress, states, and events for future UI consumption |

---

## 3. Time & Dataset Conventions

- **Time units:** Hours consistently across all processing, repair, maintenance, and metric durations.
- **Timestamps:** Naive `YYYY-MM-DD HH:MM:SS` strings with no timezone conversion (`simulation/time_utils.py`).
- **`time_step`:** Whole hours elapsed since `start_time` (always passing `start_time` explicitly, matching `handoff/risk_signal/predict.py`).
- **Historical dataset:** Azure Predictive Maintenance (`handoff/data/PdM_machines.csv`, `handoff/simulator_only/PdM_failures.csv`), supporting the Nov–Dec 2015 evaluation window and custom start/end windows.

---

## 4. Discrete-Event Priority Rules & Justification

When multiple discrete events share the exact same timestamp `t`, `ProductionSimulator` resolves them in strict deterministic order `(timestamp, priority, sequence_id)`:

| Priority | Event Kind | Rationale |
|---:|---|---|
| `0` | `MAINTENANCE_COMPLETION`, `REPAIR_COMPLETION` | Recovery completes first at `t` so machines become `IDLE` and update availability before new failures or dispatches at `t`. |
| `1` | `OPERATION_COMPLETION` | Operations finishing their final work at `t` complete cleanly and release WIP to downstream buffers before any failure at `t`. |
| `2` | `MACHINE_FAILURE` | Ground-truth failures at `t` transition machines to `FAILED` and interrupt active operations **before** any new maintenance or operation dispatch can start at `t`. |
| `3` | `REPAIR_START` | Failed machines enter `REPAIR` after failure processing (when `repair_delay_hours == 0`). |
| `4` | `MAINTENANCE_START`, `MAINT_CHECK` | Deferred or scheduled maintenance starts only after completions and failures at `t` have settled. |
| `5` | `RISK_CHECK` | Periodic `RiskSignalProvider` queries run against current state without interfering with physical transitions. |
| `6` | `DISPATCH` | Ready operations start **last** at `t`, ensuring operations only dispatch onto machines verified `IDLE` after all completions, failures, and maintenance starts at `t`. |

---

## 5. Machine State & Interruption Rules

1. Permitted states: `IDLE`, `PROCESSING`, `FAILED`, `MAINTENANCE`, `REPAIR`.
2. Capacity is strictly `1` job/operation per machine at a time.
3. Failed machines cannot start or continue operations.
4. Every transition emits both a `MachineStateTransition` record and a timestamped `SimulationEvent`.
5. Interrupted operations follow the configured `RestartPolicy`:
   - `resume_remaining` (**Configurable** default): resumes remaining work hours after repair.
   - `restart_operation`: discards partial work and restarts full nominal duration after repair.
6. Repair timing follows `RepairPolicy` (`repair_delay_hours`, `default_repair_duration_hours`, optional `component_repair_durations_hours`).

---

## 6. Ground-Truth Failure Isolation

`simulation/failure/loader.py` is the **only** module permitted to read `handoff/simulator_only/PdM_failures.csv`. Risk prediction (`handoff/risk_signal/`), external Maintenance Decision Engines, and Scheduling Optimization never receive future failure timestamps or labels.

---

## 7. Historical Replay vs. Counterfactual Simulation & Known Limitations

The simulator supports two explicitly separated execution assumptions controlled by `ProductionConfig.enable_counterfactual_maintenance_prevention`:

1. **Strict Historical Replay (`enable_counterfactual_maintenance_prevention=False`, default):**
   - Simulated maintenance interventions (`SCHEDULED` -> `EXECUTED`) record planned downtime in the simulator, but **never** modify recorded sensor telemetry, future `RiskSignal` scores, or historical `PdM_failures.csv` failure events.
   - The simulator never suppresses historical failures or claims real-world failure prevention.
2. **Counterfactual Maintenance Prevention (`enable_counterfactual_maintenance_prevention=True`):**
   - Explicit counterfactual simulation assumption aligned with machine-level risk prediction: Round 1 preventive maintenance services all four Azure PdM components (`serviced_components=["comp1", "comp2", "comp3", "comp4"]`) by default without inspecting historical failure records.
   - Only the isolated simulator-side ground-truth evaluator checks whether an `EXECUTED` maintenance window on the same machine covering the failed component completed within the configurable prevention window (`0 < failure_time - maintenance_end_time <= prevention_window_hours`, default `24.0` hours).
   - Eligible component failures are suppressed **within that simulation run only** and recorded explicitly in `SimulationResult.suppressed_failures` (`SuppressedFailureRecord`), `EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL`, and OEG `CounterfactualSuppression` nodes (`provenance="assumption"`).
   - Failures outside the prevention window (including `delta <= 0` or `delta > prevention_window_hours`), failures on other machines, uncovered components, recommendations (`RECOMMENDED`), and scheduled-but-unexecuted maintenance remain active.
   - **Post-maintenance alert suppression:** When `enable_counterfactual_maintenance_prevention=True` and maintenance executes on a machine, maintenance-triggering alerts (`RISK_WARNING`) and duplicate recommendations for that machine are suppressed until the corresponding counterfactual suppressed failure timestamp passes (bounded by `prevention_window_hours` if no failure occurs, never indefinite). Original `RiskSignalSnapshot` values in `risk_signals_observed` are never altered, deleted, or hidden, and unrelated machines remain unaffected.
   - Historical CSV files, `HistoricalFailureRepository` records, sensor telemetry, and model risk scores remain strictly unmodified; suppressed failures are never claimed as proven real-world prevention.

- **Job delay definition:** Following `EVALUATION.md`, job tardiness is not assumed without explicit due dates. `JobOutput.delay_hours` measures schedule-relative completion deviation (`actual_completion_time - planned_end_time`) unless `JobSpec.due_time` is explicitly provided.
- **Deterministic baseline dispatch:** Without Shree's optimization module, `TemporaryScheduleAdapter` builds a feasible greedy list schedule; multi-objective rescheduling awaits Shree's module.
