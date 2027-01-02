
from typing import Any

from core.contracts import MaintenanceDecision
from core.schemas import SimulationResult as KairosSimulationResult

from modules.impact_analysis.engine import analyze_impact
from modules.maintenance.engine import generate_recommendations
from modules.maintenance.approval import process_maintenance_decision
from modules.scheduling.operation_optimizer import optimize_operations

from integration.simulator_adapter import KairosSimulatorAdapter
from integration.result_adapter import KairosResultAdapter
from integration.response_adapter import KairosResponseAdapter

from simulation.scenario import ScenarioDefinition, ScenarioRunner
from simulation.maintenance import (
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from oeg import (
    build_oeg_from_simulation,
    export_oeg_to_dict,
)

def _convert_maintenance_recommendations(recommendations):
    """Convert KAIROS recommendations into simulator-native objects."""

    return [
        MaintenanceRecommendation(
            recommendation_id=item["recommendation_id"],
            machine_id=item["machine_id"],
            recommended_at=item["recommended_at"],
            recommended_duration_hours=item["recommended_duration_hours"],
            policy_reference=item["policy_reference"],
            reason=item["reason"],
        )
        for item in recommendations
    ]


def _convert_simulation_for_impact(simulation_result):
    """Convert simulator machine results into KAIROS records."""

    scenario_metadata = simulation_result.scenario_metadata

    scenario_id = (
        scenario_metadata.scenario_id
        if hasattr(scenario_metadata, "scenario_id")
        else scenario_metadata["scenario_id"]
    )

    return [
        KairosSimulationResult(
            scenario_id=scenario_id,
            machine_id=machine.machine_id,
            production_rate=0,
            output_quantity=0,
            defect_count=0,
            downtime_hours=float(machine.downtime_hours),
            simulation_status="completed",
        )
        for machine in simulation_result.machines
    ]


def run_kairos_pipeline(
    *,
    scenario: ScenarioDefinition,
    machines: list,
    risk_signals: list,
    orders: list,
    maintenance_decisions: dict,
    baseline_simulation_result: Any,
    priorities: dict | None = None,
    policy: Any = None,
    assumed_recovery_hours: float = 8.0,
    failure_repository: Any = None,
    risk_provider: Any = None,
):
    """Run the complete KAIROS maintenance, scheduling and simulation pipeline."""

    scenario_id = scenario.scenario_id
    start_time = scenario.start_time

    # 1. Generate maintenance recommendations
    recommendations = generate_recommendations(
        risk_signals,
        policy=policy,
        evaluated_at=start_time,
    )

    # 2. Process human approval decisions
    maintenance_results = []
    approved_windows = []

    for recommendation in recommendations:
        machine_id = recommendation["machine_id"]
        decision_data = maintenance_decisions.get(machine_id)

        if decision_data is None:
            maintenance_results.append({
                "machine_id": machine_id,
                "status": "AWAITING_APPROVAL",
                "recommendation": recommendation,
            })
            continue

        decision = MaintenanceDecision(
            recommendation_id=recommendation["recommendation_id"],
            machine_id=machine_id,
            decision=decision_data["decision"],
            decided_at=decision_data["decided_at"],
            deferred_start_time=decision_data.get("deferred_start_time"),
            operator_note=decision_data.get("operator_note"),
        )

        result = process_maintenance_decision(
            recommendation,
            decision,
            scheduled_start_time=decision_data.get("scheduled_start_time"),
        )

        maintenance_results.append(result)

        if result["status"] == "SCHEDULED":
            approved_windows.append(
                ScheduledMaintenanceWindow.model_validate(
                    result["scheduled_maintenance"]
                )
            )

    # 3. Optimize every operation
    optimized_assignments = optimize_operations(
        scenario.jobs,
        scenario.production_config.machines,
        start_time=start_time,
        priorities=priorities,
        maintenance_windows=approved_windows,
    )

    # 4. Convert recommendations for simulator
    simulator_recommendations = _convert_maintenance_recommendations(
        recommendations
    )

    # 5. Align simulator maintenance duration
    optimized_production_config = scenario.production_config

    if approved_windows:
        durations = [
            float(window.duration_hours)
            for window in approved_windows
        ]

        expected_duration = durations[0]

        if any(
            abs(duration - expected_duration) > 1e-9
            for duration in durations
        ):
            raise ValueError(
                "Approved maintenance windows have different durations. "
                "The simulator currently requires one shared duration."
            )

        optimized_production_config = (
            scenario.production_config.model_copy(
                update={
                    "default_maintenance_duration_hours": expected_duration
                }
            )
        )

    # 6. Create optimized scenario
    adapter = KairosSimulatorAdapter(optimized_assignments)

    optimized_scenario = scenario.model_copy(
        update={
            "strategy_name": "KAIROS_OPTIMIZED",
            "production_config": optimized_production_config,
            "scheduled_maintenances": approved_windows,
            "maintenance_recommendations": simulator_recommendations,
        }
    )

    # 7. Execute optimized simulation
    runner = ScenarioRunner(
        failure_repository=failure_repository,
        risk_provider=risk_provider,
        schedule_adapter=adapter,
    )

    optimized_simulation = runner.run_scenario(optimized_scenario)
       # 8. Generate baseline and optimized Operational Evidence Graphs
    baseline_oeg = export_oeg_to_dict(
        build_oeg_from_simulation(baseline_simulation_result)
    )

    optimized_oeg = export_oeg_to_dict(
        build_oeg_from_simulation(optimized_simulation)
    )
    # 8. Adapt simulator results
    baseline_output = KairosResultAdapter.adapt(
        baseline_simulation_result
    )

    optimized_output = KairosResultAdapter.adapt(
        optimized_simulation
    )

    # 9. Calculate baseline and optimized impact
    baseline_impact = analyze_impact(
        scenario_id,
        machines,
        risk_signals,
        _convert_simulation_for_impact(baseline_simulation_result),
        orders,
        assumed_recovery_hours,
    )

    optimized_impact = analyze_impact(
        scenario_id,
        machines,
        risk_signals,
        _convert_simulation_for_impact(optimized_simulation),
        orders,
        assumed_recovery_hours,
    )

    # 10. Build final dashboard response
    pipeline_output = {
        "scenario_id": scenario_id,
        "pipeline_status": "COMPLETED",
        "risk_signals": risk_signals,
        "maintenance_recommendations": recommendations,
        "maintenance_decisions": maintenance_results,
        "approved_maintenance_windows": approved_windows,
        "optimized_assignments": optimized_assignments,
        "baseline_results": baseline_output,
        "optimized_results": optimized_output,
        "baseline_impact": baseline_impact,
        "optimized_impact": optimized_impact,
        "baseline_oeg": baseline_oeg,
        "optimized_oeg": optimized_oeg,
    }

    return KairosResponseAdapter.adapt(pipeline_output)
