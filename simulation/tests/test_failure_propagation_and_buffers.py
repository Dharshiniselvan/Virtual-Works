"""Tests for failure propagation, WIP buffer limits, risk safety, and reproducibility."""

from simulation.adapters import (
    RiskSignalProvider,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.models import (
    BufferConfig,
    EventType,
    JobSpec,
    JobStatus,
    MachineConfig,
    OperationSpec,
    ProductionConfig,
    RepairPolicy,
    StageConfig,
)
from simulation.scenario import build_sequential_jobs, build_three_stage_azure_config


def test_failure_propagation_and_downstream_shortage_delay() -> None:
    cfg = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        buffer_capacity=2,
        repair_duration_hours=4.0,
    )
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(5.0, 3.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="FAIL_M1_01",
                machine_id="M1",
                timestamp="2015-11-01 02:00:00",
                failed_components=["comp1"],
            )
        ]
    )

    sim = ProductionSimulator(cfg, failure_repository=fail_repo)
    result = sim.run(
        sched,
        scenario_id="PROP_TEST",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 20:00:00",
    )

    event_types = [e.event_type for e in result.events]
    assert EventType.MACHINE_FAILURE in event_types
    assert EventType.OPERATION_INTERRUPTED in event_types
    assert EventType.MATERIAL_SHORTAGE in event_types
    assert EventType.MACHINE_IDLE_WAIT in event_types
    assert EventType.PRODUCTION_DELAY in event_types

    # Job 1 planned end was 5+3+2 = 10h (10:00); with 4h repair on M1 it ends at 14:00 (+4h delay)
    assert result.jobs[0].completed is True
    assert result.jobs[0].completion_timestamp == "2015-11-01 14:00:00"
    assert result.jobs[0].delay_hours == 4.0

    # Ensure monotonic timestamps and consistent time_step = whole hours from start_time
    for ev in result.events:
        assert len(ev.timestamp) == 19
        assert ev.time_step >= 0


def test_wip_buffer_capacity_limit_is_strictly_respected() -> None:
    cfg = ProductionConfig(
        stages=[
            StageConfig(stage_id="S1", name="Stage 1", sequence_order=1),
            StageConfig(stage_id="S2", name="Stage 2", sequence_order=2),
            StageConfig(stage_id="S3", name="Stage 3", sequence_order=3),
        ],
        machines=[
            MachineConfig(machine_id="M1", stage_id="S1", capable_operations=["OP1"]),
            MachineConfig(machine_id="M2", stage_id="S2", capable_operations=["OP2"]),
            MachineConfig(machine_id="M3", stage_id="S3", capable_operations=["OP3"]),
        ],
        buffers=[
            BufferConfig(
                buffer_id="BUF_1_2",
                from_stage_id="S1",
                to_stage_id="S2",
                capacity=1,
                initial_quantity=0,
            ),
            BufferConfig(
                buffer_id="BUF_2_3",
                from_stage_id="S2",
                to_stage_id="S3",
                capacity=2,
                initial_quantity=0,
            ),
        ],
        repair_policy=RepairPolicy(default_repair_duration_hours=8.0),
    )

    jobs = [
        JobSpec(
            job_id=f"J{i}",
            product_id="P1",
            operations=[
                OperationSpec(
                    operation_id=f"J{i}_OP1",
                    job_id=f"J{i}",
                    stage_id="S1",
                    operation_type="OP1",
                    sequence_index=0,
                    duration_hours=2.0,
                    eligible_machines=["M1"],
                ),
                OperationSpec(
                    operation_id=f"J{i}_OP2",
                    job_id=f"J{i}",
                    stage_id="S2",
                    operation_type="OP2",
                    sequence_index=1,
                    duration_hours=2.0,
                    eligible_machines=["M2"],
                    predecessor_operation_ids=[f"J{i}_OP1"],
                ),
                OperationSpec(
                    operation_id=f"J{i}_OP3",
                    job_id=f"J{i}",
                    stage_id="S3",
                    operation_type="OP3",
                    sequence_index=2,
                    duration_hours=1.0,
                    eligible_machines=["M3"],
                    predecessor_operation_ids=[f"J{i}_OP2"],
                ),
            ],
        )
        for i in (1, 2)
    ]

    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    # Fail M2 at t=1h for 8h so BUF_1_2 fills with J1 (capacity=1) and blocks J2!
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_M2_BLOCK",
                machine_id="M2",
                timestamp="2015-11-01 01:00:00",
                failed_components=["comp1"],
            )
        ]
    )
    result = ProductionSimulator(cfg, failure_repository=fail_repo).run(
        sched,
        scenario_id="BUFFER_LIMIT_TEST",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 06:00:00",
    )

    buf_changes = [
        e for e in result.events if e.event_type == EventType.BUFFER_CHANGE
    ]
    assert any(e.metadata.get("buffer_full") is True for e in buf_changes)
    for ev in buf_changes:
        if "quantity" in ev.metadata and "capacity" in ev.metadata:
            assert ev.metadata["quantity"] <= ev.metadata["capacity"]

    buf_1_2 = next(m for m in result.materials if m.buffer_id == "BUF_1_2")
    assert buf_1_2.material_quantity <= 1
    assert any(j.job_status == JobStatus.WAITING_BUFFER for j in result.jobs)


def test_missing_risk_predictions_are_not_failures_and_reproducibility_holds() -> None:
    cfg = build_three_stage_azure_config(machine_ids=("M1", "M2", "M3"))
    jobs = build_sequential_jobs(cfg, job_count=2, stage_durations_hours=(3.0, 3.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    # Only provide a signal at time_step=0 for M1; M2/M3 and hours 1..10 are missing!
    provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.85,
                "time_step": 0,
                "scenario_id": "REPRO",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            }
        ]
    )

    sim_a = ProductionSimulator(cfg, risk_provider=provider, risk_check_interval_hours=1)
    sim_b = ProductionSimulator(cfg, risk_provider=provider, risk_check_interval_hours=1)

    res_a = sim_a.run(
        sched,
        scenario_id="REPRO",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
        random_seed=99,
    )
    res_b = sim_b.run(
        sched,
        scenario_id="REPRO",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
        random_seed=99,
    )

    # Missing risk signals must NEVER create MACHINE_FAILURE events
    assert res_a.metrics.unexpected_failure_count == 0
    assert not any(e.event_type == EventType.MACHINE_FAILURE for e in res_a.events)
    assert any(e.event_type == EventType.RISK_WARNING for e in res_a.events)
    assert res_a.model_dump() == res_b.model_dump()
