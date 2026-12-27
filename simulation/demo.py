"""End-to-end runnable KAIROS 2027 Simulation & OEG demonstration.

Uses the isolated Azure PdM ground-truth failure log (Nov 2015 window),
configurable 3-stage manufacturing topology, the temporary schedule adapter,
and the NetworkX Operational Evidence Graph.

Usage:
    python -m simulation.demo
"""

from __future__ import annotations

from pathlib import Path

from oeg import (
    build_oeg_from_simulation,
    calculate_affected_jobs_and_stages,
    export_oeg_to_model,
)
from simulation.failure import HistoricalFailureRepository
from simulation.maintenance import (
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from simulation.scenario import (
    ScenarioDefinition,
    ScenarioRunner,
    build_sequential_jobs,
    build_three_stage_azure_config,
)


def run_demo(*, with_risk_model: bool = False) -> None:
    start_time = "2015-11-01 00:00:00"
    end_time = "2015-11-03 00:00:00"
    machines = ("M15", "M69", "M90", "M26", "M43", "M78")

    config = build_three_stage_azure_config(
        machine_ids=machines,
        stage_names=("Forming", "Machining", "Final Inspection"),
        buffer_capacity=3,
        repair_duration_hours=4.0,
        maintenance_duration_hours=2.0,
    )
    jobs = build_sequential_jobs(
        config,
        job_count=4,
        stage_durations_hours=(5.0, 4.0, 3.0),
    )

    failure_repo = HistoricalFailureRepository.from_csv(
        Path("handoff/simulator_only/PdM_failures.csv"),
        start_time=start_time,
        end_time=end_time,
        machine_ids=machines,
    )

    risk_provider = None
    if with_risk_model:
        from simulation.adapters import RiskSignalProvider

        risk_provider = RiskSignalProvider(
            model_path="handoff/data/model.joblib",
            features_path="handoff/data/features.csv",
        )

    scenario_baseline = ScenarioDefinition(
        scenario_id="NOV2015_RUN_TO_FAILURE",
        strategy_name="run_to_failure",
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
                policy_reference="advisory_only_test",
                reason="Advisory warning check",
            )
        ],
    )

    scenario_scheduled_maint = ScenarioDefinition(
        scenario_id="NOV2015_PLANNED_MAINT",
        strategy_name="planned_maintenance",
        start_time=start_time,
        end_time=end_time,
        random_seed=42,
        production_config=config,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MAINT_M15_01",
                machine_id="M15",
                scheduled_start_time="2015-11-01 02:00:00",
                duration_hours=2.0,
                policy_reference="scheduled_window_demo",
            )
        ],
    )

    runner = ScenarioRunner(
        failure_repository=failure_repo,
        risk_provider=risk_provider,
    )
    results, comparison = runner.run_comparison(
        [scenario_baseline, scenario_scheduled_maint]
    )

    print("=== KAIROS 2027 Simulation Comparison ===")
    for row in comparison:
        print(row.model_dump_json())

    baseline_res = results["NOV2015_RUN_TO_FAILURE"]
    graph = build_oeg_from_simulation(baseline_res)
    oeg_export = export_oeg_to_model(graph)
    impact = calculate_affected_jobs_and_stages(graph)

    print("\n=== OEG Summary (NOV2015_RUN_TO_FAILURE) ===")
    print("Nodes/Edges/Evidence:", oeg_export.summary)
    print("Affected Jobs:", impact.affected_jobs)
    print("Affected Stages:", impact.affected_stages)
    print("Disruption IDs:", impact.disruption_ids)


if __name__ == "__main__":
    run_demo(with_risk_model=False)
