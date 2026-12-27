"""Scenario execution and matched comparison runner (Section 14)."""

from __future__ import annotations

from typing import Dict, List, Optional, Sequence

from pydantic import BaseModel, ConfigDict

from simulation.adapters.risk_adapter import RiskSignalProvider
from simulation.adapters.schedule_adapter import ScheduleAdapter, TemporaryScheduleAdapter
from simulation.engine.simulator import ProductionSimulator
from simulation.failure.loader import HistoricalFailureRepository
from simulation.models.results import SimulationResult
from simulation.scenario.config import (
    ScenarioDefinition,
    adapt_scenario_schedule,
    resolve_and_validate_maintenance_durations,
)
from simulation.time_utils import format_timestamp


def validate_matched_scenarios(scenarios: Sequence[ScenarioDefinition]) -> None:
    """Validate that compared scenarios share identical baseline conditions.

    All scenarios must share production topology, machine configuration,
    initial material/WIP buffers, jobs/operations, simulation start/end times,
    and random seed. Only explicit intervention settings (such as scheduled
    maintenance windows, maintenance recommendations, preferred machines,
    counterfactual prevention toggle, and strategy metadata) may differ.
    """
    if not scenarios:
        raise ValueError("scenarios must not be empty for comparison.")

    seen_ids: set[str] = set()
    for sc in scenarios:
        if sc.scenario_id in seen_ids:
            raise ValueError(f"Duplicate scenario_id in comparison: {sc.scenario_id!r}.")
        seen_ids.add(sc.scenario_id)

    base = scenarios[0]
    base_start = format_timestamp(base.start_time)
    base_end = format_timestamp(base.end_time)
    base_topology = base.production_config.model_dump(
        exclude={
            "enable_counterfactual_maintenance_prevention",
            "counterfactual_prevention_window_hours",
        }
    )
    base_jobs = [j.model_dump() for j in base.jobs]
    shared_maint_duration = base.production_config.default_maintenance_duration_hours
    if base.scheduled_maintenances:
        resolve_and_validate_maintenance_durations(
            base, shared_duration_hours=shared_maint_duration
        )

    for sc in scenarios[1:]:
        if format_timestamp(sc.start_time) != base_start or format_timestamp(sc.end_time) != base_end:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} simulation period "
                f"({sc.start_time} -> {sc.end_time}) does not match baseline "
                f"{base.scenario_id!r} ({base_start} -> {base_end})."
            )
        if sc.random_seed != base.random_seed:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} random_seed ({sc.random_seed}) "
                f"does not match baseline {base.scenario_id!r} ({base.random_seed})."
            )
        sc_topology = sc.production_config.model_dump(
            exclude={
                "enable_counterfactual_maintenance_prevention",
                "counterfactual_prevention_window_hours",
            }
        )
        if sc_topology["stages"] != base_topology["stages"]:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} production stages do not match baseline {base.scenario_id!r}."
            )
        if sc_topology["machines"] != base_topology["machines"]:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} machine configuration does not match baseline {base.scenario_id!r}."
            )
        if sc_topology["buffers"] != base_topology["buffers"]:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} initial material/WIP buffer conditions do not match baseline {base.scenario_id!r}."
            )
        if (
            sc_topology["repair_policy"] != base_topology["repair_policy"]
            or sc_topology["restart_policy"] != base_topology["restart_policy"]
            or sc_topology["default_maintenance_duration_hours"]
            != base_topology["default_maintenance_duration_hours"]
        ):
            raise ValueError(
                f"Scenario {sc.scenario_id!r} repair/restart/maintenance policy defaults do not match baseline {base.scenario_id!r}."
            )
        if [j.model_dump() for j in sc.jobs] != base_jobs:
            raise ValueError(
                f"Scenario {sc.scenario_id!r} jobs/operations do not match baseline {base.scenario_id!r}."
            )
        if sc.scheduled_maintenances:
            resolve_and_validate_maintenance_durations(
                sc, shared_duration_hours=shared_maint_duration
            )


class ScenarioComparisonRow(BaseModel):
    """Structured summary row for fair multi-scenario comparison."""

    model_config = ConfigDict(extra="forbid")

    scenario_id: str
    strategy_name: str
    random_seed: int
    completed_jobs_count: int
    total_jobs_count: int
    makespan_hours: float
    throughput_jobs_per_hour: float
    total_job_delay_hours: float
    planned_maintenance_downtime_hours: float
    unexpected_failure_downtime_hours: float
    planned_maintenance_executions: int
    unexpected_failure_count: int
    suppressed_failure_count: int = 0
    average_machine_utilization: float


class ScenarioRunner:
    """Executes one or more matched scenarios using shared conditions."""

    def __init__(
        self,
        *,
        failure_repository: Optional[HistoricalFailureRepository] = None,
        risk_provider: Optional[RiskSignalProvider] = None,
        schedule_adapter: Optional[ScheduleAdapter] = None,
        risk_warning_threshold: float = 0.5,
        risk_check_interval_hours: Optional[int] = 1,
    ) -> None:
        self._failure_repo = failure_repository
        self._risk_provider = risk_provider
        self._schedule_adapter = schedule_adapter or TemporaryScheduleAdapter()
        self._risk_warning_threshold = risk_warning_threshold
        self._risk_check_interval_hours = risk_check_interval_hours

    def run_scenario(self, scenario: ScenarioDefinition) -> SimulationResult:
        """Run a single ScenarioDefinition and return SimulationResult."""
        schedule_input = adapt_scenario_schedule(
            scenario, adapter=self._schedule_adapter
        )
        simulator = ProductionSimulator(
            scenario.production_config,
            failure_repository=self._failure_repo,
            risk_provider=self._risk_provider,
            risk_warning_threshold=self._risk_warning_threshold,
            risk_check_interval_hours=self._risk_check_interval_hours,
        )
        return simulator.run(
            schedule_input,
            scenario_id=scenario.scenario_id,
            start_time=scenario.start_time,
            end_time=scenario.end_time,
            strategy_name=scenario.strategy_name,
            random_seed=scenario.random_seed,
            maintenance_recommendations=scenario.maintenance_recommendations,
            scenario_configuration=scenario.scenario_configuration,
        )

    def run_comparison(
        self, scenarios: Sequence[ScenarioDefinition]
    ) -> tuple[Dict[str, SimulationResult], List[ScenarioComparisonRow]]:
        """Validate matched conditions, execute scenarios, and return comparison table."""
        validate_matched_scenarios(scenarios)
        results: Dict[str, SimulationResult] = {}
        rows: List[ScenarioComparisonRow] = []
        for scenario in scenarios:
            res = self.run_scenario(scenario)
            results[scenario.scenario_id] = res
            m = res.metrics
            rows.append(
                ScenarioComparisonRow(
                    scenario_id=scenario.scenario_id,
                    strategy_name=scenario.strategy_name,
                    random_seed=scenario.random_seed,
                    completed_jobs_count=m.completed_jobs_count,
                    total_jobs_count=m.total_jobs_count,
                    makespan_hours=m.makespan_hours,
                    throughput_jobs_per_hour=m.throughput_jobs_per_hour,
                    total_job_delay_hours=m.total_job_delay_hours,
                    planned_maintenance_downtime_hours=m.planned_maintenance_downtime_hours,
                    unexpected_failure_downtime_hours=m.unexpected_failure_downtime_hours,
                    planned_maintenance_executions=m.planned_maintenance_executions,
                    unexpected_failure_count=m.unexpected_failure_count,
                    suppressed_failure_count=m.suppressed_failure_count,
                    average_machine_utilization=m.average_machine_utilization,
                )
            )
        return results, rows
