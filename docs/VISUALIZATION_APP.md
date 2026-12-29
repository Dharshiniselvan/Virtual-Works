# KAIROS 2027 — OEG Explorer & 3D Factory Visualization

## 1. Architecture Overview

The visualization stack extends the frozen Python `simulation/` and `oeg/` core without altering simulator logic, OEG construction, or Pydantic contracts:

- **Read-Only FastAPI Integration Layer (`backend/app.py`)**:
  - Loads and validates `examples/simulation_result.json` (`SimulationResult`) and `examples/oeg_export.json` (`OEGExport`).
  - Reuses `oeg.build_oeg_from_simulation` and `oeg.calculate_affected_jobs_and_stages` for read-only impact path extraction.
  - Exposes:
    - `GET /api/health`
    - `GET /api/scenarios`
    - `GET /api/scenarios/{scenario_id}/simulation`
    - `GET /api/scenarios/{scenario_id}/oeg`
    - `GET /api/scenarios/{scenario_id}/impact`
- **Isolated React + TypeScript Frontend (`frontend/`)**:
  - **Module A (`OegExplorer.tsx`)**: Cytoscape.js interactive graph renderer with node/edge type filters, view presets (`All Nodes (190)` vs `Disruption Core`), layout switching (`cose`, `breadthfirst`, `concentric`), search by machine/job/operation/event ID, incoming/outgoing relationship navigation, epistemic tier & provenance badges, `EvidenceItem` inspection, and downstream propagation path highlighting.
  - **Module B (`Factory3D.tsx`)**: React Three Fiber + Drei 3D manufacturing line built from `production_config.stages`, `machines`, `buffers`, `state_history`, `risk_signals_observed`, `missing_risk_observations`, and `events`, with deterministic hourly replay (`0h`–`48h`), event-driven production flow animations, buffer fill visualization, and verified OEG propagation overlays.
  - **Module C (`App.tsx`)**: Synchronizes machine and OEG node selection across `Overview`, `3D Factory`, `Evidence Graph`, `Connected (3D + OEG)` split view, and `Scenario Information`, surfacing explicit unavailable messages whenever an entity lacks a counterpart.

## 2. Installation & Startup Commands

### Backend (FastAPI)

From the repository root:

```powershell
python -m uvicorn backend.app:app --host 127.0.0.1 --port 8000
```

### Frontend (React + Vite)

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` (Vite proxies `/api/*` to `http://127.0.0.1:8000`).

### Build & Tests

```powershell
# Python simulator, OEG, and FastAPI tests
python -m pytest simulation/tests oeg/tests backend/tests -v

# Frontend TypeScript check, Vite production build, and Vitest unit tests
npm --prefix frontend run test
npm --prefix frontend run build
```

## 3. Known Limitations & Data Boundaries

- **Static Sample Scenario:** Displays exported scenario `NOV2015_PLANNED_MAINT_HANDOFF` (`48h`, `6` Azure PdM machines across `3` stages, `4` jobs) rather than a live factory stream or full 100-machine run.
- **Strict Historical Replay:** `enable_counterfactual_maintenance_prevention` is `false`, so `suppressed_failures` and `suppressed_alerts` are `[]`.
- **Missing Risk Rows:** `missing_risk_observations` (`6` entries at exact failure timestamps `t=6h` and `t=30h`) are explicitly flagged as `UNAVAILABLE_MISSING_FEATURE_ROW` and never imputed as zero risk or treated as failures.
- **Pending Schedule Integration:** Schedule assignments originate from `temporary_schedule_adapter` pending Shreenithi's `ScheduleResult` adapter.
- **Event-Driven Animation Scope:** Stage-to-stage flow pulses animate only at hour steps containing actual `JOB_MOVEMENT` or `MATERIAL_MOVEMENT` events; other steps render static directional flow lines.
