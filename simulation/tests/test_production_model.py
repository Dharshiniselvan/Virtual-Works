"""Tests for configurable Production Model validation and job routing."""

import pytest
from pydantic import ValidationError

from simulation.models import (
    BufferConfig,
    JobSpec,
    MachineConfig,
    OperationSpec,
    ProductionConfig,
    StageConfig,
)
from simulation.scenario import build_sequential_jobs, build_three_stage_azure_config


def test_three_configurable_stages_creation() -> None:
    config = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3", "M4", "M5", "M6"),
        stage_names=("Cutting", "Welding", "Coating"),
        buffer_capacity=5,
        repair_duration_hours=6.0,
        maintenance_duration_hours=2.5,
    )
    assert len(config.stages) == 3
    assert [s.name for s in config.stages] == ["Cutting", "Welding", "Coating"]
    assert config.ordered_stage_ids() == ["STAGE_1", "STAGE_2", "STAGE_3"]
    assert len(config.machines) == 6
    assert config.repair_policy.default_repair_duration_hours == 6.0
    assert config.default_maintenance_duration_hours == 2.5

    jobs = build_sequential_jobs(config, job_count=2)
    assert len(jobs) == 2
    for job in jobs:
        config.validate_job(job)
        assert [op.stage_id for op in job.operations] == [
            "STAGE_1",
            "STAGE_2",
            "STAGE_3",
        ]


def test_rejects_invalid_machine_assignment_and_stage_mismatch() -> None:
    config = ProductionConfig(
        stages=[
            StageConfig(stage_id="S1", name="Stage A", sequence_order=1),
            StageConfig(stage_id="S2", name="Stage B", sequence_order=2),
            StageConfig(stage_id="S3", name="Stage C", sequence_order=3),
        ],
        machines=[
            MachineConfig(machine_id="M1", stage_id="S1", capable_operations=["DRILL"]),
            MachineConfig(machine_id="M2", stage_id="S2", capable_operations=["MILL"]),
            MachineConfig(machine_id="M3", stage_id="S3", capable_operations=["INSPECT"]),
        ],
    )

    # M2 belongs to S2 and only supports MILL, not DRILL on S1
    bad_stage_job = JobSpec(
        job_id="J_BAD_STAGE",
        product_id="P1",
        operations=[
            OperationSpec(
                operation_id="OP1",
                job_id="J_BAD_STAGE",
                stage_id="S1",
                operation_type="DRILL",
                sequence_index=0,
                duration_hours=2.0,
                eligible_machines=["M2"],
            )
        ],
    )
    with pytest.raises(ValueError, match="belongs to stage"):
        config.validate_job(bad_stage_job)

    # M1 belongs to S1 but does not support POLISH
    bad_op_job = JobSpec(
        job_id="J_BAD_OP",
        product_id="P1",
        operations=[
            OperationSpec(
                operation_id="OP1",
                job_id="J_BAD_OP",
                stage_id="S1",
                operation_type="POLISH",
                sequence_index=0,
                duration_hours=2.0,
                eligible_machines=["M1"],
            )
        ],
    )
    with pytest.raises(ValueError, match="does not support operation_type"):
        config.validate_job(bad_op_job)


def test_rejects_invalid_buffer_and_predecessor_order() -> None:
    with pytest.raises(ValidationError, match="exceeds capacity"):
        BufferConfig(
            buffer_id="B1",
            from_stage_id="S1",
            to_stage_id="S2",
            capacity=2,
            initial_quantity=3,
        )

    with pytest.raises(ValidationError, match="not an earlier operation"):
        JobSpec(
            job_id="J_CYCLE",
            product_id="P1",
            operations=[
                OperationSpec(
                    operation_id="OP1",
                    job_id="J_CYCLE",
                    stage_id="S1",
                    operation_type="CUT",
                    sequence_index=0,
                    duration_hours=2.0,
                    eligible_machines=["M1"],
                    predecessor_operation_ids=["OP2"],
                ),
                OperationSpec(
                    operation_id="OP2",
                    job_id="J_CYCLE",
                    stage_id="S2",
                    operation_type="WELD",
                    sequence_index=1,
                    duration_hours=2.0,
                    eligible_machines=["M2"],
                ),
            ],
        )
