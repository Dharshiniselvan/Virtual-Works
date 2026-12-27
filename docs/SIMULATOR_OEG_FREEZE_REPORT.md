# KAIROS 2027 — Simulation & OEG Module Freeze Report

**Freeze Date:** 2026-12-27  
**Module Owner:** Dharshini (Production Simulation Engine `simulation/` & Operational Evidence Graph `oeg/`)  
**Related Reports:** [docs/SIMULATOR_OEG_AUDIT_REPORT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_OEG_AUDIT_REPORT.md)

---

## 1. Final Module Status

**CONDITIONALLY READY**

Both `simulation/` and `oeg/` are verified, deterministic, evidence-consistent, and integrated with Janani's trained Risk Prediction module (`handoff/risk_signal/` + `handoff/data/model.joblib`). Full end-to-end team pipeline readiness remains conditional on two external/team items:
1. Delivery of Shree's finalized `ScheduleResult` schema to implement `ShreeScheduleAdapter(ScheduleAdapter)`.
2. Team confirmation of open policy/benchmark parameters (repair/maintenance durations, restart policy across strategies, risk alarm thresholds, and full Nov–Dec 2015 job workload).

---

## 2. Verified Functionality & Public Interface Freeze

### Stable Public Interfaces (Safe for Team Integration)
- **`simulation/__init__.py`**:
  - Configuration & specs: `ProductionConfig`, `StageConfig`, `MachineConfig`, `BufferConfig`, `JobSpec`, `OperationSpec`, `Position3D`, `RepairPolicy`, `RestartPolicy`.
  - Execution & scenarios: `ProductionSimulator.run(...)`, `ScenarioDefinition`, `ScenarioRunner.run_scenario(...)`, `ScenarioRunner.run_comparison(...)`, `ScenarioComparisonRow`, `build_three_stage_azure_config(...)`, `build_sequential_jobs(...)`.
  - Integration boundaries: `ScheduleAdapter`, `SimulatorScheduleInput`, `PlannedOperationAssignment`, `TemporaryScheduleAdapter`, `TemporarySchedulePayload`, `RiskSignalProvider`.
  - Output contracts: `SimulationResult` (`.to_json()` / `.model_validate_json(...)`), `MachineOutput`, `JobOutput`, `MaterialOutput`, `SimulationEvent`, `ProductionMetrics`, `ScenarioMetadata`, `RiskSignalSnapshot`, `MissingRiskObservation`.
  - Maintenance & failure boundaries: `MaintenanceRecommendation`, `ScheduledMaintenanceWindow`, `MaintenanceRecord`, `MaintenanceStatus`, `HistoricalFailureRepository`, `FailureRecord`.
- **`oeg/__init__.py`**:
  - Builder & queries: `build_oeg_from_simulation(result)`, `get_machine_evidence(graph, machine_id)`, `get_job_evidence(graph, job_id)`, `trace_disruption_impact(graph, disruption_id)`, `get_propagation_paths(graph, disruption_id)`, `get_supporting_events_for_edge(graph, source_id, target_id, relationship=None)`, `calculate_affected_jobs_and_stages(graph, disruption_id=None)`.
  - Serialization & models: `export_oeg_to_model(graph)`, `export_oeg_to_dict(graph)`, `export_oeg_to_json(graph)`, `OEGExport`, `OEGNode`, `OEGEdge`, `OEGNodeType`, `OEGEdgeType`, `EvidenceItem`, `EvidenceTier`, `ProvenanceCategory`.

### Internal Implementation Details (Do Not Depend Upon Externally)
- `simulation.engine.simulator._QueuedEvent` and internal priority constants (`_PRIO_*`).
- `simulation.machine.manager.MachineRuntime` and `simulation.material_flow.tracker.BufferRuntime`.
- Exact sequential numbering patterns of generated IDs (`EVT_000001`, `EVID_000001`, `FAIL_M15_0001`).

---

## 3. Real-Model Integration Evidence

Verified against Janani's actual trained `HistGradientBoostingClassifier` (`handoff/data/model.joblib`, `azure-hgb-v1`) and `handoff/data/features.csv` without modifying any file inside `handoff/`:
- **Representative 72h × 10-machine verification run (`2015-11-01 00:00:00` to `2015-11-04 00:00:00`, hourly checkpoints):**
  - **Machines tested:** `('M1', 'M2', 'M3', 'M5', 'M15', 'M26', 'M43', 'M69', 'M78', 'M90')` (10 machines)
  - **Total queries:** `730` (`73` timestamps × `10` machines)
  - **Predictions generated:** `724` (all with `source='model'`, `horizon=24`, `model_version='azure-hgb-v1'`)
  - **Unavailable predictions:** `6` (explicitly recorded in `missing_risk_observations` for `M15`, `M69`, `M90` at `2015-11-01 06:00:00` `time_step=6`, and `M26`, `M43`, `M78` at `2015-11-02 06:00:00` `time_step=30`—exact failure-moment rows omitted by `labels.py`)
  - **Mock fallback used:** `False` (`sources == {'model'}`)
  - **Risk warnings emitted (`>= 0.5`):** `90` (`RISK_WARNING` events); actual historical failures occurred: `6`.
- **Scope caveat:** Tested over a 72-hour, 10-machine Nov 2015 sample (not all 100 machines across full Nov–Dec 2015 in one simulation run).
- **Automated test (`test_real_trained_model_integration_with_missing_rows_and_isolation`):** Verified 27 predictions + 3 `UNAVAILABLE_MISSING_FEATURE_ROW` records across 5 checkpoints on 6 machines.

---

## 4. Data Leakage Verification

- **Feature & training pipeline inspection (`handoff/`):**
  - `handoff/features.py`: Uses strictly backward-looking `rolling(3)` / `rolling(24)` sensor means/stds, backward-looking 24h error counts, and backward `pd.merge_asof` (`maint <= datetime`) for `days_since_comp1..4`. No future telemetry or failure columns are used.
  - `handoff/labels.py`: Forward 24h failure lookahead (`allow_exact_matches=False`, `tolerance=24h`) was used only to generate `label` during dataset preparation, dropping exact failure timestamps and the last 24h.
  - `handoff/train.py`: Enforces a 24h gap (`train < 2015-08-31`, `val` `2015-09-01`..`2015-10-30`) separating training from validation and held-out Nov–Dec 2015 test data.
  - `handoff/data/features.csv`: `label` column is completely absent (verified: `'label' in features.csv == False`).
  - `handoff/risk_signal/predict.py` & `simulation/adapters/risk_adapter.py`: Query strictly exact `datetime == at_time` rows with `start_time` passed explicitly and `require_whole_hours=True`.
- **Ground-truth failure isolation:** Codebase scan confirmed `handoff/simulator_only/PdM_failures.csv` is loaded **only** by `simulation/failure/loader.py` (`HistoricalFailureRepository`). No prediction, maintenance decision, or schedule adapter accesses future failure records.

---

## 5. OEG Relationship Verification

Inspected `oeg/builder.py`, `oeg/traversal.py`, `oeg/evidence.py`, and `oeg/serialization.py`, and verified every `CAUSED_BY` (`27` edges) and `PROPAGATED_TO` (`15` edges) relationship on `OEG_VERIFY` (`2015-11-01 00:00` to `2015-11-02 12:00`):
- **Every `CAUSED_BY` & `PROPAGATED_TO` edge:** Verified non-empty `supporting_event_ids` present in `SimulationResult.events` and traceable `EvidenceItem` in `EvidenceStore`.
- **Normal flow vs. disruption:** Normal operational sequences (`MATERIAL_MOVEMENT -> BUFFER_CHANGE`, `OPERATION_COMPLETION -> MATERIAL_MOVEMENT`, `MATERIAL_MOVEMENT -> JOB_MOVEMENT`) use `ASSOCIATED_WITH` (`direct_operational_event`). Clean undisrupted runs produce `0` `PROPAGATED_TO` and `0` `CAUSED_BY` edges.
- **Four epistemic tiers clearly separated:**
  1. `direct_operational_event` (e.g., `FailureEvent EVT_000010 --OCCURRED_ON--> Machine M15`)
  2. `observed_consequence` (e.g., `FailureEvent EVT_000010 --INTERRUPTED--> Operation JOB_001_OP_1`, `MaterialShortage EVT_000024 --AFFECTED--> Stage STAGE_2`)
  3. `derived_relationship` (e.g., `EVT_000010 --PROPAGATED_TO--> EVT_000011 (OPERATION_INTERRUPTED) --PROPAGATED_TO--> EVT_000024 (MATERIAL_SHORTAGE) --PROPAGATED_TO--> EVT_000026 (PRODUCTION_DELAY) --PROPAGATED_TO--> EVT_000045 (MATERIAL_SHORTAGE Stage 3)`)
  4. `uncertain_explanation` (e.g., `RiskSignal EVT_000001 --ASSOCIATED_WITH--> Machine M15`, `provenance="model_output"`, `risk_score=0.999961`, never marked causal).
- **Evaluation edge:** Uses `EVALUATED_BY`, never `VALIDATED_BY`.

---

## 6. Metric Validation

Verified manually and via automated tests (`test_deterministic_metrics_and_elapsed_vs_accumulated_downtime`, `test_incomplete_horizon_throughput_and_partial_operation_progress`):
- **Accumulated machine-hours vs. elapsed factory downtime:** Kept strictly separate (`planned_maintenance_downtime_hours` / `unexpected_failure_downtime_hours` vs. `elapsed_factory_planned_maintenance_hours` / `elapsed_factory_unexpected_failure_hours` / `elapsed_factory_any_downtime_hours` via interval union with zero double-counting).
- **Throughput & makespan:** Partial runs divide `completed_jobs_count` by `total_production_time_hours` so incomplete runs cannot inflate throughput.
- **Utilization & state conservation:** Verified `processing + idle + planned_maintenance + unexpected_failure == total_period_hours` for every machine.
- **Reproducibility:** Verified identical configurations and random seeds yield bit-identical `SimulationResult.model_dump()` outputs.

---

## 7. Test Results

- **`python -m pytest simulation/tests oeg/tests -v` (full repository with data/model):** **`29 passed, 0 failed, 0 skipped`** (all 29 tests executed and passed, including real `model.joblib` integration, all-four `serviced_components` counterfactual suppression & 24h window boundaries, post-maintenance alert suppression & bounded expiration, shared preventive maintenance duration enforcement, matched scenario validation, preloaded `RiskSignalProvider` scenario ID propagation, deterministic metrics, edge cases, and OEG counterfactual visibility).
- **Standalone lightweight review package (`python -m pytest simulation/tests oeg/tests -k "not test_nov_2015_azure_pdm_historical_failures_end_to_end" -v`):** **`27 passed, 1 skipped, 1 deselected`** (`test_real_trained_model_integration_with_missing_rows_and_isolation` skipped via `@pytest.mark.skipif` because `model.joblib` and CSVs are excluded; `test_nov_2015_azure_pdm_historical_failures_end_to_end` requires the complete original workspace with `handoff/data/PdM_machines.csv` and `handoff/simulator_only/PdM_failures.csv`).
- **`python -m simulation.demo`**: Exited `0` (`NOV2015_RUN_TO_FAILURE` vs. `NOV2015_PLANNED_MAINT` comparison + OEG traversal).
- No tests were weakened or skipped to obtain passing results (real-model test uses `@pytest.mark.skipif` only if local data artifacts are absent, and executed & passed on disk).

---

## 8. Shree Integration Handoff & 9. 3D Data Contract

- **Shree handoff:** Documented in [docs/SHREE_INTEGRATION_HANDOFF.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SHREE_INTEGRATION_HANDOFF.md) and [docs/SIMULATOR_INTEGRATION_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_INTEGRATION_CONTRACT.md). Defines exact `SimulatorScheduleInput` inputs, `SimulationResult` outputs, fail-fast validation rules, and `ScheduleAdapter` replacement without altering `ProductionSimulator`.
- **3D data contract:** Documented in [docs/3D_VISUALIZATION_DATA_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/3D_VISUALIZATION_DATA_CONTRACT.md). Maps every stage, machine, 3D position, state history, progress metadata, WIP buffer change, maintenance, failure, and risk warning field for deterministic replay.

---

- **Historical Replay vs. Counterfactual Simulation (`ProductionConfig.enable_counterfactual_maintenance_prevention`):**
  - **Historical Replay (`False`, default):** Simulated maintenance does not modify historical telemetry, risk scores, or historical failures; baseline scenarios retain all historical failures.
  - **Counterfactual Prevention (`True`):** Explicit simulation-only assumption aligned with machine-level risk prediction: Round 1 preventive maintenance explicitly covers `serviced_components=["comp1", "comp2", "comp3", "comp4"]` by default (configurable, never inferred from failure records) and retains configurable `duration_hours`. When `EXECUTED` maintenance on the same machine covers the failed component within `0 < failure_time - maintenance_end_time <= prevention_window_hours` (default `24.0` hours, configurable via `counterfactual_prevention_window_hours`), that component failure is suppressed within that run only and recorded in `SimulationResult.suppressed_failures` (`SuppressedFailureRecord`), `EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL`, and OEG `CounterfactualSuppression` nodes (`provenance="assumption"`). Failures outside the window (`<= 0` or `> prevention_window_hours`), other machines, recommendations (`RECOMMENDED`), and unexecuted windows remain active, and `HistoricalFailureRepository` / CSVs remain unmodified.
- **Post-maintenance Alert Suppression (`enable_counterfactual_maintenance_prevention=True`):** Executed preventive maintenance activates bounded post-maintenance alert suppression on that machine (`cur_dt <= min(suppressed_failure_timestamp, maint_end + prevention_window_hours)` when clamped on counterfactual suppression, or bounded by `prevention_window_hours` when no suppressed failure exists). Duplicate `RISK_WARNING` alerts and duplicate recommendations/scheduled windows linked to suppressed recommendations are ignored during that window while **preserving all original `RiskSignalSnapshot`s unmodified** in `risk_signals_observed` and recording `SuppressedAlertRecord` (`SimulationResult.suppressed_alerts`) and `EventType.ALERT_SUPPRESSED_POST_MAINTENANCE`. Unrelated machines and baseline historical replay (`False`) remain unaffected.
- **Shared Preventive Maintenance Duration (`resolve_and_validate_maintenance_durations` / `validate_matched_scenarios`):** `ScheduledMaintenanceWindow.duration_hours` defaults to `None` and inherits `ProductionConfig.default_maintenance_duration_hours` centrally; any explicit window duration that disagrees with the shared configured duration is rejected during scenario validation (`ValueError`). Strategies without scheduled maintenance windows remain unaffected.
- **Matched Scenario Validation (`ScenarioRunner.run_comparison` / `validate_matched_scenarios`):** Enforces identical `stages`, `machines`, `buffers` (capacities and initial quantities), `repair_policy`, `restart_policy`, `jobs`/`operations`, `start_time`/`end_time`, and `random_seed` across compared scenarios, permitting only explicit intervention/strategy differences (`scheduled_maintenances`, `maintenance_recommendations`, `preferred_machines`, `enable_counterfactual_maintenance_prevention`, `strategy_name`, `scenario_id`).
- **Preloaded `RiskSignalProvider` Scenario Identity:** Reusing a preloaded `RiskSignalProvider` across multiple scenarios updates `scenario_id` on every returned `RiskSignalSnapshot` to the active scenario's ID.

## 10. Known Limitations

1. **Historical replay vs. counterfactual assumption:** Historical replay never claims real-world failure prevention; counterfactual suppression (`enable_counterfactual_maintenance_prevention=True`) is an explicit simulation-only assumption requiring executed maintenance on the same machine servicing the failed component within `0 < failure_time - maintenance_end_time <= prevention_window_hours` (default `24.0` hours, all four `comp1`–`comp4` serviced by default).
2. **Baseline list scheduling:** `TemporaryScheduleAdapter` provides greedy feasible scheduling only; optimized rescheduling depends on Shree's module.
3. **Not a Git repository:** Workspace has no `.git/` directory; file preservation was verified by filesystem inspection.

---

## 11. Remaining Team Decisions

1. Final repair duration assumptions per component (`comp1`–`comp4`) and planned maintenance duration.
2. Final operation restart policy (`resume_remaining` vs. `restart_operation`) across evaluation strategies.
3. Final Maintenance Decision Engine risk threshold and fixed-interval policy parameters.
4. Final Nov–Dec 2015 benchmark workload (stage names, machine subset, job counts/durations).
5. Shree's finalized `ScheduleResult` schema and Sindhu's `DashboardPayload` binding.

---

## 12. Modified & Created File List (Post-Review Targeted Corrections)

**Modified during targeted review corrections:**
- [simulation/models/production.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/models/production.py) — added `ProductionConfig.enable_counterfactual_maintenance_prevention` (`bool = False`).
- [simulation/models/events.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/models/events.py) — added `EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL`.
- [simulation/models/results.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/models/results.py) — added `SuppressedFailureRecord`, `SimulationResult.suppressed_failures`, and `ProductionMetrics.suppressed_failure_count`.
- [simulation/models/__init__.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/models/__init__.py) & [simulation/__init__.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/__init__.py) — exported `SuppressedFailureRecord`.
- [simulation/maintenance/handler.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/maintenance/handler.py) & [simulation/maintenance/__init__.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/maintenance/__init__.py) — added `DEFAULT_SERVICED_COMPONENTS` (`comp1`–`comp4`), `DEFAULT_PREVENTION_WINDOW_HOURS` (`24.0`), `serviced_components` & `prevention_window_hours` on `ScheduledMaintenanceWindow` / `MaintenanceRecord`, `COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE`, and `find_executed_maintenance_for_component(...)`.
- [simulation/metrics/calculator.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/metrics/calculator.py) — recorded `suppressed_failure_count` in `ProductionMetrics`.
- [simulation/engine/simulator.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/engine/simulator.py) — implemented configurable 24h-window counterfactual failure suppression over `serviced_components` without mutating `HistoricalFailureRepository`, emitting `EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL` linked to `MAINTENANCE_COMPLETION`.
- [oeg/models.py](file:///c:/Users/dhars/projects/virtual%20works/oeg/models.py) & [oeg/builder.py](file:///c:/Users/dhars/projects/virtual%20works/oeg/builder.py) — added `OEGNodeType.COUNTERFACTUAL_SUPPRESSION` with `ProvenanceCategory.ASSUMPTION` and counterfactual `CAUSED_BY` link to `MaintenanceEvent`.
- [simulation/adapters/risk_adapter.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/adapters/risk_adapter.py) — fixed preloaded `RiskSignalProvider` reuse so returned snapshots always carry the active `scenario_id`.
- [simulation/scenario/config.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/scenario/config.py), [simulation/scenario/runner.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/scenario/runner.py) & [simulation/scenario/__init__.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/scenario/__init__.py) — added `validate_matched_scenarios(...)` enforcement inside `ScenarioRunner.run_comparison()` and `ScenarioComparisonRow.suppressed_failure_count`.
- [simulation/tests/test_counterfactual_and_comparison.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/tests/test_counterfactual_and_comparison.py) — added deterministic regression tests for counterfactual suppression, repository immutability, matched scenario validation, and preloaded `RiskSignalProvider` scenario ID propagation.
- [simulation/tests/test_alert_suppression_and_shared_duration.py](file:///c:/Users/dhars/projects/virtual%20works/simulation/tests/test_alert_suppression_and_shared_duration.py) — added deterministic tests for post-maintenance alert suppression lifecycle/expiry, original risk score preservation, and shared preventive maintenance duration enforcement across strategies.
- [docs/SIMULATOR_ARCHITECTURE.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_ARCHITECTURE.md), [docs/SIMULATOR_INTEGRATION_CONTRACT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_INTEGRATION_CONTRACT.md), and [docs/SIMULATOR_OEG_FREEZE_REPORT.md](file:///c:/Users/dhars/projects/virtual%20works/docs/SIMULATOR_OEG_FREEZE_REPORT.md) — updated contracts to distinguish historical replay from counterfactual simulation.

**Untouched:** `handoff/` (all Janani files & data), `PRD.md`, `TRD.md`, `MVP.md`, `MODULE_INTERFACE_CONTRACT.md`, `TEAM_WORKPLAN.md`, `EVALUATION.md`, and `oeg/`.
