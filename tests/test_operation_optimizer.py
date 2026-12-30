
import pytest

from modules.scheduling.operation_optimizer import optimize_operations


START = "2026-12-29 08:00:00"


def make_machine(machine_id="M1", capable=("FORM",), stage_id=None):
    return {
        "machine_id": machine_id,
        "capable_operations": list(capable),
        "stage_id": stage_id,
    }


def make_operation(
    operation_id,
    job_id,
    duration=2,
    operation_type="FORM",
    eligible=("M1",),
    predecessors=(),
    stage_id=None,
):
    return {
        "operation_id": operation_id,
        "job_id": job_id,
        "operation_type": operation_type,
        "duration_hours": duration,
        "eligible_machines": list(eligible),
        "predecessor_operation_ids": list(predecessors),
        "stage_id": stage_id,
    }


def make_job(job_id, *operations, due_time=None, release_time=None):
    job = {
        "job_id": job_id,
        "operations": list(operations),
    }

    if due_time is not None:
        job["due_time"] = due_time

    if release_time is not None:
        job["release_time"] = release_time

    return job


def test_operation_precedence_and_sequencing():
    machines = [
        make_machine("M1", ["CUT"]),
        make_machine("M2", ["ASSEMBLY"]),
    ]

    jobs = [
        make_job(
            "JOB_001",
            make_operation("OP_1", "JOB_001", 3, "CUT", ["M1"]),
            make_operation(
                "OP_2",
                "JOB_001",
                2,
                "ASSEMBLY",
                ["M2"],
                ["OP_1"],
            ),
        )
    ]

    result = optimize_operations(jobs, machines, start_time=START)

    assert len(result) == 2
    assert result[0]["operation_id"] == "OP_1"
    assert result[0]["planned_start_time"] == START
    assert result[0]["planned_end_time"] == "2026-12-29 11:00:00"
    assert result[1]["operation_id"] == "OP_2"
    assert result[1]["planned_start_time"] == "2026-12-29 11:00:00"
    assert result[1]["planned_end_time"] == "2026-12-29 13:00:00"


def test_maintenance_window_is_respected():
    machines = [make_machine()]

    jobs = [
        make_job("JOB_001", make_operation("OP_A", "JOB_001")),
        make_job("JOB_002", make_operation("OP_B", "JOB_002")),
    ]

    maintenance = [{
        "machine_id": "M1",
        "scheduled_start_time": "2026-12-29 09:00:00",
        "duration_hours": 1,
    }]

    result = optimize_operations(
        jobs,
        machines,
        start_time=START,
        maintenance_windows=maintenance,
    )

    assert result[0]["planned_start_time"] == "2026-12-29 10:00:00"
    assert result[0]["planned_end_time"] == "2026-12-29 12:00:00"
    assert result[1]["planned_start_time"] == "2026-12-29 12:00:00"
    assert result[1]["planned_end_time"] == "2026-12-29 14:00:00"


def test_machine_capacity_prevents_overlap():
    machines = [make_machine()]

    jobs = [
        make_job("JOB_001", make_operation("OP_A", "JOB_001", 2)),
        make_job("JOB_002", make_operation("OP_B", "JOB_002", 2)),
    ]

    result = optimize_operations(jobs, machines, start_time=START)

    assert result[0]["planned_end_time"] <= result[1]["planned_start_time"]


def test_hybrid_priority_and_deadline_ranking():
    machines = [make_machine()]

    jobs = [
        make_job(
            "JOB_LOW",
            make_operation("OP_LOW", "JOB_LOW", 1),
            due_time="2026-12-30 18:00:00",
        ),
        make_job(
            "JOB_URGENT_LATE",
            make_operation("OP_URGENT_LATE", "JOB_URGENT_LATE", 1),
            due_time="2026-12-30 16:00:00",
        ),
        make_job(
            "JOB_URGENT_EARLY",
            make_operation("OP_URGENT_EARLY", "JOB_URGENT_EARLY", 1),
            due_time="2026-12-30 12:00:00",
        ),
    ]

    result = optimize_operations(
        jobs,
        machines,
        start_time=START,
        priorities={
            "JOB_LOW": "low",
            "JOB_URGENT_LATE": "urgent",
            "JOB_URGENT_EARLY": "urgent",
        },
    )

    assert [item["job_id"] for item in result] == [
        "JOB_URGENT_EARLY",
        "JOB_URGENT_LATE",
        "JOB_LOW",
    ]


def test_cross_job_dependency_is_rejected():
    machines = [make_machine()]

    jobs = [
        make_job(
            "JOB_001",
            make_operation("OP_A", "JOB_001"),
        ),
        make_job(
            "JOB_002",
            make_operation(
                "OP_B",
                "JOB_002",
                predecessors=["OP_A"],
            ),
        ),
    ]

    with pytest.raises(ValueError, match="another job"):
        optimize_operations(jobs, machines, start_time=START)


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), -1])
def test_invalid_operation_duration_is_rejected(duration):
    machines = [make_machine()]

    jobs = [
        make_job(
            "JOB_001",
            make_operation("OP_A", "JOB_001", duration=duration),
        )
    ]

    with pytest.raises(ValueError, match="positive finite"):
        optimize_operations(jobs, machines, start_time=START)


@pytest.mark.parametrize("duration", [float("nan"), float("inf"), -1])
def test_invalid_maintenance_duration_is_rejected(duration):
    machines = [make_machine()]

    jobs = [
        make_job("JOB_001", make_operation("OP_A", "JOB_001"))
    ]

    maintenance = [{
        "machine_id": "M1",
        "scheduled_start_time": "2026-12-29 09:00:00",
        "duration_hours": duration,
    }]

    with pytest.raises(ValueError, match="positive finite"):
        optimize_operations(
            jobs,
            machines,
            start_time=START,
            maintenance_windows=maintenance,
        )


def test_unsupported_machine_operation_is_rejected():
    machines = [make_machine("M1", [])]

    jobs = [
        make_job("JOB_001", make_operation("OP_A", "JOB_001"))
    ]

    with pytest.raises(ValueError, match="does not support"):
        optimize_operations(jobs, machines, start_time=START)


def test_operation_and_machine_stage_must_match():
    machines = [
        make_machine("M1", ["FORM"], stage_id="STAGE_1")
    ]

    jobs = [
        make_job(
            "JOB_001",
            make_operation(
                "OP_A",
                "JOB_001",
                stage_id="STAGE_2",
            ),
        )
    ]

    with pytest.raises(ValueError, match="different stages"):
        optimize_operations(jobs, machines, start_time=START)
