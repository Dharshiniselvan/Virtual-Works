"""Tests for ScheduleAdapter isolation, serialization, and Azure PdM integration."""

from pathlib import Path
from typing import Any, Dict, Optional

from simulation.adapters import (
    PlannedOperationAssignment,
    ScheduleAdapter,
    SimulatorScheduleInput,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import HistoricalFailureRepository
from simulation.models import EventType, ProductionConfig, SimulationResult
from simulation.scenario import (
    ScenarioDefinition,
    ScenarioRunner,
    build_sequential_jobs,
    build_three_stage_azure_config,
)


class _FutureShreeMockAdapter(ScheduleAdapter):
    """Demonstrates swapping in a new ScheduleAdapter without changing the engine."""

    def adapt(
        self,
        schedule_payload: Dict[str, Any],
        production_config: ProductionConfig,
        *,
        start_time: Optional[str] = None,
    ) -> SimulatorScheduleInput:
        assignments = [
            PlannedOperationAssignment(
                job_id=item["job"],
                operation_id=item["op"],
                assigned_machine_id=item["machine"],
                planned_start_time=item["start"],
                planned_end_time=item["end"],
            )
            for item in schedule_payload["plan"]
        ]
        out = SimulatorScheduleInput(
            schedule_id=schedule_payload["id"],
            jobs=schedule_payload["jobs"],
            assignments=assignments,
            source_adapter="future_shree_adapter_mock",
        )
        out.validate_against_production(production_config)
        return out


def test_temporary_adapter_and_custom_adapter_swap_and_serialization() -> None:
    cfg = build_three_stage_azure_config(machine_ids=("M1", "M2", "M3"))
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))

    temp_sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    assert temp_sched.source_adapter == "temporary_schedule_adapter"

    custom_sched = _FutureShreeMockAdapter().adapt(
        {
            "id": "SHREE_MOCK_1",
            "jobs": jobs,
            "plan": [
                {
                    "job": "JOB_001",
                    "op": "JOB_001_OP_1",
                    "machine": "M1",
                    "start": "2015-11-01 00:00:00",
                    "end": "2015-11-01 02:00:00",
                },
                {
                    "job": "JOB_001",
                    "op": "JOB_001_OP_2",
                    "machine": "M2",
                    "start": "2015-11-01 02:00:00",
                    "end": "2015-11-01 04:00:00",
                },
                {
                    "job": "JOB_001",
                    "op": "JOB_001_OP_3",
                    "machine": "M3",
                    "start": "2015-11-01 04:00:00",
                    "end": "2015-11-01 06:00:00",
                },
            ],
        },
        cfg,
    )

    sim = ProductionSimulator(cfg)
    res_temp = sim.run(
        temp_sched,
        scenario_id="TEMP",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
    )
    res_custom = sim.run(
        custom_sched,
        scenario_id="CUSTOM",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
    )

    assert res_temp.jobs[0].completion_timestamp == res_custom.jobs[0].completion_timestamp

    # JSON round-trip serialization check
    json_str = res_custom.to_json()
    restored = SimulationResult.model_validate_json(json_str)
    assert restored == res_custom


def test_nov_2015_azure_pdm_historical_failures_end_to_end() -> None:
    failures_path = Path("handoff/simulator_only/PdM_failures.csv")
    machines_path = Path("handoff/data/PdM_machines.csv")
    assert failures_path.exists()
    assert machines_path.exists()

    # M15, M69, M90 all have recorded failures at 2015-11-01 06:00:00 in PdM_failures.csv
    machines = ("M15", "M69", "M90", "M26", "M43", "M78")
    cfg = build_three_stage_azure_config(
        machine_ids=machines,
        machines_csv_path=machines_path,
        repair_duration_hours=4.0,
    )
    jobs = build_sequential_jobs(cfg, job_count=3, stage_durations_hours=(8.0, 4.0, 4.0))
    fail_repo = HistoricalFailureRepository.from_csv(
        failures_path,
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-03 00:00:00",
        machine_ids=machines,
    )
    # M15 has 2 component failures at 2015-11-01 06:00 grouped into 1 breakdown + M69, M90, M26, M43, M78
    assert len(fail_repo.records) >= 6

    scenario = ScenarioDefinition(
        scenario_id="AZURE_NOV_2015",
        strategy_name="run_to_failure",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-03 00:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
    )
    result = ScenarioRunner(failure_repository=fail_repo).run_scenario(scenario)
    assert result.metrics.unexpected_failure_count >= 6
    assert any(
        e.event_type == EventType.MACHINE_FAILURE and e.machine_id == "M15"
        for e in result.events
    )


def test_janani_mock_risk_signal_handoff_integration() -> None:
    import sys
    handoff_dir = Path("handoff").resolve()
    if str(handoff_dir) not in sys.path:
        sys.path.insert(0, str(handoff_dir))

    from risk_signal import generate_mock_signals
    from simulation.adapters import RiskSignalProvider

    mock_signals = generate_mock_signals(
        machine_ids=["M1", "M2", "M3"],
        scenario_id="HANDOFF_MOCK",
        time_steps=5,
        seed=42,
        horizon=24,
    )
    provider = RiskSignalProvider(preloaded_signals=mock_signals)
    cfg = build_three_stage_azure_config(machine_ids=("M1", "M2", "M3"))
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    result = ProductionSimulator(
        cfg,
        risk_provider=provider,
        risk_warning_threshold=0.5,
        risk_check_interval_hours=1,
    ).run(
        sched,
        scenario_id="HANDOFF_MOCK",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 06:00:00",
    )
    assert len(result.risk_signals_observed) == 15
    assert result.metrics.unexpected_failure_count == 0
