"""Deterministic metric calculations and discrete-event edge-case tests."""

import pytest

from simulation.adapters import (
    PlannedOperationAssignment,
    SimulatorScheduleInput,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.maintenance import ScheduledMaintenanceWindow
from simulation.models import (
    EventType,
    JobSpec,
    MachineConfig,
    MachineState,
    OperationSpec,
    ProductionConfig,
    RepairPolicy,
    StageConfig,
)


def _simple_config(*, repair_hours: float = 4.0) -> ProductionConfig:
    return ProductionConfig(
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
        repair_policy=RepairPolicy(default_repair_duration_hours=repair_hours),
    )


def test_deterministic_metrics_and_elapsed_vs_accumulated_downtime() -> None:
    """Manually verifiable metric values for overlapping machine downtimes:

    Horizon: 10.0h (00:00 -> 10:00), 3 machines (M1, M2, M3), 1 job (2h + 2h + 1h = 5h).
    - Planned maintenance on M1: 00:00 -> 02:00 (2h)
    - Planned maintenance on M2: 01:00 -> 03:00 (2h)
      -> Accumulated planned machine-hours = 2 + 2 = 4.0h
      -> Elapsed factory planned maintenance (union [00,02] U [01,03]) = 3.0h
    - Failure on M2 at 05:00 -> repair 3h (05:00 -> 08:00)
    - Failure on M3 at 06:00 -> repair 3h (06:00 -> 09:00)
      -> Accumulated unexpected machine-hours = 3 + 3 = 6.0h
      -> Elapsed factory unexpected failure (union [05,08] U [06,09]) = 4.0h
      -> Elapsed factory any downtime = 3.0 + 4.0 = 7.0h
    """
    cfg = _simple_config(repair_hours=3.0)
    job = JobSpec(
        job_id="J1",
        product_id="P1",
        operations=[
            OperationSpec(
                operation_id="OP1",
                job_id="J1",
                stage_id="S1",
                operation_type="OP1",
                sequence_index=0,
                duration_hours=2.0,
                eligible_machines=["M1"],
            ),
            OperationSpec(
                operation_id="OP2",
                job_id="J1",
                stage_id="S2",
                operation_type="OP2",
                sequence_index=1,
                duration_hours=2.0,
                eligible_machines=["M2"],
                predecessor_operation_ids=["OP1"],
            ),
            OperationSpec(
                operation_id="OP3",
                job_id="J1",
                stage_id="S3",
                operation_type="OP3",
                sequence_index=2,
                duration_hours=1.0,
                eligible_machines=["M3"],
                predecessor_operation_ids=["OP2"],
            ),
        ],
    )
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(
            jobs=[job],
            scheduled_maintenances=[
                ScheduledMaintenanceWindow(
                    maintenance_id="MW_M1",
                    machine_id="M1",
                    scheduled_start_time="2015-11-01 00:00:00",
                    duration_hours=2.0,
                ),
                ScheduledMaintenanceWindow(
                    maintenance_id="MW_M2",
                    machine_id="M2",
                    scheduled_start_time="2015-11-01 01:00:00",
                    duration_hours=2.0,
                ),
            ],
        ),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    # Planned schedule: OP1 on M1 (02->04), OP2 on M2 (04->06), OP3 on M3 (06->07).
    # Fail M2 at 05:00 (interrupts OP2 after 1h, repair 05->08, resumes 08->09).
    # Fail M3 at 06:00 (while IDLE, repair 06->09).
    # OP3 runs 09->10 -> J1 completes at 10:00 (makespan=10.0h, delay=3.0h vs planned 07:00).
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_M2",
                machine_id="M2",
                timestamp="2015-11-01 05:00:00",
                failed_components=["comp1"],
            ),
            FailureRecord(
                failure_id="F_M3",
                machine_id="M3",
                timestamp="2015-11-01 06:00:00",
                failed_components=["comp2"],
            ),
        ]
    )
    res = ProductionSimulator(cfg, failure_repository=fail_repo).run(
        sched,
        scenario_id="METRICS_EXACT",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
    )

    m = res.metrics
    assert m.completed_jobs_count == 1
    assert m.makespan_hours == 10.0
    assert m.throughput_jobs_per_hour == pytest.approx(0.1)
    assert m.job_delays_hours["J1"] == 3.0
    assert m.planned_maintenance_downtime_hours == 4.0
    assert m.unexpected_failure_downtime_hours == 6.0
    assert m.total_downtime_hours == 10.0
    assert m.elapsed_factory_planned_maintenance_hours == 3.0
    assert m.elapsed_factory_unexpected_failure_hours == 4.0
    assert m.elapsed_factory_any_downtime_hours == 7.0
    assert m.machine_utilization == {"M1": 0.2, "M2": 0.2, "M3": 0.1}
    assert m.machine_idle_time_hours == {"M1": 6.0, "M2": 3.0, "M3": 6.0}
    # State conservation check per machine: processing + idle + planned + unexpected == 10.0h
    for mo in res.machines:
        total_accounted = (
            mo.processing_time_hours
            + mo.idle_time_hours
            + mo.planned_maintenance_downtime_hours
            + mo.unexpected_failure_downtime_hours
        )
        assert total_accounted == pytest.approx(10.0)


def test_incomplete_horizon_throughput_and_partial_operation_progress() -> None:
    cfg = _simple_config(repair_hours=2.0)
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
                    duration_hours=4.0,
                    eligible_machines=["M1"],
                )
            ],
        )
        for i in (1, 2)
    ]
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    # Run for 6h: J1 finishes at 04:00, J2 runs 04:00->06:00 (2h of 4h = 0.5 progress at end_time)
    res = ProductionSimulator(cfg).run(
        sched,
        scenario_id="PARTIAL_HORIZON",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 06:00:00",
    )
    assert res.metrics.completed_jobs_count == 1
    assert res.metrics.total_jobs_count == 2
    assert res.metrics.makespan_hours == 4.0
    # Throughput must divide by 6.0h period (1/6), NOT 4.0h subset makespan!
    assert res.metrics.throughput_jobs_per_hour == pytest.approx(1.0 / 6.0, rel=1e-5)

    m1 = next(m for m in res.machines if m.machine_id == "M1")
    assert m1.current_state == MachineState.PROCESSING
    assert m1.current_job_id == "J2"
    assert m1.processing_progress == pytest.approx(0.5)


def test_simultaneous_op_completion_and_failure_and_failure_during_maintenance() -> None:
    cfg = _simple_config(repair_hours=2.0)
    jobs = [
        JobSpec(
            job_id="J1",
            product_id="P1",
            operations=[
                OperationSpec(
                    operation_id="J1_OP1",
                    job_id="J1",
                    stage_id="S1",
                    operation_type="OP1",
                    sequence_index=0,
                    duration_hours=3.0,
                    eligible_machines=["M1"],
                )
            ],
        ),
        JobSpec(
            job_id="J2",
            product_id="P1",
            operations=[
                OperationSpec(
                    operation_id="J2_OP1",
                    job_id="J2",
                    stage_id="S1",
                    operation_type="OP1",
                    sequence_index=0,
                    duration_hours=3.0,
                    eligible_machines=["M1"],
                )
            ],
        ),
    ]
    sched = SimulatorScheduleInput(
        schedule_id="SIMUL_TEST",
        jobs=jobs,
        assignments=[
            PlannedOperationAssignment(
                job_id="J1",
                operation_id="J1_OP1",
                assigned_machine_id="M1",
                planned_start_time="2015-11-01 00:00:00",
                planned_end_time="2015-11-01 03:00:00",
            ),
            PlannedOperationAssignment(
                job_id="J2",
                operation_id="J2_OP1",
                assigned_machine_id="M1",
                planned_start_time="2015-11-01 03:00:00",
                planned_end_time="2015-11-01 06:00:00",
            ),
        ],
    )
    # Fail M1 at exact timestamp 03:00 (when J1_OP1 ends and J2_OP1 is planned to start).
    # J1_OP1 must complete cleanly first, J2_OP1 must NOT start prematurely before failure!
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_EXACT_3H",
                machine_id="M1",
                timestamp="2015-11-01 03:00:00",
                failed_components=["comp1"],
            )
        ]
    )
    res = ProductionSimulator(cfg, failure_repository=fail_repo).run(
        sched,
        scenario_id="SIMUL_EDGE",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
    )
    assert not any(e.event_type == EventType.OPERATION_INTERRUPTED for e in res.events)
    assert res.jobs[0].completion_timestamp == "2015-11-01 03:00:00"
    assert res.jobs[1].completion_timestamp == "2015-11-01 08:00:00"

    # Also test failure during scheduled maintenance + empty job schedule
    empty_sched = SimulatorScheduleInput(
        schedule_id="EMPTY_WITH_MAINT",
        jobs=[],
        assignments=[],
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_EMPTY",
                machine_id="M1",
                scheduled_start_time="2015-11-01 01:00:00",
                duration_hours=4.0,
            )
        ],
    )
    res_empty = ProductionSimulator(cfg, failure_repository=fail_repo).run(
        empty_sched,
        scenario_id="EMPTY_SCHED",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 08:00:00",
    )
    assert res_empty.metrics.completed_jobs_count == 0
    assert res_empty.metrics.planned_maintenance_downtime_hours == 2.0  # 01:00 -> 03:00 before failure
    assert res_empty.metrics.unexpected_failure_downtime_hours == 2.0  # 03:00 -> 05:00 repair
    assert not any(
        e.event_type == EventType.MAINTENANCE_COMPLETION for e in res_empty.events
    )
