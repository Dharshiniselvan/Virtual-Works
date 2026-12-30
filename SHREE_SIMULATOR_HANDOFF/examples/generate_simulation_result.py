"""Generate a representative SimulationResult and companion OEG JSON for handoff.

Uses only existing supported interfaces in ``simulation/`` and ``oeg/`` without
modifying simulator logic, schemas, or future failure isolation.

Usage:
    python examples/generate_simulation_result.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from oeg import (
    OEGExport,
    build_oeg_from_simulation,
    calculate_affected_jobs_and_stages,
    export_oeg_to_json,
)
from simulation.adapters import RiskSignalProvider
from simulation.failure import HistoricalFailureRepository
from simulation.maintenance import MaintenanceRecommendation, ScheduledMaintenanceWindow
from simulation.models import SimulationResult
from simulation.scenario import (
    ScenarioDefinition,
    ScenarioRunner,
    build_sequential_jobs,
    build_three_stage_azure_config,
)


def main() -> None:
    examples_dir = PROJECT_ROOT / "examples"
    examples_dir.mkdir(parents=True, exist_ok=True)
    sim_output_path = examples_dir / "simulation_result.json"
    oeg_output_path = examples_dir / "oeg_export.json"

    start_time = "2015-11-01 00:00:00"
    end_time = "2015-11-03 00:00:00"
    machines = ("M15", "M69", "M90", "M26", "M43", "M78")

    config = build_three_stage_azure_config(
        machine_ids=machines,
        stage_names=("Forming", "Machining", "Final Inspection"),
        machines_csv_path=PROJECT_ROOT / "handoff/data/PdM_machines.csv",
        buffer_capacity=3,
        initial_raw_material=50,
        repair_duration_hours=4.0,
        maintenance_duration_hours=2.0,
        enable_counterfactual_maintenance_prevention=False,
    )
    jobs = build_sequential_jobs(
        config,
        job_count=4,
        stage_durations_hours=(5.0, 4.0, 3.0),
    )

    failure_repo = HistoricalFailureRepository.from_csv(
        PROJECT_ROOT / "handoff/simulator_only/PdM_failures.csv",
        start_time=start_time,
        end_time=end_time,
        machine_ids=machines,
    )
    risk_provider = RiskSignalProvider(
        model_path=PROJECT_ROOT / "handoff/data/model.joblib",
        features_path=PROJECT_ROOT / "handoff/data/features.csv",
    )

    scenario = ScenarioDefinition(
        scenario_id="NOV2015_PLANNED_MAINT_HANDOFF",
        strategy_name="planned_maintenance",
        start_time=start_time,
        end_time=end_time,
        random_seed=42,
        production_config=config,
        jobs=jobs,
        maintenance_recommendations=[
            MaintenanceRecommendation(
                recommendation_id="REC_M15_01",
                machine_id="M15",
                recommended_at="2015-11-01 01:00:00",
                recommended_duration_hours=2.0,
                policy_reference="advisory_risk_threshold_0.5",
                reason="Advisory warning check after elevated t=0 risk signal on M15",
            )
        ],
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MAINT_M15_01",
                machine_id="M15",
                scheduled_start_time="2015-11-01 02:00:00",
                duration_hours=2.0,
                recommendation_id="REC_M15_01",
                policy_reference="scheduled_window_demo",
            )
        ],
        scenario_configuration={
            "topology": "3-stage Azure PdM manufacturing line",
            "stage_names": ["Forming", "Machining", "Final Inspection"],
            "machine_ids": list(machines),
            "buffer_capacity": 3,
            "initial_raw_material": 50,
            "job_count": 4,
            "stage_durations_hours": [5.0, 4.0, 3.0],
            "repair_duration_hours": 4.0,
            "maintenance_duration_hours": 2.0,
            "risk_warning_threshold": 0.5,
            "risk_check_interval_hours": 6,
            "risk_model_artifact": "handoff/data/model.joblib",
            "risk_features_artifact": "handoff/data/features.csv",
            "oeg_export_path": "examples/oeg_export.json",
            "oeg_builder": "oeg.build_oeg_from_simulation",
        },
    )

    runner = ScenarioRunner(
        failure_repository=failure_repo,
        risk_provider=risk_provider,
        risk_warning_threshold=0.5,
        risk_check_interval_hours=6,
    )
    result = runner.run_scenario(scenario)

    sim_json = result.to_json(indent=2)
    sim_output_path.write_text(sim_json, encoding="utf-8")

    graph = build_oeg_from_simulation(result)
    oeg_json = export_oeg_to_json(graph, indent=2)
    oeg_output_path.write_text(oeg_json, encoding="utf-8")

    # Validate JSON parses and conforms strictly to Pydantic schemas
    parsed_json = json.loads(sim_output_path.read_text(encoding="utf-8"))
    assert isinstance(parsed_json, dict)
    validated_result = SimulationResult.model_validate_json(
        sim_output_path.read_text(encoding="utf-8")
    )
    assert validated_result == result

    validated_oeg = OEGExport.model_validate_json(
        oeg_output_path.read_text(encoding="utf-8")
    )
    impact = calculate_affected_jobs_and_stages(graph)

    print(f"Exported SimulationResult: {sim_output_path}")
    print(f"Exported OEGExport:        {oeg_output_path}")
    print(f"Scenario ID:               {validated_result.scenario_metadata.scenario_id}")
    print(f"Execution Status:          {validated_result.scenario_metadata.execution_status}")
    print(f"Machines / Jobs / Events:  {len(validated_result.machines)} / {len(validated_result.jobs)} / {len(validated_result.events)}")
    print(f"Risk Observed / Missing:   {len(validated_result.risk_signals_observed)} / {len(validated_result.missing_risk_observations)}")
    print(f"Maintenance Records:       {len(validated_result.maintenance_records)}")
    print(f"OEG Summary:               {validated_oeg.summary}")
    print(f"OEG Affected Jobs/Stages:  {impact.affected_jobs} / {impact.affected_stages}")


if __name__ == "__main__":
    main()
