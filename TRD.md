# KAIROS 2027 — Technical Requirements Document

**Version:** 1.2 working draft

## 1. Architecture

The prototype uses a modular Python architecture:

1. Risk Signal module.
2. Maintenance Decision Engine.
3. Production Impact Analysis.
4. Scheduling Optimizer.
5. Production Simulator.
6. Operational Evidence Graph (OEG).
7. Dashboard.
8. Integration/orchestration entry point.

Logical workflow:

`RiskSignal → MaintenanceDecision → ImpactAnalysis → ScheduleResult → SimulationResult → Evaluation/OEG → Dashboard`

The simulator evaluates proposed schedules independently. The dashboard visualizes outputs; it must not fabricate results.

## 2. Proposed technology

| Area | Proposed technology |
|---|---|
| Data handling | Python, Pandas, NumPy |
| Risk model | scikit-learn or suitable baseline |
| Scheduling | OR-Tools CP-SAT |
| Simulation | SimPy or a controlled event-based simulator |
| Evidence Graph | NetworkX |
| Dashboard | Streamlit |
| Tests | pytest |

Use the simplest implementation that supports the agreed MVP. Do not add infrastructure without a demonstrated need.

## 3. Module contracts

The following are logical contracts. Exact field types and required/optional fields must be agreed in `MODULE_INTERFACE_CONTRACT.md` before implementation.

### RiskSignal
- Machine identifier.
- Risk score or risk category, as appropriate to the final target.
- Prediction/assessment horizon, if applicable.
- Timestamp or scenario reference.
- Model/version and provenance information.
- Supporting context needed by the decision policy.

The exact prediction meaning remains open until the target is finalised.

### MaintenanceDecision
- Machine identifier.
- Decision: intervene / do not intervene / insufficient information.
- Policy and threshold reference.
- Planned intervention window/duration assumptions.
- Explanation and provenance.

### ImpactAnalysis
- Affected jobs and operations.
- Dependency path or reason for impact.
- Candidate eligible machines.
- Constraints and assumptions.

### ScheduleResult
- Proposed operation-to-machine assignments.
- Start/end times or sequence representation.
- Feasibility status.
- Objective value and relevant constraints.
- Scheduler metadata.

### SimulationResult
- Scenario/seed reference.
- Actual simulated operation execution.
- Planned intervention downtime.
- Unplanned repair downtime.
- Makespan and other agreed metrics.
- Events and outcome provenance.

## 4. Responsibility ownership

| Member | Owns |
|---|---|
| Janani | Risk Signal / ML and model evaluation |
| Dharshini | Production Simulation and Operational Evidence Graph |
| Shreenithi (Shree) | Impact Analysis, Scheduling and Integration |
| Sindhu | Dashboard / UI |
| Roch (Member 5) | PPT, deployment and demo video |

All members own unit tests and example inputs/outputs for their modules. Integration is Shreenithi's responsibility, but every module owner must support handoff and debugging. Roch's deployment work must not block the core MVP.

## 5. Scheduling constraints

At minimum:
- Assign an operation only to an eligible machine.
- Respect operation precedence.
- Prevent overlapping operations on the same machine.
- Represent machine unavailability during maintenance or failure.
- Do not expose future true failure times to the scheduler.

The optimizer proposes a schedule; the simulator independently evaluates it.

## 6. Simulation fairness and assumptions

- Generate future true failure events independently inside the simulator.
- Keep future true failure times hidden from the scheduler and decision policy.
- Evaluate strategies using matched underlying scenario conditions/seeds.
- Separate planned intervention downtime from unplanned repair downtime.
- Define operation interruption, restart and resume behaviour and apply it consistently.
- Make simulator assumptions explicit and reproducible.
- Do not let the simulator simply accept optimizer claims; it must execute/evaluate the proposed schedule under its own event logic.

## 7. Strategy comparison

Implement and compare:
1. Run-to-failure.
2. Fixed-interval intervention/replacement.
3. Risk-based intervention without rescheduling.
4. Risk-based intervention with optimized rescheduling.

Use common scenario conditions where possible so comparisons are fair.

## 8. Operational Evidence Graph

Dharshini owns OEG implementation. It should represent evidence and relationships across the pipeline.

### Suggested node types
- Observation
- RiskSignal
- MaintenanceDecision
- Machine
- Job
- Operation
- Schedule
- SimulationOutcome

### Suggested relationships
- `OBSERVED_AT`
- `PREDICTS`
- `INDICATES`
- `AFFECTS`
- `TRIGGERS`
- `REASSIGNED_TO`
- `EVALUATED_BY`

Use `EVALUATED_BY` for simulation evaluation. Do not use `VALIDATED_BY` to imply that simulation proves real-world correctness.

### Provenance categories
- observed
- model_output
- assumption
- inference
- recommendation
- simulated_outcome

The graph must distinguish correlation/association from confirmed causation. It must not invent causal links.

## 9. Integration

Shreenithi owns the integration entry point and staged module connection. Integrate against agreed contracts and mock outputs first, then replace mocks with actual module outputs. Integration should happen continuously, not only after every module is complete.

## 10. Testing

- Unit tests for each module.
- Contract tests for module inputs/outputs.
- Scheduling constraint tests.
- Simulation reproducibility and fairness tests.
- OEG relationship/provenance tests.
- End-to-end test from risk input to dashboard-ready result.
- Dashboard checks to ensure displayed metrics match backend outputs.

## 11. Open technical decisions

To Be Finalised:
- Prediction target and prediction-versus-detection feasibility.
- Data source and dataset (do not select before target finalisation).
- Model and target-specific metrics.
- Maintenance policy thresholds.
- Repair/intervention duration assumptions.
- Operation interruption/restart policy.
- Exact evaluation metric definitions.
