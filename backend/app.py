"""Read-only FastAPI service exposing exported SimulationResult and OEGExport JSONs.

Strictly read-only:
- Loads existing validated JSON exports from ``examples/``.
- Does not modify ``simulation/``, ``oeg/``, or Pydantic schemas.
- Reuses existing ``SimulationResult``, ``OEGExport``, and ``oeg.traversal`` contracts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from oeg import (
    AffectedImpactSummary,
    OEGExport,
    build_oeg_from_simulation,
    calculate_affected_jobs_and_stages,
)
from simulation.models import SimulationResult

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_EXAMPLES_DIR = PROJECT_ROOT / "examples"


@dataclass(frozen=True)
class LoadedScenarioBundle:
    scenario_id: str
    simulation_result: Optional[SimulationResult]
    oeg_export: Optional[OEGExport]
    impact_summary: Optional[AffectedImpactSummary]
    simulation_source_path: Optional[str]
    oeg_source_path: Optional[str]


def _load_scenario_bundles(examples_dir: Path) -> Dict[str, LoadedScenarioBundle]:
    """Load and validate exported SimulationResult and OEGExport files."""
    sim_path = examples_dir / "simulation_result.json"
    oeg_path = examples_dir / "oeg_export.json"

    sim_result: Optional[SimulationResult] = None
    oeg_export: Optional[OEGExport] = None

    if sim_path.is_file():
        sim_result = SimulationResult.model_validate_json(
            sim_path.read_text(encoding="utf-8")
        )
    if oeg_path.is_file():
        oeg_export = OEGExport.model_validate_json(
            oeg_path.read_text(encoding="utf-8")
        )

    bundles: Dict[str, LoadedScenarioBundle] = {}
    if sim_result is not None:
        sid = sim_result.scenario_metadata.scenario_id
        matched_oeg = (
            oeg_export if oeg_export is not None and oeg_export.scenario_id == sid else None
        )
        graph = build_oeg_from_simulation(sim_result)
        impact = calculate_affected_jobs_and_stages(graph)
        bundles[sid] = LoadedScenarioBundle(
            scenario_id=sid,
            simulation_result=sim_result,
            oeg_export=matched_oeg,
            impact_summary=impact,
            simulation_source_path=str(sim_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
            oeg_source_path=(
                str(oeg_path.relative_to(PROJECT_ROOT)).replace("\\", "/")
                if matched_oeg is not None
                else None
            ),
        )
    elif oeg_export is not None:
        sid = oeg_export.scenario_id
        bundles[sid] = LoadedScenarioBundle(
            scenario_id=sid,
            simulation_result=None,
            oeg_export=oeg_export,
            impact_summary=None,
            simulation_source_path=None,
            oeg_source_path=str(oeg_path.relative_to(PROJECT_ROOT)).replace("\\", "/"),
        )
    return bundles


def create_app(examples_dir: Optional[Path] = None) -> FastAPI:
    resolved_examples = Path(
        examples_dir or os.environ.get("KAIROS_EXAMPLES_DIR", DEFAULT_EXAMPLES_DIR)
    )
    bundles = _load_scenario_bundles(resolved_examples)

    app = FastAPI(
        title="KAIROS 2027 Visualization API",
        description="Read-only API serving SimulationResult, OEGExport, and OEG impact summaries.",
        version="1.0.0",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:4173",
            "http://127.0.0.1:4173",
        ],
        allow_credentials=False,
        allow_methods=["GET"],
        allow_headers=["*"],
    )

    def _get_bundle(scenario_id: str) -> LoadedScenarioBundle:
        if scenario_id not in bundles:
            raise HTTPException(
                status_code=404,
                detail=f"Scenario {scenario_id!r} not found. Available: {sorted(bundles.keys())}",
            )
        return bundles[scenario_id]

    @app.get("/api/health")
    def get_health() -> Dict[str, Any]:
        return {
            "status": "ok",
            "scenarios_loaded": sorted(bundles.keys()),
        }

    @app.get("/api/scenarios")
    def list_scenarios() -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for sid, b in bundles.items():
            sim = b.simulation_result
            oeg = b.oeg_export
            rows.append(
                {
                    "scenario_id": sid,
                    "strategy_name": (
                        sim.scenario_metadata.strategy_name
                        if sim
                        else (oeg.strategy_name if oeg else "")
                    ),
                    "execution_status": (
                        sim.scenario_metadata.execution_status if sim else "UNKNOWN"
                    ),
                    "start_time": sim.scenario_metadata.start_time if sim else None,
                    "end_time": sim.scenario_metadata.end_time if sim else None,
                    "simulation_period_hours": (
                        sim.scenario_metadata.simulation_period_hours if sim else None
                    ),
                    "machine_count": len(sim.machines) if sim else 0,
                    "job_count": len(sim.jobs) if sim else 0,
                    "event_count": len(sim.events) if sim else 0,
                    "oeg_summary": oeg.summary if oeg else None,
                    "has_simulation": sim is not None,
                    "has_oeg": oeg is not None,
                    "simulation_source_path": b.simulation_source_path,
                    "oeg_source_path": b.oeg_source_path,
                }
            )
        return rows

    @app.get("/api/scenarios/{scenario_id}/simulation")
    def get_simulation(scenario_id: str) -> Dict[str, Any]:
        bundle = _get_bundle(scenario_id)
        if bundle.simulation_result is None:
            raise HTTPException(
                status_code=404,
                detail=f"SimulationResult export unavailable for scenario {scenario_id!r}.",
            )
        return bundle.simulation_result.model_dump(mode="json")

    @app.get("/api/scenarios/{scenario_id}/oeg")
    def get_oeg(scenario_id: str) -> Dict[str, Any]:
        bundle = _get_bundle(scenario_id)
        if bundle.oeg_export is None:
            raise HTTPException(
                status_code=404,
                detail=f"OEGExport unavailable for scenario {scenario_id!r}.",
            )
        return bundle.oeg_export.model_dump(mode="json")

    @app.get("/api/scenarios/{scenario_id}/impact")
    def get_impact(scenario_id: str) -> Dict[str, Any]:
        bundle = _get_bundle(scenario_id)
        if bundle.impact_summary is None:
            raise HTTPException(
                status_code=404,
                detail=f"Impact summary unavailable for scenario {scenario_id!r}.",
            )
        return bundle.impact_summary.model_dump(mode="json")

    return app


app = create_app()
