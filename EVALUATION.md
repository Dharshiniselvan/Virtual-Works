# KAIROS 2027 — Evaluation Plan

**Version:** 1.2 working draft

## 1. Evaluation questions

1. Does the risk module produce useful and appropriately calibrated risk information for the finalised target?
2. Does the maintenance policy make decisions consistent with the agreed assumptions?
3. Does impact analysis identify the jobs and operations affected by a machine disruption?
4. Does the scheduler produce feasible schedules?
5. How do the four maintenance strategies compare under matched scenarios?
6. Does the Evidence Graph faithfully represent evidence, assumptions, recommendations and simulated outcomes?
7. Does the dashboard display the actual pipeline results correctly?

## 2. Strategy comparison

Evaluate:
1. Run-to-failure.
2. Fixed-interval intervention/replacement.
3. Risk-based intervention without rescheduling.
4. Risk-based intervention with optimized rescheduling.

## 3. Fairness requirements

- Use identical underlying scenario conditions or matched random seeds across strategies.
- Generate future true failure times independently within the simulator.
- Do not expose future true failure times to the risk model, decision policy or scheduler.
- Apply consistent machine, job and operation assumptions.
- Separate planned intervention downtime from unplanned repair downtime.
- Apply the same interruption/restart policy across strategies.
- Record assumptions, random seeds and configuration for reproducibility.

## 4. Candidate metrics

Final metric definitions must be agreed before experiments.

| Area | Candidate measure | Notes |
|---|---|---|
| Risk model | Target-appropriate classification/regression metrics | To be finalised after prediction target |
| Production | Makespan | Define start/end boundaries consistently |
| Production | Throughput | Define completed output per unit time |
| Maintenance | Planned intervention downtime | Keep separate from unplanned downtime |
| Maintenance | Unplanned repair downtime | Keep separate from planned downtime |
| Maintenance | Intervention count | Count consistently across strategies |
| Scheduling | Feasibility / constraint violations | Report violations explicitly |
| Evidence Graph | Evidence coverage and relationship correctness | Do not reward unsupported edges |
| System | Runtime | Optional if relevant to demonstration |

Do not report job tardiness unless due dates are explicitly introduced as documented assumptions.

## 5. Evaluation responsibilities — proposed split

- **Janani:** risk-model evaluation once target and model are finalised.
- **Dharshini:** simulation correctness, reproducibility, scenario fairness and simulation outcome metrics.
- **Shreenithi:** schedule feasibility, optimizer behaviour and four-strategy comparison coordination.
- **Sindhu:** dashboard-to-backend consistency checks.
- **Roch:** ensure PPT/video report only verified evaluation results.

The team should confirm this split before treating it as final.

## 6. Required tests

- Same scenario/seed can be reproduced.
- Scheduler cannot access future true failure information.
- All strategies receive matched scenario conditions.
- Planned and unplanned downtime are separated.
- Schedule eligibility, precedence and non-overlap constraints hold.
- Simulator evaluates the proposed schedule independently.
- Graph nodes/edges have correct provenance and supported relationships.
- Dashboard values match source results.

## 7. Results reporting template

| Scenario / seed | Strategy | Makespan | Planned downtime | Unplanned downtime | Interventions | Throughput | Notes |
|---|---|---:|---:|---:|---:|---:|---|
| To be filled | To be filled | — | — | — | — | — | — |

Do not invent results. Report actual values, assumptions, variability and limitations.

## 8. Open evaluation decisions

- Exact prediction target and corresponding model metrics.
- Data source and dataset, selected only after target finalisation.
- Final maintenance policy thresholds.
- Final simulation assumptions.
- Exact metric definitions and experiment count.
- Whether any additional sensitivity analysis fits the available time.
