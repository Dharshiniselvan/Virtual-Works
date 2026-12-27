# KAIROS 2027 — Production Simulation & Operational Evidence Graph Engineering Audit Report

**Audit Date:** 2026-12-27  
**Auditor:** Independent Python Engineering & Architecture Review  
**Scope:** `simulation/`, `oeg/`, `handoff/` integration, and `docs/` contracts

---

## A. Audit Summary

### What Was Inspected
- **Workspace & repository state:** Checked `git status` / `git branch` (not a Git repository — no `.git/` directory present), Round 1 Work Pack docs (`PRD.md`, `TRD.md`, `MVP.md`, `MODULE_INTERFACE_CONTRACT.md`, `TEAM_WORKPLAN.md`, `EVALUATION.md`, `README.md`), and teammate-owned `handoff/` (`risk_signal/schema.py`, `risk_signal/predict.py`, `features.py`, `labels.py`, `train.py`, `data/model.joblib`, `data/features.csv`, `simulator_only/PdM_failures.csv`).
- **Simulation Engine (`simulation/`):** `time_utils.py`, `models/{production,state,events,results}.py`, `machine/manager.py`, `failure/loader.py`, `maintenance/handler.py`, `material_flow/tracker.py`, `adapters/{risk_adapter,schedule_adapter}.py`, `metrics/calculator.py`, `engine/simulator.py`, `scenario/{config,runner}.py`.
- **Operational Evidence Graph (`oeg/`):** `models.py`, `evidence.py`, `builder.py`, `traversal.py`, `serialization.py`.
- **Documentation & Tests:** `docs/SIMULATOR_ARCHITECTURE.md`, `docs/SIMULATOR_INTEGRATION_CONTRACT.md`, `docs/OEG_DESIGN.md`, and all pytest modules.

### What Was Verified Directly
- End-to-end execution of `RiskSignalProvider` against Janani's actual trained `HistGradientBoostingClassifier` (`handoff/data/model.joblib`) and `handoff/data/features.csv` on the Nov 1–2, 2015 Azure PdM window.
- Discrete-event ordering, machine state conservation, failure/maintenance isolation, WIP buffer limits, restart policies, and missing-data handling.
- Manual mathematical verification of throughput, makespan, utilization, job delays, accumulated machine-hours downtime, and elapsed wall-clock factory downtime.
- Node/edge/evidence provenance audit of `oeg/`, including resolving the root cause of the earlier 53 `CAUSED_BY` / 53 `PROPAGATED_TO` edge count.
- Full automated pytest suite (`21 passed, 0 failed, 0 skipped`).

### What Was Not Verifiable
- **Live integration with Shree's `ScheduleResult`:** Shree's Scheduling Optimization module is not yet in the workspace. Integration readiness is verified up to the `ScheduleAdapter` / `SimulatorScheduleInput` boundary and tested with a mock external adapter (`_FutureShreeMockAdapter`), while exact field mapping from Shree's final class remains pending.
- **Live Streamlit dashboard / 3D frontend rendering:** Out of scope for this backend audit; verified via JSON serialization and field inspection of `SimulationResult`.

---

## B. Critical Findings & Confirmed Fixes

| # | Severity | Area | Confirmed Issue | Impact | Applied Fix |
|---|---|---|---|---|---|
| 1 | **High** | `simulation/engine/simulator.py` | Synchronous `try_dispatch_ready_operations` and `try_start_maintenance` inside `_PRIO_RECOVERY_DONE` (0) and `_PRIO_OP_DONE` (1) could start an operation or maintenance at timestamp `t` *before* a `_PRIO_FAILURE` (2) at the exact same timestamp `t` popped from the queue. | Premature operation start followed by immediate 0-hour interruption at `t`. | Replaced synchronous calls in completion handlers with deduplicated queued `MAINT_CHECK` (`_PRIO_MAINT_START = 4`) and `DISPATCH` (`_PRIO_DISPATCH = 6`) events so all completions and failures at `t` settle before any new starts. |
| 2 | **High** | `oeg/builder.py` & `simulation/engine/simulator.py` | `oeg/builder.py` unconditionally generated both `CAUSED_BY` and `PROPAGATED_TO` for every `causal_event_ids` link (including 21 normal material/buffer/job movements, 12 repair workflow steps, and 3 operation starts). Additionally, `simulator.py` fell back to `comp_ev.event_id` when a delayed operation finished late due to prior machine downtime. | Overstated `PROPAGATED_TO` count (`53` in earlier sample) and created a spurious `OPERATION_COMPLETION -> PRODUCTION_DELAY` edge. | Restricted `PROPAGATED_TO` strictly to disruption/consequence chains; used `ASSOCIATED_WITH` for normal operational flow and `CAUSED_BY` for recovery steps; tracked `machine_last_disruption` on delayed starts instead of falling back to `comp_ev.event_id`. Sample `PROPAGATED_TO` dropped from `53` to `15` verified disruption edges. |
| 3 | **High** | `simulation/metrics/calculator.py` | When some jobs remained incomplete at `end_time`, throughput divided `completed_jobs_count` by the subset `makespan_hours` rather than `total_period_hours`, inflating throughput. `ProductionMetrics` also lacked wall-clock factory downtime separate from machine-hours. | Distorted throughput on partial runs and potential confusion between machine-hours and elapsed factory downtime. | Used `total_period_hours` as throughput denominator when any job is incomplete; retained accumulated machine-hours fields and added `elapsed_factory_planned_maintenance_hours`, `elapsed_factory_unexpected_failure_hours`, and `elapsed_factory_any_downtime_hours` computed by interval union. |
| 4 | **Medium** | `simulation/machine/manager.py` | `MachineOutput.processing_progress` read `op.elapsed_work_hours`, which was not updated at `end_time` for in-progress operations. | Reported `0.0` instead of actual partial progress at simulation horizon end. | Updated active operation `elapsed_work_hours` / `remaining_work_hours` in `finalize_horizon(end_time, operations_by_id=...)`. |
| 5 | **Medium** | `simulation/adapters/risk_adapter.py` & `simulation/models/results.py` | Passing only one of `model_path`/`features_path` silently returned `[]`; `query_at_time` did not enforce `require_whole_hours=True`; `NaN` horizons were not normalized; unavailable risk queries were only implicit omissions. | Silent misconfiguration and lack of explicit missing-prediction audit trail. | Enforced paired `model_path`/`features_path` check, `require_whole_hours=True`, `NaN -> None` horizon normalization, and explicit `SimulationResult.missing_risk_observations`. |
| 6 | **Medium** | `simulation/adapters/schedule_adapter.py` | `SimulatorScheduleInput` and `TemporarySchedulePayload` enforced `min_length=1` on `jobs` and `assignments`. | Rejected valid empty/maintenance-only schedules. | Allowed empty schedules (`jobs=[]`, `assignments=[]`) while still rejecting missing assignments for non-empty jobs. |
| 7 | **Low** | `simulation/engine/simulator.py` | `MAINTENANCE_COMPLETION` checked `state == MAINTENANCE` without an active window ID token; `OPERATION_START`/`RESUMED`/`COMPLETION` omitted structured duration metadata. | Potential stale maintenance completion edge case and harder 3D progress reconstruction. | Added `active_maintenance_by_machine` token guard and structured `nominal_duration_hours` / `elapsed_work_hours` / `remaining_work_hours` event metadata. |

**Data Leakage Check:** `handoff/simulator_only/PdM_failures.csv` is read **exclusively** by `simulation/failure/loader.py`. Neither `simulation/adapters/risk_adapter.py`, `handoff/risk_signal/`, nor `simulation/adapters/schedule_adapter.py` imports or accesses failure labels.

---

## C. Risk Model Integration (Real Trained Model)

- **Inspected artifacts:** `handoff/risk_signal/schema.py`, `handoff/risk_signal/predict.py`, `handoff/features.py`, `handoff/data/model.joblib` *(note: prompt referred to `handoff/model.joblib`; actual location inside Janani's package is `handoff/data/model.joblib`)*, `simulation/adapters/risk_adapter.py`.
- **Actual execution result (`test_real_trained_model_integration_with_missing_rows_and_isolation`):**
  - Loaded `handoff/data/model.joblib` (`HistGradientBoostingClassifier`, `azure-hgb-v1`, `horizon=24`) and `handoff/data/features.csv` cleanly without modifying Janani's package.
  - Evaluated `("M15", "M69", "M90", "M26", "M43", "M78")` across 5 checkpoints (`time_step` `0, 6, 12, 18, 24` from `start_time="2015-11-01 00:00:00"` to `"2015-11-02 00:00:00"`): `30` queries yielded **`27` observed signals** (`source="model"`, `horizon=24`) and **`3` explicit missing observations** (`M15`, `M69`, `M90` at `2015-11-01 06:00:00`, `time_step=6`, whose exact failure-moment feature rows were stripped by `labels.py`).
  - **Real prediction example at `time_step=0` (`2015-11-01 00:00:00`):**
    - `M15`: `0.9999612529024638` (6h before `2015-11-01 06:00:00` failure)
    - `M69`: `0.9999513559297886`
    - `M90`: `0.9999369226902928`
    - `M26`: `1.7245505923949786e-06` (safe at `t=0`, rises to `0.9998996842341421` at `t=6`, 24h before `2015-11-02 06:00:00` failure)
- **Missing-data handling:** Missing feature rows emit `MissingRiskObservation(status="UNAVAILABLE_MISSING_FEATURE_ROW")` and are **never** filled with `0.0` risk or interpreted as machine failures.
- **Dependency issues:** None in the current environment (`scikit-learn==1.9.1` matches Janani's artifact).

---

## D. Simulation Correctness

- **Event priority order (`(timestamp, priority, sequence_id)`):** `0` Recovery completion -> `1` Operation completion -> `2` Machine failure -> `3` Repair start -> `4` Maintenance start/check -> `5` Risk check -> `6` Operation dispatch. Documented and justified in [docs/SIMULATOR_ARCHITECTURE.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_ARCHITECTURE.md).
- **Verified behaviours:**
  - Single-job machine capacity (`capacity=1`) enforced; concurrent start raises `RuntimeError`.
  - Failed machines cannot start or continue operations; repair restores `IDLE`.
  - `RESUME_REMAINING` and `RESTART_OPERATION` policies behave deterministically on interrupted work.
  - `RECOMMENDED` maintenance never stops machines; only `SCHEDULED` maintenance executes planned downtime (`EXECUTED`).
  - Historical failures occurring during simulated maintenance are still recorded honestly without claiming prevention.
  - Finite WIP buffer capacities (`MaterialFlowTracker`) strictly prevent `quantity > capacity`, blocking upstream completion in `WAITING_BUFFER` and draining when downstream consumes.
  - Deterministic seed reproducibility verified (`res_a.model_dump() == res_b.model_dump()`).

---

## E. Metric Validation

### Clarified Definitions
- **Accumulated machine downtime (`planned_maintenance_downtime_hours`, `unexpected_failure_downtime_hours`, `total_downtime_hours`):** Sum of downtime hours across all machines (**machine-hours**).
- **Elapsed factory downtime (`elapsed_factory_planned_maintenance_hours`, `elapsed_factory_unexpected_failure_hours`, `elapsed_factory_any_downtime_hours`):** Wall-clock hours covered by the **interval union** across machines reconstructed from `state_history`, ensuring simultaneous downtimes are never double-counted.
- **Machine utilization:** `processing_time_hours / total_production_time_hours` (calendar simulation period, ensuring downtime lowers utilization). Per-machine state conservation holds: `processing + idle + planned_maintenance + unexpected_failure == total_period_hours`.
- **Throughput & Makespan:** `makespan_hours` is latest completion minus `start_time`; `throughput_jobs_per_hour` divides `completed_jobs_count` by `makespan_hours` when all jobs finish, or by `total_production_time_hours` when jobs remain incomplete at `end_time`.
- **Job delay vs. tardiness:** `delay_hours` is schedule-relative (`actual_completion_time - planned_end_time`) unless explicit `due_time` is configured.

### Manual Calculation Verification (`test_deterministic_metrics_and_elapsed_vs_accumulated_downtime`)
10.0h horizon, 3 machines (`M1`, `M2`, `M3`), 1 job (2h + 2h + 1h):
- `M1` maintenance `[00:00, 02:00]` (2h), `M2` maintenance `[01:00, 03:00]` (2h) -> **4.0 machine-hours**, **3.0h elapsed factory planned maintenance** (`[00:00, 03:00]`).
- `M2` failure/repair `[05:00, 08:00]` (3h), `M3` failure/repair `[06:00, 09:00]` (3h) -> **6.0 machine-hours**, **4.0h elapsed factory unexpected failure** (`[05:00, 09:00]`), **7.0h elapsed any downtime**.
- Job `J1` planned end `07:00`, actual completion `10:00` -> `makespan=10.0h`, `throughput=0.1 jobs/h`, `delay=3.0h`, utilization `M1=0.2, M2=0.2, M3=0.1`. All assertions matched exactly.

---

## F. OEG Validation

- **Structure & provenance:** Built on `nx.MultiDiGraph` with `EvidenceStore` preserving `evidence_id`, `source`, `timestamp`, `related_entity`, `evidence_type`, `supporting_event`, `confidence`, `tier` (`direct_operational_event`, `observed_consequence`, `derived_relationship`, `uncertain_explanation`), and `provenance` (`observed`, `model_output`, `assumption`, `inference`, `recommendation`, `simulated_outcome`). Uses `EVALUATED_BY`, never `VALIDATED_BY`.
- **Causality audit result on `SAMPLE_NOV2015` (post-fix):**
  - `89` nodes, `170` edges, `259` evidence items (`ASSOCIATED_WITH`: `46`, `OCCURRED_ON`: `46`, `CAUSED_BY`: `27`, `AFFECTED`: `16`, `PROPAGATED_TO`: `15`, `DELAYED`: `10`, `EVALUATED_BY`: `8`, `INTERRUPTED`: `2`).
  - All `15` `PROPAGATED_TO` edges trace verified disruption chains (`FAIL_M15 -> JOB_001_OP_1 interrupted -> JOB_001_OP_2 shortage/delay -> JOB_001_OP_3 shortage/delay`, and `FAIL_M69 -> JOB_002_OP_2 delay + JOB_002_OP_3 shortage/delay`).
  - Coincident unrelated job (`JOB_002` in `test_oeg_does_not_create_unsupported_causal_edges_for_coincident_events`) and undisrupted runs (`test_oeg_no_propagation_edges_in_undisrupted_run`) produce zero unsupported causal/propagation edges.
  - Probabilistic `RiskSignal` warnings connect only via `ASSOCIATED_WITH` (`uncertain_explanation`).

---

## G. Shree Integration Readiness

- **Contract:** [docs/SIMULATOR_INTEGRATION_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_INTEGRATION_CONTRACT.md) documents `SimulatorScheduleInput`, `TemporaryScheduleAdapter`, the `ScheduleAdapter` ABC, `SimulationResult`, and a concrete `ShreeScheduleAdapter` integration template.
- **Required from Shree:** Mapping from her `ScheduleResult` to `PlannedOperationAssignment` (`job_id`, `operation_id`, `assigned_machine_id`, `planned_start_time`, `planned_end_time`) and `ScheduledMaintenanceWindow` (`maintenance_id`, `machine_id`, `scheduled_start_time`, `duration_hours`), plus `jobs` (`JobSpec`).
- **Remaining dependency:** Shree's finalized `ScheduleResult` Python module is not yet delivered; swapping in `ShreeScheduleAdapter` requires zero changes to `ProductionSimulator` or `oeg/`.

---

## H. 3D Visualization Readiness

- **Available in `SimulationResult`:**
  - `StageConfig.stage_id`, `name`, `sequence_order`, `position_3d`
  - `MachineConfig` / `MachineOutput`: `machine_id`, `stage_id`, `position_3d`, `current_state`, `state_history`, `current_job_id`, `current_operation_id`, `processing_progress`
  - `JobOutput`: `job_id`, `current_operation_id`, `current_stage_id`, `assigned_machine_id`, `processing_progress`, `job_status`
  - `MaterialOutput` & `BUFFER_CHANGE` events (`buffer_id`, `quantity`, `capacity`)
  - Distinct event types (`MACHINE_FAILURE`, `MAINTENANCE_START`/`COMPLETION`, `REPAIR_START`/`COMPLETION`, `RISK_WARNING`, `MATERIAL_SHORTAGE`, `PRODUCTION_DELAY`, `MACHINE_IDLE_WAIT`), all with `timestamp`, `time_step`, and `scenario_metadata.scenario_id`.
- **Missing fields found & fixed during audit:**
  - Partial `processing_progress` at `end_time` was `0.0` (fixed in `MachineManager.finalize_horizon`).
  - `OPERATION_START` / `OPERATION_RESUMED` / `OPERATION_COMPLETION` lacked structured duration numbers in `metadata` (added `nominal_duration_hours`, `elapsed_work_hours`, `remaining_work_hours` so 3D replay can interpolate progress without parsing strings).
- **Optional note:** `position_3d` defaults to `None` if callers construct `ProductionConfig` manually instead of `build_three_stage_azure_config`; layout coordinates remain configurable by the 3D/scenario layer.

---

## I. Test Results

- **Command:** `python -m pytest simulation/tests oeg/tests -v`
- **Result:** **`21 passed, 0 failed, 0 skipped`** in `10.89s`.
- **New tests added during audit (6 tests):**
  - `simulation/tests/test_real_risk_model_integration.py`:
    1. `test_real_trained_model_integration_with_missing_rows_and_isolation`
    2. `test_risk_provider_rejects_partial_paths_and_non_whole_hour_queries`
  - `simulation/tests/test_metrics_and_edge_cases.py`:
    3. `test_deterministic_metrics_and_elapsed_vs_accumulated_downtime`
    4. `test_incomplete_horizon_throughput_and_partial_operation_progress`
    5. `test_simultaneous_op_completion_and_failure_and_failure_during_maintenance`
  - `oeg/tests/test_oeg.py`:
    6. `test_oeg_no_propagation_edges_in_undisrupted_run`
- **Post-fix demo check:** `python -m simulation.demo` exited `0` (verified `NOV2015_RUN_TO_FAILURE` vs. `NOV2015_PLANNED_MAINT` comparison and OEG traversal).

---

## J. Remaining Team Decisions

1. Final default repair duration per component (`comp1`–`comp4`) and default planned maintenance duration.
2. Final operation interruption policy (`resume_remaining` vs. `restart_operation`) across all four evaluation strategies.
3. Final risk alarm threshold and Maintenance Decision Engine policy parameters.
4. Final manufacturing stage mapping / job workload profile for the full Nov–Dec 2015 four-strategy benchmark.
5. Exact schema handoff for Shree's `ScheduleResult` and Sindhu's `DashboardPayload`.

---

## K. Final Status

**CONDITIONALLY READY — implementation works, but specified dependencies remain.**

The Production Simulation Engine (`simulation/`) and Operational Evidence Graph (`oeg/`) are verified, tested (21/21 passing including Janani's real trained `model.joblib` integration), and evidence-consistent; full pipeline readiness awaits Shree's `ScheduleResult` schema adapter and team confirmation of the open policy/benchmark parameters listed in Section J.
