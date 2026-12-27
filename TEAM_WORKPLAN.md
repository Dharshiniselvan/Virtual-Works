# KAIROS 2027 — Team Workplan & Collaboration Dependencies

**Version:** 1.2 — corrected ownership  
**Team size:** 5

## 1. Corrected ownership

| Member | Primary ownership | Additional ownership |
|---|---|---|
| Janani (Friend 1) | Risk Signal / ML | Model evaluation |
| Dharshini (You) | Production Simulation | Operational Evidence Graph (OEG) |
| Shreenithi / Shree (Friend 2) | Production Impact Analysis | Scheduling Optimization and Integration |
| Sindhu | Dashboard / UI | Dashboard connection and display validation |
| Roch (Member 5) | PPT and presentation | Deployment and demo video |

All members are responsible for their own module tests, sample inputs/outputs, documentation and support during integration.

## 2. Work that all five members must do together first

Before parallel implementation, agree on:
- Overall workflow and architecture.
- Shared Machine, Job and Operation representations.
- RiskSignal, MaintenanceDecision, ImpactAnalysis, ScheduleResult and SimulationResult contracts.
- Stable IDs, time units and scenario/seed conventions.
- One common mock scenario and example payloads.
- Repository structure, branch/commit and merge conventions.

Keep this foundation time-boxed. The goal is to agree on interfaces, not to over-design the system.

## 3. Individual starting work

### Janani — Risk Signal / ML
- Create the risk module skeleton.
- Define a target-neutral RiskSignal output contract.
- Build a mock output path so downstream modules can proceed.
- Prepare evaluation scaffolding without freezing target-specific metrics.
- After the prediction target is agreed, implement the selected model approach.
- Handoff: provide risk outputs and explain their meaning, time context and limitations to Shreenithi and Dharshini.

### Dharshini — Production Simulation + OEG
- Build target-neutral machine/job/operation simulation structures.
- Implement reproducible scenarios and independent future-failure event generation.
- Ensure the scheduler cannot access future true failure times.
- Separate planned intervention downtime from unplanned repair downtime.
- Define and consistently implement operation interruption/restart behaviour after team agreement.
- Build OEG node/edge/provenance structures early using mock evidence.
- Handoff: accept Shreenithi's ScheduleResult and return SimulationResult; accept evidence from all owners and represent supported relationships in OEG.

### Shreenithi — Impact Analysis + Scheduling + Integration
- Define affected-job/operation identification using shared structures.
- Build machine eligibility and operation dependency handling.
- Implement baseline and revised scheduling approaches.
- Enforce machine eligibility, precedence and machine non-overlap.
- Create the integration entry point and connect modules incrementally using mocks first.
- Handoff: provide proposed schedules to Dharshini's simulator and send unified results to Sindhu.

### Sindhu — Dashboard / UI
- Build Streamlit layout using clearly labelled mock data.
- Prepare views for risk, maintenance decision, affected jobs, schedules, metrics, strategy comparison and OEG.
- Agree dashboard payload requirements with module owners.
- Replace mock data with actual pipeline outputs when available.
- Verify that displayed values match backend outputs.

### Roch (Member 5) — PPT, Deployment and Demo Video
- Prepare a concise PPT structure early: problem, solution, architecture, method, evaluation, limitations and demo.
- Coordinate required screenshots and verified results with all members.
- Plan a short demo storyline and recording checklist.
- Coordinate deployment requirements with Shreenithi (integration) and Sindhu (dashboard).
- Deploy only after the core workflow is stable; deployment is not a blocker for core development.
- Record the video using the tested version and avoid presenting mock results as real results.

## 4. Required pair/group collaboration

| Members | Why they must work together | Joint deliverable |
|---|---|---|
| Janani + Dharshini | Risk signal needs consistent machine/time/scenario meaning; simulation supplies test scenarios | RiskSignal can be interpreted and tested in simulation |
| Dharshini + Shreenithi | Scheduler output must be executable and independently evaluable by simulator | ScheduleResult → SimulationResult handoff |
| All module owners + Dharshini | OEG depends on outputs and provenance from every module | Complete, evidence-grounded graph |
| All module owners + Shreenithi | Integration depends on stable interfaces and working examples | Contract-compatible end-to-end pipeline |
| Sindhu + all module owners | Dashboard must consume actual output structures | DashboardPayload and verified screens |
| Roch + all members | PPT/video/deployment need correct architecture and actual results | Accurate submission materials and demonstrable build |

## 5. Dependency order — what can happen in parallel?

| Work item | Can start immediately? | Dependency / temporary workaround |
|---|---|---|
| Janani's module skeleton | Yes | Use target-neutral contract and mock context |
| Dharshini's simulator | Yes | Use agreed generic machine/job/operation structures |
| Dharshini's OEG foundation | Yes | Use mock evidence; final graph coverage grows as modules arrive |
| Shreenithi's impact analysis | Yes | Use common mock production scenario |
| Shreenithi's scheduler | Yes | Use shared machine eligibility and operation contracts |
| Shreenithi's integration skeleton | Yes | Connect mock modules first |
| Sindhu's dashboard | Yes | Use clearly labelled mock payloads |
| Roch's PPT outline/video plan | Yes | Use project concept; replace placeholders with verified results later |
| Final model and target-specific evaluation | No | Wait until prediction target is finalised |
| Final deployment | Not yet | Wait until integrated application is stable |

## 6. Handoff checklist — when an individual module is ready

Every module owner supplies:
- Working module and clear run instructions.
- Agreed input/output contract.
- One representative sample input and output.
- Unit tests for important behaviour and edge cases.
- Dependencies/requirements.
- Known limitations and assumptions.
- A short explanation so another member can debug the handoff.

The dependent member then runs a handoff test using the real module output. Fix schema mismatches immediately.

## 7. What happens after individual work?

1. **Module completion:** owner demonstrates the module and shares sample payloads/tests.
2. **Pairwise handoff:** dependent member consumes the actual output.
3. **Contract correction:** resolve mismatched IDs, fields, types, time units and assumptions.
4. **Staged integration:** Shreenithi connects one completed module at a time; do not wait for all modules.
5. **Graph completion:** Dharshini incorporates actual pipeline evidence and validates provenance/relationships.
6. **Dashboard connection:** Sindhu replaces mocks and checks values against backend results.
7. **End-to-end evaluation:** all five run matched scenarios, test constraints and verify results.
8. **Submission preparation:** Roch deploys the stable version and records PPT/video; all members prepare to explain the complete system.

## 8. Collaboration rules

- No module should be built against an undocumented interface.
- Use mocks to unblock parallel work, but label them as mocks.
- Integrate continuously; avoid a last-minute integration phase.
- Dharshini and Shreenithi coordinate frequently because scheduling and simulation are tightly coupled.
- Dharshini defines graph contracts early and requests evidence from module owners as they become available.
- Shreenithi owns integration coordination, but does not own or rewrite other members' modules.
- Sindhu builds UI independently first, then connects actual outputs.
- Roch prepares presentation materials early but only reports verified results.
- All five members should understand the complete workflow.

## 9. Decisions still to finalise

- Exact prediction target; prediction is preferred, detection remains a fallback.
- Data source/dataset only after target finalisation.
- Model choice and target-specific metrics.
- Maintenance Decision Engine implementation owner. Shreenithi is a logical option, but team confirmation is required.
- Exact ownership of cross-strategy evaluation: proposed split is Janani for model evaluation, Dharshini for simulation evaluation, Shreenithi for strategy/scheduling comparison.
- Maintenance thresholds, intervention/repair duration and interruption/restart assumptions.
- Exact metric definitions and scenario settings.
- Handoff dates and internal milestones.

Do not silently treat these as final decisions.
