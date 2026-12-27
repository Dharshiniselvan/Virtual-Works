# KAIROS 2027 — Operational Evidence Graph (OEG) Design

**Module Owner:** Dharshini  
**Implementation:** `oeg/` (NetworkX `MultiDiGraph` + Pydantic v2 schemas)  
**Status:** Implemented

---

## 1. Purpose

The Operational Evidence Graph (OEG) explains **why** and **how** a machine-level disruption impacted production by linking operational events, affected jobs/operations/stages, material shortages, production delays, and probabilistic risk warnings with explicit evidence provenance. It is an evidence-backed causal/relational graph—not merely a static factory layout diagram.

---

## 2. Supported Node Types (`OEGNodeType`)

- `Machine`
- `ProductionStage`
- `Job`
- `Operation`
- `FailureEvent`
- `MaintenanceEvent`
- `RepairEvent`
- `MaterialShortage`
- `ProductionDelay`
- `RiskSignal`
- `SimulationEvent`
- `ScenarioEvaluation`

---

## 3. Supported Relationship Types (`OEGEdgeType`)

- `OCCURRED_ON`
- `AFFECTED`
- `INTERRUPTED`
- `DELAYED`
- `PROPAGATED_TO`
- `CAUSED_BY`
- `ASSOCIATED_WITH`
- `EVALUATED_BY` *(explicitly uses `EVALUATED_BY`, never `VALIDATED_BY`)*

---

## 4. Epistemic Tiers & Provenance Rules

Every node, edge, and `EvidenceItem` records:
- `evidence_id`, `source`, `timestamp`, `related_entity`, `evidence_type`, `supporting_event`, `confidence` (where applicable)
- **Epistemic tier (`EvidenceTier`)**:
  1. `direct_operational_event` — direct events emitted during execution (e.g., `FailureEvent`, `MaintenanceEvent`, `RepairEvent`).
  2. `observed_consequence` — observed effects (e.g., `INTERRUPTED`, `MaterialShortage`, `ProductionDelay`).
  3. `derived_relationship` — explicit dependency-backed propagation (`PROPAGATED_TO`, `CAUSED_BY`, `EVALUATED_BY`).
  4. `uncertain_explanation` — probabilistic outputs such as `RiskSignal` warnings (`ASSOCIATED_WITH` only).
- **Provenance category (`ProvenanceCategory`)**: `observed`, `model_output`, `assumption`, `inference`, `recommendation`, `simulated_outcome`.

### Anti-Spurious-Causality Guarantee
- Edges of type `CAUSED_BY`, `INTERRUPTED`, `PROPAGATED_TO`, `DELAYED`, and `AFFECTED` **require explicit `supporting_event_ids`** recorded by the discrete-event simulator's dependency tracking (`causal_event_ids`).
- Coincident events on unrelated machines/jobs are **never** linked causally solely because they happened close together in time.
- Probabilistic `RiskSignal` nodes are linked via `ASSOCIATED_WITH` (`uncertain_explanation`), never as causal triggers of historical failures.

---

## 5. Public API (`oeg/`)

| Function | Purpose |
|---|---|
| `build_oeg_from_simulation(result)` | Builds `nx.MultiDiGraph` from `SimulationResult` |
| `get_machine_evidence(graph, machine_id)` | Returns connected nodes, edges, and `EvidenceItem`s for a machine |
| `get_job_evidence(graph, job_id)` | Returns connected nodes, edges, and `EvidenceItem`s for a job |
| `trace_disruption_impact(graph, disruption_id)` | Traces downstream impact and returns `AffectedImpactSummary` |
| `get_propagation_paths(graph, disruption_id)` | Returns ordered `PropagationPath` chains with supporting event IDs |
| `get_supporting_events_for_edge(graph, src, dst)` | Returns supporting `SimulationEvent` IDs for an edge |
| `calculate_affected_jobs_and_stages(graph, disruption_id=None)` | Aggregates affected jobs, operations, stages, shortages, and delays |
| `export_oeg_to_dict(graph)` / `export_oeg_to_json(graph)` | Exports graph, evidence store, and summary counts as JSON |
