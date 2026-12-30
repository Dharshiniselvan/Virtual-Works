# KAIROS 2027 — Representative `SimulationResult` Handoff (Shreenithi)

This directory contains an actual serialized `SimulationResult` (`examples/simulation_result.json`) and its companion Operational Evidence Graph export (`examples/oeg_export.json`) generated directly from the existing `simulation/` and `oeg/` implementation without modifying simulator logic or schemas.

## 1. Exact Command Used

Generate and validate both artifacts from the repository root:

```powershell
python examples/generate_simulation_result.py
```

Validate `examples/simulation_result.json` independently against the `SimulationResult` Pydantic schema:

```powershell
python -c "import json; from simulation.models import SimulationResult; raw = open('examples/simulation_result.json', encoding='utf-8').read(); json.loads(raw); res = SimulationResult.model_validate_json(raw); print(res.scenario_metadata.scenario_id, res.scenario_metadata.execution_status, len(res.events))"
```

## 2. Scenario Executed & Assumptions

- **Scenario ID:** `NOV2015_PLANNED_MAINT_HANDOFF` (`strategy_name="planned_maintenance"`, `random_seed=42`)
- **Simulation window:** `2015-11-01 00:00:00` to `2015-11-03 00:00:00` (`48.0` hours)
- **Production topology (`build_three_stage_azure_config`):**
  - 3 stages: `STAGE_1` (`Forming`), `STAGE_2` (`Machining`), `STAGE_3` (`Final Inspection`)
  - 6 Azure PdM machines (`PdM_machines.csv` metadata preserved): `M15`, `M26` (`STAGE_1`), `M69`, `M43` (`STAGE_2`), `M90`, `M78` (`STAGE_3`)
  - Buffers: `BUF_RAW_TO_STAGE_1` (`capacity=50`, `initial_quantity=50`), `BUF_STAGE_1_TO_2` (`capacity=3`), `BUF_STAGE_2_TO_3` (`capacity=3`)
- **Workload (`build_sequential_jobs`):** 4 sequential 3-stage jobs (`JOB_001`–`JOB_004`), stage durations `(5.0h, 4.0h, 3.0h)`, scheduled via `TemporaryScheduleAdapter` (`source_adapter="temporary_schedule_adapter"`).
- **Maintenance:**
  - Advisory recommendation `REC_M15_01` at `2015-11-01 01:00:00` (does not stop machine)
  - Scheduled window `MAINT_M15_01` on `M15` at `2015-11-01 02:00:00` for `2.0h` (executes `02:00`–`04:00`)
- **Failures & Repairs:** Isolated ground-truth replay from `handoff/simulator_only/PdM_failures.csv` (`6` failure records: `M15`, `M69`, `M90` at `2015-11-01 06:00:00`; `M26`, `M43`, `M78` at `2015-11-02 06:00:00`), `default_repair_duration_hours=4.0`, `repair_delay_hours=0.0`, `restart_policy="resume_remaining"`.
- **Risk Model (`RiskSignalProvider`):** Real trained `HistGradientBoostingClassifier` (`handoff/data/model.joblib`, `azure-hgb-v1`, `horizon=24`) queried on `handoff/data/features.csv` every `6` hours with `risk_warning_threshold=0.5`.
- **Historical Replay Mode:** `enable_counterfactual_maintenance_prevention=False` (strict historical replay; planned maintenance records downtime without suppressing historical failures or alerts).

## 3. Output Summary & Unavailable / Empty Fields

- `scenario_metadata`: Run configuration, `initial_conditions`, `48.0h` period, `execution_status="COMPLETED"`.
- `machines` (`6`): Final `IDLE` state, full `state_history`, `processing_time_hours`, `idle_time_hours`, `planned_maintenance_downtime_hours` (`2.0h` on `M15`), `unexpected_failure_downtime_hours` (`4.0h` per machine), and `utilization`.
- `jobs` (`4`): All 4 jobs completed (`makespan_hours=25.0`, `throughput_jobs_per_hour=0.16`). `JOB_002` and `JOB_004` each incurred `4.0h` schedule-relative delay with explicit `delay_reasons`.
- `materials` (`3`): Raw buffer `BUF_RAW_TO_STAGE_1` ended at `46`, inter-stage buffers `BUF_STAGE_1_TO_2` and `BUF_STAGE_2_TO_3` recorded `8` material movements and `2` `shortage_event_ids` each.
- `events` (`131`): Chronological `SimulationEvent` log with `causal_event_ids`.
- `metrics`: `planned_maintenance_downtime_hours=2.0`, `unexpected_failure_downtime_hours=24.0`, `total_downtime_hours=26.0`, and non-double-counted wall-clock factory union metrics (`elapsed_factory_planned_maintenance_hours=2.0`, `elapsed_factory_unexpected_failure_hours=8.0`, `elapsed_factory_any_downtime_hours=10.0`).
- `risk_signals_observed` (`48`) & `missing_risk_observations` (`6`): `6` unavailable predictions (`UNAVAILABLE_MISSING_FEATURE_ROW`) at the exact failure timestamps where `labels.py` dropped feature rows.
- `maintenance_records` (`2`): `MAINT_M15_01` (`EXECUTED`) and `REC_M15_01` (`RECOMMENDED`).
- **Companion OEG (`examples/oeg_export.json`):** Referenced in `scenario_metadata.scenario_configuration.oeg_export_path` because `SimulationResult` enforces `extra="forbid"` and does not embed `OEGExport` directly. Contains `190` nodes, `293` edges, `483` evidence items (`17` `PROPAGATED_TO` disruption propagation edges).
- **Unavailable / Empty Fields in This Run:**
  - `suppressed_failures` (`[]`) and `suppressed_alerts` (`[]`): Empty because `enable_counterfactual_maintenance_prevention=False`.
  - `JobSpec.due_time` is `None`, so `delay_hours` measures schedule-relative end deviation rather than SLA tardiness.
  - `ScenarioResult` schedule origin is `temporary_schedule_adapter` (Shreenithi's `ScheduleResult` adapter is not yet integrated).
