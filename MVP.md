# KAIROS 2027 — Minimum Viable Product

**Version:** 1.2 working draft

## 1. MVP objective

Demonstrate one complete, reproducible manufacturing-disruption decision workflow using a controlled scenario. The system should connect machine-risk assessment, maintenance decision-making, impact analysis, scheduling, simulation, evaluation, evidence traceability and dashboard presentation.

## 2. MVP workflow

1. Receive a risk signal (use a clearly labelled mock signal until the ML module is ready).
2. Apply a separate maintenance decision policy.
3. Identify affected jobs and operations.
4. Generate a feasible revised schedule.
5. Simulate the production scenario independently.
6. Compare maintenance strategies.
7. Build the Operational Evidence Graph.
8. Display actual results in the dashboard.

## 3. MVP milestones

### Milestone 1 — Shared foundation
- Agree architecture and module contracts.
- Create repository structure and module skeletons.
- Create a common mock scenario and mock outputs.
- Agree IDs and shared object formats.

### Milestone 2 — Parallel module development
- Janani: risk-signal module and target-neutral evaluation scaffolding.
- Dharshini: production simulation and OEG foundation.
- Shreenithi: impact analysis, scheduling and integration skeleton.
- Sindhu: dashboard layout using mock data.
- Roch: PPT outline, deployment planning and demo-video storyboard.

### Milestone 3 — Pairwise handoffs
- Janani ↔ Dharshini: risk-signal meaning and simulation scenario testing.
- Dharshini ↔ Shreenithi: machine/job/operation structures, schedule handoff and simulation result contract.
- All module owners → Dharshini: graph evidence and provenance.
- All module owners → Shreenithi: integration contracts and working examples.
- All module owners → Sindhu: dashboard data requirements.

### Milestone 4 — Staged integration
- Shreenithi connects modules incrementally.
- Dharshini validates graph coverage and evidence relationships.
- Sindhu replaces mock data with pipeline outputs.
- All module owners fix contract and integration defects.

### Milestone 5 — Evaluation
- Run all four strategies under matched scenario conditions.
- Check scheduler constraints and hidden future-failure information.
- Check planned versus unplanned downtime separately.
- Verify reproducibility and metric calculations.
- Record limitations and inconclusive results honestly.

### Milestone 6 — Final demonstration
- Run a clean end-to-end scenario.
- Verify dashboard values against backend results.
- Roch prepares deployment, PPT and video using the tested version.
- All members prepare to explain their module and the complete workflow.

## 4. MVP acceptance criteria

- A complete workflow can run from input to dashboard-ready output.
- The maintenance decision is separate from the model prediction.
- The scheduler does not receive future true failure times.
- Schedule constraints are checked.
- The simulator independently evaluates the proposed schedule.
- Planned and unplanned downtime are reported separately.
- Four strategies can be compared fairly.
- OEG records supported relationships and provenance.
- Dashboard values match actual backend outputs.
- Tests cover critical module contracts and end-to-end execution.

## 5. Scope cuts if time is limited

Cut in this order:
1. Optional deployment polish and nonessential dashboard styling.
2. Extra scenario types and secondary metrics.
3. Advanced model complexity beyond a defensible baseline.

Do not cut:
- The end-to-end workflow.
- Fair strategy comparison.
- Independent simulation evaluation.
- Core scheduling constraints.
- Evidence provenance.
- Basic tests and reproducibility.

## 6. Open decisions

The prediction target, data source, model, maintenance thresholds, operation restart policy and final metrics remain To Be Finalised. Do not make dataset-specific assumptions before target finalisation.
