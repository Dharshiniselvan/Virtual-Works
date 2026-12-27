# KAIROS 2027 — Product Requirements Document

**Working title:** Predictive Manufacturing Disruption & Optimization System  
**Version:** 1.2 working draft  
**Status:** Core concept agreed; prediction target and data source remain open.

## 1. Problem statement

Manufacturing production lines contain interconnected machines, jobs and operations. A disruption affecting one machine can interrupt dependent operations, propagate through the production process, reduce throughput and increase downtime.

Traditional approaches commonly rely on fixed maintenance intervals or intervention after a breakdown. These approaches can cause unnecessary maintenance or leave production exposed to unexpected disruption. Even when a machine-related risk is identified, teams still need to understand its production impact, decide whether intervention is appropriate, and determine how affected work should be reassigned.

There is a need for a decision-support system that connects machine-risk assessment with maintenance decisions, production impact analysis, scheduling optimization and simulation-based evaluation.

## 2. Proposed solution

Build an integrated prototype that:
1. Generates a machine-related `RiskSignal`.
2. Applies a separate maintenance decision policy.
3. Identifies affected jobs and operations.
4. Generates an alternative schedule for compatible machines.
5. Simulates and evaluates the proposed decisions.
6. Builds an Operational Evidence Graph (OEG) showing the evidence and relationships behind the decisions.
7. Presents the results through an interactive dashboard.

The system is a simulated decision-support prototype, not a physical factory control system.

## 3. Idea contributions

The combined project incorporates:
- **[Dharshini]** Production simulation and the Operational Evidence Graph: independently evaluate operational decisions and make the evidence, assumptions, recommendations and outcomes traceable.
- **[Janani]** ML-based machine-risk assessment: generate risk signals to support early intervention.
- **[Shree]** Production impact analysis and scheduling optimization: identify affected work and explore alternative assignments and schedules.

These are contribution markers, not separate project modules. The final product combines them into one end-to-end workflow.

## 4. Intended workflow

Risk Signal → Maintenance Decision → Impact Analysis → Scheduling Optimization → Production Simulation → Evaluation → Operational Evidence Graph → Dashboard.

## 5. Functional requirements

- Accept machine and production-operation information in the agreed internal format.
- Produce a risk signal without directly making the maintenance decision.
- Apply an explicit, configurable maintenance policy.
- Identify affected jobs and operations.
- Generate schedules that respect machine eligibility, operation precedence and machine non-overlap.
- Simulate planned intervention downtime separately from unplanned repair downtime.
- Compare four maintenance strategies under matched scenario conditions.
- Record evidence provenance and distinguish observations, model outputs, assumptions, inferences, recommendations and simulated outcomes.
- Display actual pipeline outputs in the dashboard.

## 6. Strategies to compare

1. Run-to-failure.
2. Fixed-interval intervention/replacement.
3. Risk-based intervention without rescheduling.
4. Risk-based intervention with optimized rescheduling.

## 7. Evaluation goals

Evaluate:
- Machine-risk model performance using metrics appropriate to the final prediction target.
- Production makespan and throughput, where consistently defined.
- Planned intervention downtime.
- Unplanned repair downtime.
- Number of interventions.
- Schedule feasibility and constraint violations.
- Comparative performance across the four strategies.
- Evidence correctness, traceability and consistency between pipeline outputs and dashboard displays.

Do not report job tardiness unless due dates are explicitly introduced as documented assumptions.

## 8. Out of scope

- Physical machine control or autonomous maintenance execution.
- Claims of guaranteed real-world failure prevention.
- Live factory integration as a required MVP feature.
- Unnecessary distributed infrastructure, databases or agent frameworks.
- Additional optimization objectives unless the core workflow is complete and validated.

## 9. Open decisions — do not assume

- Exact prediction target; prediction is preferred, with detection as a fallback if prediction is not feasible.
- Data source and dataset; decide only after the prediction target is finalised.
- Model choice and target-specific metrics.
- Maintenance policy thresholds and assumptions.
- Exact repair/intervention duration assumptions and operation interruption/restart policy.
- Final metric definitions and experiment settings.

Keep these explicitly marked **To Be Finalised** until the team agrees.
