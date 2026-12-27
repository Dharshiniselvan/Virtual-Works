# KAIROS 2027 — Predictive Manufacturing Disruption & Optimization System

A simulated decision-support prototype connecting machine-risk assessment, maintenance decisions, production impact analysis, scheduling optimization, simulation-based evaluation and an Operational Evidence Graph.

## Project workflow

Risk Signal → Maintenance Decision → Impact Analysis → Scheduling Optimization → Production Simulation → Evaluation → Evidence Graph → Dashboard.

## Current status

- Core project direction: agreed working direction.
- Team ownership: corrected in version 1.2.
- Prediction target: To Be Finalised.
- Data source/dataset: intentionally not selected until the prediction target is finalised.
- Maintenance policy and final evaluation metrics: To Be Finalised.

## Team ownership

| Member | Responsibility |
|---|---|
| Janani | Risk Signal / ML; model evaluation |
| Dharshini | Production Simulation; Operational Evidence Graph |
| Shreenithi (Shree) | Impact Analysis; Scheduling; Integration |
| Sindhu | Dashboard / UI |
| Roch (Member 5) | PPT; deployment; demo video |

## Proposed stack

Python, Pandas, NumPy, scikit-learn (or suitable baseline), OR-Tools CP-SAT, SimPy or controlled event-based simulation, NetworkX, Streamlit and pytest.

## Development principles

- Use shared contracts and mock payloads to enable parallel work.
- Keep model prediction separate from maintenance policy decisions.
- Do not expose future true failure times to the scheduler.
- Evaluate strategies under matched scenario conditions.
- Separate planned intervention downtime from unplanned repair downtime.
- Make simulation assumptions and graph provenance explicit.
- Integrate continuously.
- Do not present mock outputs as actual model or experiment results.

## Documentation

- `PRD.md` — product problem, solution and requirements.
- `TRD.md` — technical architecture, contracts and constraints.
- `MVP.md` — minimum scope and milestones.
- `MODULE_INTERFACE_CONTRACT.md` — module handoffs and shared structures.
- `TEAM_WORKPLAN.md` — corrected ownership, collaboration and dependencies.
- `EVALUATION.md` — evaluation design and reporting rules.

## Setup and execution

### Implemented modules (`simulation/` and `oeg/`)

- **`simulation/`** — Discrete-event Production Simulation Engine (Pydantic v2 contracts, configurable 3-stage topology, machine-state lifecycle, isolated `PdM_failures.csv` loader, `RECOMMENDED`/`SCHEDULED`/`EXECUTED` maintenance tracking, finite WIP buffers, `TemporaryScheduleAdapter`, `RiskSignalProvider`, and `ScenarioRunner`).
- **`oeg/`** — NetworkX Operational Evidence Graph built strictly from `SimulationResult`, preserving `EvidenceItem` provenance, epistemic tiers, propagation paths, and structured JSON export.
- **`handoff/`** — Janani's Risk Signal module and Azure PdM data package (kept isolated from ground-truth `handoff/simulator_only/PdM_failures.csv`).

### Documentation

- [docs/SIMULATOR_ARCHITECTURE.md](docs/SIMULATOR_ARCHITECTURE.md) — simulator architecture, state rules, and known limitations.
- [docs/SIMULATOR_INTEGRATION_CONTRACT.md](docs/SIMULATOR_INTEGRATION_CONTRACT.md) — `SimulatorScheduleInput` / `SimulationResult` contract and pending Shree `ScheduleResult` integration guide.
- [docs/OEG_DESIGN.md](docs/OEG_DESIGN.md) — Operational Evidence Graph node/edge schema, provenance tiers, and query API.

### Run the end-to-end demo

```powershell
python -m simulation.demo
```

### Run automated tests

```powershell
python -m pytest simulation/tests oeg/tests -v
```

## Limitations

This is a simulation-based prototype. Simulation results demonstrate outcomes under stated assumptions; they do not prove real-world operational performance or guarantee prevention of machine failures.
