"""Tests for machine state transitions, failure repair, and maintenance rules."""

import pytest

from simulation.adapters import PlannedOperationAssignment, SimulatorScheduleInput
from simulation.engine import ProductionSimulator
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.machine import MachineManager
from simulation.maintenance import (
    HISTORICAL_REPLAY_LIMITATION_NOTE,
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from simulation.models import (
    EventType,
    JobSpec,
    MachineConfig,
    MachineState,
    MaintenanceStatus,
    OperationRuntime,
    OperationSpec,
    ProductionConfig,
    RepairPolicy,
    RestartPolicy,
    StageConfig,
)


def _make_three_stage_config(
    *,
    restart_policy: RestartPolicy = RestartPolicy.RESUME_REMAINING,
    repair_hours: float = 3.0,
) -> ProductionConfig:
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
        repair_policy=RepairPolicy(
            repair_delay_hours=0.0,
            default_repair_duration_hours=repair_hours,
        ),
        restart_policy=restart_policy,
    )


def test_machine_cannot_process_two_jobs_simultaneously_or_while_failed() -> None:
    cfg = _make_three_stage_config()
    mgr = MachineManager(cfg, "2015-11-01 00:00:00")

    op1 = OperationRuntime(
        operation_id="OP_A",
        job_id="J1",
        stage_id="S1",
        operation_type="OP1",
        nominal_duration_hours=4.0,
        remaining_work_hours=4.0,
    )
    op2 = OperationRuntime(
        operation_id="OP_B",
        job_id="J2",
        stage_id="S1",
        operation_type="OP1",
        nominal_duration_hours=4.0,
        remaining_work_hours=4.0,
    )

    mgr.start_operation("M1", op1, "2015-11-01 00:00:00", 0, "EVT_1")
    with pytest.raises(RuntimeError, match="current state is PROCESSING"):
        mgr.start_operation("M1", op2, "2015-11-01 01:00:00", 1, "EVT_2")

    mgr.fail_machine(
        "M1",
        "2015-11-01 02:00:00",
        2,
        "EVT_3",
        reason="comp1_failure",
        active_operation=op1,
    )
    assert mgr.get("M1").state == MachineState.FAILED
    with pytest.raises(RuntimeError, match="current state is FAILED"):
        mgr.start_operation("M1", op2, "2015-11-01 02:00:00", 2, "EVT_4")

    mgr.start_repair("M1", "2015-11-01 02:00:00", 2, "EVT_5")
    mgr.complete_repair("M1", "2015-11-01 05:00:00", 5, "EVT_6")
    assert mgr.get("M1").state == MachineState.IDLE

    # History preserved in exact transition order
    transitions = [
        (t.from_state, t.to_state) for t in mgr.get("M1").state_history
    ]
    assert transitions == [
        (MachineState.IDLE, MachineState.PROCESSING),
        (MachineState.PROCESSING, MachineState.FAILED),
        (MachineState.FAILED, MachineState.REPAIR),
        (MachineState.REPAIR, MachineState.IDLE),
    ]


def test_recommendations_do_not_stop_machine_and_planned_vs_unexpected_downtime_stay_separate() -> None:
    cfg = _make_three_stage_config(repair_hours=3.0)
    job = JobSpec(
        job_id="J1",
        product_id="P1",
        operations=[
            OperationSpec(
                operation_id="J1_OP1",
                job_id="J1",
                stage_id="S1",
                operation_type="OP1",
                sequence_index=0,
                duration_hours=4.0,
                eligible_machines=["M1"],
            )
        ],
    )
    schedule = SimulatorScheduleInput(
        schedule_id="SCH_1",
        jobs=[job],
        assignments=[
            PlannedOperationAssignment(
                job_id="J1",
                operation_id="J1_OP1",
                assigned_machine_id="M1",
                planned_start_time="2015-11-01 00:00:00",
                planned_end_time="2015-11-01 04:00:00",
            )
        ],
    )

    # Recommendation only -> M1 must NOT stop
    sim_rec_only = ProductionSimulator(cfg)
    res_rec = sim_rec_only.run(
        schedule,
        scenario_id="REC_ONLY",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
        maintenance_recommendations=[
            MaintenanceRecommendation(
                recommendation_id="REC_1",
                machine_id="M1",
                recommended_at="2015-11-01 01:00:00",
                recommended_duration_hours=2.0,
                policy_reference="threshold_0.5",
            )
        ],
    )
    m1_rec = next(m for m in res_rec.machines if m.machine_id == "M1")
    assert m1_rec.planned_maintenance_downtime_hours == 0.0
    assert m1_rec.unexpected_failure_downtime_hours == 0.0
    assert res_rec.jobs[0].completion_timestamp == "2015-11-01 04:00:00"
    assert res_rec.maintenance_records[0]["status"] == MaintenanceStatus.RECOMMENDED.value

    # Scheduled maintenance (2h) + historical failure (3h) -> tracked separately
    sched_with_maint = SimulatorScheduleInput(
        schedule_id="SCH_2",
        jobs=[job],
        assignments=[
            PlannedOperationAssignment(
                job_id="J1",
                operation_id="J1_OP1",
                assigned_machine_id="M1",
                planned_start_time="2015-11-01 02:00:00",
                planned_end_time="2015-11-01 06:00:00",
            )
        ],
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_1",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
                duration_hours=2.0,
            )
        ],
    )
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_M1_1",
                machine_id="M1",
                timestamp="2015-11-01 04:00:00",
                failed_components=["comp2"],
            )
        ]
    )
    sim_both = ProductionSimulator(cfg, failure_repository=fail_repo)
    res_both = sim_both.run(
        sched_with_maint,
        scenario_id="MAINT_AND_FAIL",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
    )
    m1_both = next(m for m in res_both.machines if m.machine_id == "M1")
    assert m1_both.planned_maintenance_downtime_hours == 2.0
    assert m1_both.unexpected_failure_downtime_hours == 3.0
    assert m1_both.downtime_hours == 5.0
    assert res_both.metrics.planned_maintenance_downtime_hours == 2.0
    assert res_both.metrics.unexpected_failure_downtime_hours == 3.0
    assert res_both.maintenance_records[0]["status"] == MaintenanceStatus.EXECUTED.value
    assert (
        res_both.maintenance_records[0]["historical_replay_note"]
        == HISTORICAL_REPLAY_LIMITATION_NOTE
    )
    # Historical failure at 04:00 was NOT suppressed by maintenance at 00:00-02:00
    assert any(
        e.event_type == EventType.MACHINE_FAILURE for e in res_both.events
    )


def test_restart_policy_resume_vs_restart() -> None:
    job = JobSpec(
        job_id="J1",
        product_id="P1",
        operations=[
            OperationSpec(
                operation_id="J1_OP1",
                job_id="J1",
                stage_id="S1",
                operation_type="OP1",
                sequence_index=0,
                duration_hours=5.0,
                eligible_machines=["M1"],
            )
        ],
    )
    sched = SimulatorScheduleInput(
        schedule_id="SCH_RESTART",
        jobs=[job],
        assignments=[
            PlannedOperationAssignment(
                job_id="J1",
                operation_id="J1_OP1",
                assigned_machine_id="M1",
                planned_start_time="2015-11-01 00:00:00",
                planned_end_time="2015-11-01 05:00:00",
            )
        ],
    )
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_1",
                machine_id="M1",
                timestamp="2015-11-01 02:00:00",
                failed_components=["comp1"],
            )
        ]
    )

    # RESUME_REMAINING: 2h done before failure, 2h repair -> finishes at 04:00 + 3h = 07:00
    res_resume = ProductionSimulator(
        _make_three_stage_config(
            restart_policy=RestartPolicy.RESUME_REMAINING, repair_hours=2.0
        ),
        failure_repository=fail_repo,
    ).run(
        sched,
        scenario_id="RESUME",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
    )
    assert res_resume.jobs[0].completion_timestamp == "2015-11-01 07:00:00"

    # RESTART_OPERATION: 2h lost, 2h repair -> restarts full 5h at 04:00 -> finishes 09:00
    res_restart = ProductionSimulator(
        _make_three_stage_config(
            restart_policy=RestartPolicy.RESTART_OPERATION, repair_hours=2.0
        ),
        failure_repository=fail_repo,
    ).run(
        sched,
        scenario_id="RESTART",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
    )
    assert res_restart.jobs[0].completion_timestamp == "2015-11-01 09:00:00"
