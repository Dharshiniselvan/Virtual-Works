# KAIROS 2027 — Module Interface Contract

**Version:** 1.2 working draft  
**Purpose:** Prevent incompatible module implementations and make parallel development possible.

## 1. Contract rules

- Agree on shared structures before implementation.
- Use stable identifiers for machines, jobs and operations.
- Keep timestamps and units consistent.
- Mark assumptions and mock values clearly.
- Do not silently change field names or meanings; communicate contract changes to affected owners.
- Each module owner supplies a sample input, sample output and tests.
- The structures below are logical contracts; exact Python types and required fields must be finalised by the team.

## 2. Shared objects

### Machine
Represents a machine/resource, including its stable ID, capabilities/eligibility information and availability state.

### Job
Represents a production job and its ordered operations.

### Operation
Represents a job step, including stable ID, processing requirements, precedence and eligible machine set.

### RiskSignal
Produced by Janani's module. Includes machine ID, risk output appropriate to the final target, time/scenario context and provenance. Exact prediction semantics remain open.

### MaintenanceDecision
Produced by the decision-policy stage. Includes machine ID, intervention decision, policy reference, planned downtime assumptions and explanation.

### ImpactAnalysis
Produced by Shreenithi's impact-analysis module. Includes affected jobs/operations, reasons/dependencies and eligible alternatives.

### ScheduleResult
Produced by Shreenithi's scheduler. Includes operation assignments, timing/sequence, feasibility and objective information.

### SimulationResult
Produced by Dharshini's simulator. Includes scenario reference, executed events, planned/unplanned downtime and agreed performance metrics.

### EvidenceGraph
Produced and maintained by Dharshini. Includes typed nodes, typed relationships and provenance.

### DashboardPayload
Consumed by Sindhu's dashboard. Includes display-ready but source-faithful risk, decision, impact, schedule, simulation, evaluation and graph data.

## 3. Ownership and handoffs

| Producer | Consumer | Handoff |
|---|---|---|
| Janani — Risk Signal | Maintenance Decision; Shreenithi; Dharshini | RiskSignal with machine identity, context and provenance |
| Dharshini — Simulation | Shreenithi; OEG; Sindhu | Scenario definitions, simulation execution and SimulationResult |
| Shreenithi — Impact Analysis | Scheduler; OEG; Sindhu | Affected jobs/operations and candidate alternatives |
| Shreenithi — Scheduler | Dharshini; OEG; Sindhu | ScheduleResult |
| All module owners | Dharshini — OEG | Evidence objects and provenance |
| Shreenithi — Integration | Sindhu/dashboard pipeline | Unified end-to-end result |
| Integration pipeline | Sindhu — Dashboard | DashboardPayload |
| All members | Roch | Verified architecture, results, screenshots and demo steps |

## 4. Evidence Graph contract

Suggested node types:
`Observation`, `RiskSignal`, `MaintenanceDecision`, `Machine`, `Job`, `Operation`, `Schedule`, `SimulationOutcome`.

Suggested relationships:
`OBSERVED_AT`, `PREDICTS`, `INDICATES`, `AFFECTS`, `TRIGGERS`, `REASSIGNED_TO`, `EVALUATED_BY`.

Provenance values:
`observed`, `model_output`, `assumption`, `inference`, `recommendation`, `simulated_outcome`.

Use `EVALUATED_BY` to link a recommendation/schedule to its simulation evaluation. Simulation does not establish real-world validity. Do not create unsupported causal relationships.

## 5. Integration acceptance test

Using one common mock scenario:
1. Provide a mock RiskSignal.
2. Generate a MaintenanceDecision.
3. Identify affected operations.
4. Generate a feasible ScheduleResult.
5. Pass the schedule to the independent simulator.
6. Receive a SimulationResult.
7. Construct an EvidenceGraph from the actual objects.
8. Produce a DashboardPayload.
9. Verify IDs, relationships, provenance and displayed metrics remain consistent.

## 6. Contract change process

The owner proposing a change must:
1. Explain why the change is needed.
2. Identify affected producer/consumer modules.
3. Update the contract document.
4. Notify affected members.
5. Update sample payloads and contract tests.
6. Integrate the change before merging dependent work.
