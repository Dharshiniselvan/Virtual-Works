# KAIROS 2027 — Lightweight Backend Review Index

This review package (`KAIROS_BACKEND_REVIEW.zip`) contains the frozen `simulation/` and `oeg/` backend components, relevant automated tests, minimal `handoff/risk_signal/` Python interface files (excluding large CSV datasets and `model.joblib`), and the three handoff/freeze documents.

---

## 1. Included Files, Responsibilities & Dependencies

| Repository Path | Responsibility (1-line) | Depended On By |
|---|---|---|
| `simulation/__init__.py` | Public package exports for the Production Simulation Engine. | External callers, tests |
| `simulation/time_utils.py` | Naive `YYYY-MM-DD HH:MM:SS` timestamp parsing, formatting, and whole-hour `time_step` math. | `simulation/failure/loader.py`, `simulation/maintenance/handler.py`, `simulation/adapters/*`, `simulation/machine/manager.py`, `simulation/metrics/calculator.py`, `simulation/engine/simulator.py` |
| `simulation/models/__init__.py` | Re-exports all Pydantic v2 simulation schemas. | `simulation/*`, `oeg/builder.py`, tests |
| `simulation/models/production.py` | Configurable stages, machines, WIP buffers, job/operation specs, repair, restart, and counterfactual 24h prevention config. | `simulation/machine/manager.py`, `simulation/material_flow/tracker.py`, `simulation/adapters/schedule_adapter.py`, `simulation/engine/simulator.py`, `simulation/scenario/config.py` |
| `simulation/models/state.py` | Machine states (`IDLE`, `PROCESSING`, `FAILED`, `MAINTENANCE`, `REPAIR`), maintenance statuses, and runtime state models. | `simulation/machine/manager.py`, `simulation/maintenance/handler.py`, `simulation/engine/simulator.py`, `simulation/models/results.py` |
| `simulation/models/events.py` | Timestamped `SimulationEvent` schema, `EventType`, and `EventSource` provenance enums. | `simulation/metrics/calculator.py`, `simulation/engine/simulator.py`, `oeg/builder.py`, tests |
| `simulation/models/results.py` | Serializable `SimulationResult`, `ProductionMetrics`, `MissingRiskObservation`, and machine/job/material outputs. | `simulation/machine/manager.py`, `simulation/material_flow/tracker.py`, `simulation/metrics/calculator.py`, `simulation/adapters/risk_adapter.py`, `simulation/engine/simulator.py`, `simulation/scenario/runner.py`, `oeg/builder.py` |
| `simulation/machine/__init__.py` | Exports `MachineManager` and `MachineRuntime`. | `simulation/engine/simulator.py`, tests |
| `simulation/machine/manager.py` | Enforces single-job machine capacity, state transitions, interruption/restart rules, and state history. | `simulation/engine/simulator.py`, `test_machine_and_maintenance.py` |
| `simulation/failure/__init__.py` | Exports `HistoricalFailureRepository`, `FailureRecord`, and ID normalization. | `simulation/engine/simulator.py`, `simulation/scenario/config.py`, tests |
| `simulation/failure/loader.py` | Isolated loader for ground-truth failure records (`PdM_failures.csv` or in-memory test records). | `simulation/engine/simulator.py`, `simulation/scenario/runner.py`, tests |
| `simulation/maintenance/__init__.py` | Exports maintenance lifecycle classes and `HISTORICAL_REPLAY_LIMITATION_NOTE`. | `simulation/adapters/schedule_adapter.py`, `simulation/engine/simulator.py`, `simulation/scenario/config.py`, tests |
| `simulation/maintenance/handler.py` | Tracks `RECOMMENDED` vs. `SCHEDULED` vs. `EXECUTED`, `serviced_components` (`comp1`–`comp4`), and 24h counterfactual eligibility. | `simulation/engine/simulator.py`, `simulation/adapters/schedule_adapter.py`, tests |
| `simulation/material_flow/__init__.py` | Exports `MaterialFlowTracker` and `BufferRuntime`. | `simulation/engine/simulator.py` |
| `simulation/material_flow/tracker.py` | Tracks per-stage WIP, finite buffer capacities, consumption, downstream release, and shortages. | `simulation/engine/simulator.py` |
| `simulation/metrics/__init__.py` | Exports `compute_production_metrics`. | `simulation/engine/simulator.py` |
| `simulation/metrics/calculator.py` | Computes throughput, makespan, utilization, job delays, machine-hours, and wall-clock factory downtime intervals. | `simulation/engine/simulator.py` |
| `simulation/adapters/__init__.py` | Exports scheduling and risk-signal adapters. | `simulation/engine/simulator.py`, `simulation/scenario/*`, tests |
| `simulation/adapters/schedule_adapter.py` | `ScheduleAdapter` boundary, `SimulatorScheduleInput` validation, and `TemporaryScheduleAdapter`. | `simulation/engine/simulator.py`, `simulation/scenario/*`, tests |
| `simulation/adapters/risk_adapter.py` | Adapts Janani's `RiskSignal` / `predict_risk_signals` with whole-hour validation and `skip_missing=True`. | `simulation/engine/simulator.py`, `simulation/scenario/runner.py`, tests |
| `simulation/engine/__init__.py` | Exports `ProductionSimulator`. | `simulation/scenario/runner.py`, tests |
| `simulation/engine/simulator.py` | Discrete-event simulation engine (`heapq`) enforcing priority rules, non-suppression of historical failures, and disruption propagation. | `simulation/scenario/runner.py`, tests |
| `simulation/scenario/__init__.py` | Exports scenario builders and comparison runner. | `simulation/tests/*`, external evaluation scripts |
| `simulation/scenario/config.py` | Configurable 3-stage topology builder, sequential job generator, and `ScenarioDefinition`. | `simulation/scenario/runner.py`, tests |
| `simulation/scenario/runner.py` | Executes matched scenarios under identical conditions and produces `ScenarioComparisonRow` summaries. | `simulation/tests/test_integration_and_serialization.py`, `oeg` verification |
| `oeg/__init__.py` | Public exports for the Operational Evidence Graph module. | Tests, downstream consumers |
| `oeg/models.py` | Pydantic contracts for OEG nodes, edges, `EvidenceItem`, epistemic tiers, and propagation paths. | `oeg/evidence.py`, `oeg/builder.py`, `oeg/traversal.py`, `oeg/serialization.py` |
| `oeg/evidence.py` | Indexed `EvidenceStore` preserving source, timestamp, entity, type, and supporting event provenance. | `oeg/builder.py`, `oeg/traversal.py`, `oeg/serialization.py` |
| `oeg/builder.py` | Constructs NetworkX `MultiDiGraph` from `SimulationResult` with strict causal vs. association rules and `EVALUATED_BY`. | `oeg/traversal.py`, `oeg/tests/test_oeg.py` |
| `oeg/traversal.py` | Queries machine/job evidence, traces disruption impact, propagation paths, and edge supporting events. | `oeg/tests/test_oeg.py` |
| `oeg/serialization.py` | Exports NetworkX OEG to validated `OEGExport`, dictionary, and structured JSON. | `oeg/tests/test_oeg.py` |
| `handoff/risk_signal/__init__.py` | Public exports for Janani's risk-signal schema, mock generator, and evaluation helpers. | `simulation/tests/test_integration_and_serialization.py` |
| `handoff/risk_signal/schema.py` | `RiskSignal` dataclass contract and DataFrame conversion/validation. | `handoff/risk_signal/{mock,evaluate,predict}.py` |
| `handoff/risk_signal/mock.py` | Deterministic seeded mock `RiskSignal` generator for testing without data files. | `simulation/tests/test_integration_and_serialization.py` |
| `handoff/risk_signal/evaluate.py` | Target-neutral `RiskSignal` DataFrame validation and summary utilities. | `handoff/risk_signal/__init__.py` |
| `handoff/risk_signal/predict.py` | Real `model.joblib` / `features.csv` inference API (`predict_risk_signals`). | `simulation/adapters/risk_adapter.py` |
| `simulation/tests/test_production_model.py` | Tests configurable 3-stage topology, machine eligibility, buffer limits, and route validation. | `pytest` |
| `simulation/tests/test_machine_and_maintenance.py` | Tests machine exclusivity, failure/repair transitions, `RECOMMENDED` vs. `SCHEDULED`, and restart policies. | `pytest` |
| `simulation/tests/test_failure_propagation_and_buffers.py` | Tests downstream shortage/delay propagation, WIP buffer capacity blocking, missing risk safety, and seed reproducibility. | `pytest` |
| `simulation/tests/test_metrics_and_edge_cases.py` | Tests deterministic metrics, machine-hours vs. elapsed factory downtime, partial-horizon progress, and simultaneous events. | `pytest` |
| `simulation/tests/test_real_risk_model_integration.py` | Tests real `model.joblib` integration (skipped if data excluded) and strict `RiskSignalProvider` validation. | `pytest` |
| `simulation/tests/test_counterfactual_and_comparison.py` | Tests all-four `serviced_components`, 24h window boundaries (`0 < dt <= 24h`), repo/risk immutability, isolation, matched comparison, and scenario IDs. | `pytest` |
| `simulation/tests/test_alert_suppression_and_shared_duration.py` | Tests post-maintenance alert suppression lifecycle/expiry, original score preservation, and shared preventive maintenance duration enforcement. | `pytest` |
| `simulation/tests/test_integration_and_serialization.py` | Tests `ScheduleAdapter` swap, JSON round-trip, Janani mock handoff, and Azure PdM CSV replay. | `pytest` |
| `oeg/tests/test_oeg.py` | Tests OEG provenance, `EVALUATED_BY`, `RiskSignal` tiering, impact traversal, and anti-spurious-causality. | `pytest` |
| `docs/SIMULATOR_OEG_FREEZE_REPORT.md` | Module freeze report, public interface summary, and verification evidence. | Code reviewers / team |
| `docs/SIMULATOR_INTEGRATION_CONTRACT.md` | Canonical `SimulatorScheduleInput` / `SimulationResult` contract and `ScheduleAdapter` guide. | Shreenithi / reviewers |
| `docs/SHREE_INTEGRATION_HANDOFF.md` | Scheduling integration handoff guide for Shree. | Shreenithi / reviewers |
| `docs/3D_VISUALIZATION_DATA_CONTRACT.md` | Backend field mapping and deterministic replay guide for future 3D visualization. | Frontend / 3D reviewers |

---

## 2. Python Dependencies Required

Install in a clean Python 3.11+ (tested on Python 3.13.15) environment:

```powershell
pip install pydantic pandas numpy scikit-learn joblib networkx pytest
```

*(Note: `pydantic>=2.0`, `pandas`, `scikit-learn`, `joblib`, `networkx`, `pytest`.)*

---

## 3. Exact Commands to Reproduce Tests

### A. Inside the lightweight review package (no excluded CSVs or `model.joblib` present)

Run all unit, metrics, edge-case, mock-handoff, serialization, and OEG tests that do not require the excluded Azure PdM CSVs (`PdM_machines.csv`, `PdM_failures.csv`, `features.csv`, `model.joblib`):

```powershell
python -m pytest simulation/tests oeg/tests -k "not test_nov_2015_azure_pdm_historical_failures_end_to_end" -v
```

- `test_real_trained_model_integration_with_missing_rows_and_isolation` automatically skips cleanly via `@pytest.mark.skipif` when `handoff/data/model.joblib`, `handoff/data/features.csv`, and `handoff/simulator_only/PdM_failures.csv` are not present.
- All other **27** tests execute and verify simulator mechanics, counterfactual prevention, post-maintenance alert suppression, shared maintenance durations, matched scenario validation, metrics, adapters, and OEG causality without any external CSVs.

### B. Inside the full project repository (with `handoff/data/` and `handoff/simulator_only/` present)

```powershell
python -m pytest simulation/tests oeg/tests -v
```

This runs all **29** tests, including the real trained-model integration test (`model.joblib` + `features.csv`) and the Nov 2015 `PdM_failures.csv` end-to-end replay test.
