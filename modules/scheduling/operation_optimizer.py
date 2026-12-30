
import math
from datetime import datetime, timedelta
from typing import Any


TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"

PRIORITY_RANK = {
    "urgent": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def _read(obj: Any, field: str, default=None):
    """Read a field from either a dictionary or a model."""
    if isinstance(obj, dict):
        return obj.get(field, default)

    return getattr(obj, field, default)


def _parse_time(value: str | datetime, field: str) -> datetime:
    """Parse a timezone-naive simulation timestamp."""
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.strptime(value, TIMESTAMP_FORMAT)
        except ValueError as exc:
            raise ValueError(
                f"{field} must use YYYY-MM-DD HH:MM:SS."
            ) from exc
    else:
        raise TypeError(
            f"{field} must be a datetime or timestamp string."
        )

    if parsed.tzinfo is not None:
        raise ValueError(f"{field} must be timezone-naive.")

    return parsed.replace(microsecond=0)


def _validate_duration(value, field):
    """Validate a positive finite duration."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
    ):
        raise TypeError(f"{field} must be numeric.")

    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"{field} must be a positive finite number."
        )


def _validate_inputs(jobs, machines, priorities):
    """Validate machine, job, operation and dependency references."""

    if not jobs:
        raise ValueError("At least one production job is required.")

    if not machines:
        raise ValueError("At least one machine is required.")

    machine_map = {}

    for machine in machines:
        machine_id = _read(machine, "machine_id")

        if not isinstance(machine_id, str) or not machine_id.strip():
            raise ValueError("Every machine must have a valid machine_id.")

        if machine_id in machine_map:
            raise ValueError(f"Duplicate machine ID: {machine_id}")

        machine_map[machine_id] = machine

    job_map = {}
    operations = {}

    for job in jobs:
        job_id = _read(job, "job_id")

        if not isinstance(job_id, str) or not job_id.strip():
            raise ValueError("Every job must have a valid job_id.")

        if job_id in job_map:
            raise ValueError(f"Duplicate job ID: {job_id}")

        job_map[job_id] = job
        job_operations = _read(job, "operations", [])

        if not job_operations:
            raise ValueError(f"Job {job_id} has no operations.")

        for operation in job_operations:
            operation_id = _read(operation, "operation_id")

            if (
                not isinstance(operation_id, str)
                or not operation_id.strip()
            ):
                raise ValueError(
                    f"Job {job_id} contains an invalid operation ID."
                )

            if operation_id in operations:
                raise ValueError(
                    f"Duplicate operation ID: {operation_id}"
                )

            if _read(operation, "job_id") != job_id:
                raise ValueError(
                    f"Operation {operation_id} has an incorrect job_id."
                )

            duration = _read(operation, "duration_hours")
            _validate_duration(
                duration,
                f"Operation {operation_id} duration",
            )

            operation_type = _read(operation, "operation_type")

            if not isinstance(operation_type, str) or not operation_type:
                raise ValueError(
                    f"Operation {operation_id} has an invalid operation_type."
                )

            eligible = _read(operation, "eligible_machines", [])

            if not eligible:
                raise ValueError(
                    f"Operation {operation_id} has no eligible machines."
                )

            if len(eligible) != len(set(eligible)):
                raise ValueError(
                    f"Operation {operation_id} has duplicate eligible machines."
                )

            unknown = set(eligible) - set(machine_map)

            if unknown:
                raise ValueError(
                    f"Operation {operation_id} references unknown machines: "
                    f"{sorted(unknown)}"
                )

            operation_stage = _read(operation, "stage_id")

            for machine_id in eligible:
                machine = machine_map[machine_id]
                capable = _read(machine, "capable_operations", [])
                machine_stage = _read(machine, "stage_id")

                if operation_type not in capable:
                    raise ValueError(
                        f"Machine {machine_id} does not support "
                        f"operation type {operation_type}."
                    )

                if (
                    operation_stage is not None
                    or machine_stage is not None
                ):
                    if (
                        operation_stage is None
                        or machine_stage is None
                        or operation_stage != machine_stage
                    ):
                        raise ValueError(
                            f"Operation {operation_id} and machine "
                            f"{machine_id} belong to different stages."
                        )

            operations[operation_id] = operation

    # Validate dependencies.
    for operation_id, operation in operations.items():
        predecessors = _read(
            operation, "predecessor_operation_ids", []
        )

        for predecessor in predecessors:
            if predecessor not in operations:
                raise ValueError(
                    f"Operation {operation_id} references unknown "
                    f"predecessor {predecessor}."
                )

            predecessor_job_id = _read(
                operations[predecessor], "job_id"
            )

            if predecessor_job_id != _read(operation, "job_id"):
                raise ValueError(
                    f"Operation {operation_id} cannot depend on an "
                    f"operation from another job."
                )

            if predecessor == operation_id:
                raise ValueError(
                    f"Operation {operation_id} cannot depend on itself."
                )

    # Validate priorities.
    for job_id, priority in (priorities or {}).items():
        if job_id not in job_map:
            raise ValueError(
                f"Priority supplied for unknown job: {job_id}"
            )

        if not isinstance(priority, str):
            raise TypeError("Job priorities must be strings.")

        if priority.lower() not in PRIORITY_RANK:
            raise ValueError(f"Invalid priority: {priority}")

    return machine_map, job_map, operations


def _validate_maintenance(windows, machine_map):
    """Validate approved maintenance windows."""

    validated = []

    for window in windows or []:
        machine_id = _read(window, "machine_id")

        if machine_id not in machine_map:
            raise ValueError(
                f"Maintenance references unknown machine: {machine_id}"
            )

        start = _parse_time(
            _read(window, "scheduled_start_time"),
            "scheduled_start_time",
        )

        duration = _read(window, "duration_hours")
        _validate_duration(duration, "Maintenance duration")

        end = start + timedelta(hours=duration)

        validated.append((machine_id, start, end))

    validated.sort(key=lambda item: (item[0], item[1]))

    for previous, current in zip(validated, validated[1:]):
        if previous[0] == current[0] and current[1] < previous[2]:
            raise ValueError(
                f"Overlapping maintenance windows on machine {current[0]}."
            )

    return validated


def _find_earliest_slot(
    machine_id,
    earliest_start,
    duration,
    machine_available,
    maintenance_windows,
):
    """Find the earliest non-overlapping machine slot."""

    candidate = max(
        earliest_start,
        machine_available[machine_id],
    )

    relevant_windows = [
        (start, end)
        for mid, start, end in maintenance_windows
        if mid == machine_id
    ]

    for start, end in relevant_windows:
        operation_end = candidate + timedelta(hours=duration)

        if operation_end <= start:
            break

        if candidate < end and operation_end > start:
            candidate = end

    return candidate


def optimize_operations(
    jobs,
    machines,
    *,
    start_time,
    priorities=None,
    maintenance_windows=None,
):
    """
    Schedule every production operation using hybrid ranking.

    Ranking:
    1. Job priority.
    2. Earliest job deadline.
    3. Earliest feasible completion.
    4. Machine ID for deterministic tie-breaking.

    Returns simulator-compatible assignment dictionaries.
    """

    simulation_start = _parse_time(start_time, "start_time")

    machine_map, job_map, operations = _validate_inputs(
        jobs,
        machines,
        priorities or {},
    )

    maintenance = _validate_maintenance(
        maintenance_windows,
        machine_map,
    )

    priorities = {
        job_id: priority.lower()
        for job_id, priority in (priorities or {}).items()
    }

    machine_available = {
        machine_id: simulation_start
        for machine_id in machine_map
    }

    release_times = {}

    for job_id, job in job_map.items():
        release = _read(job, "release_time")

        release_times[job_id] = (
            _parse_time(release, f"{job_id}.release_time")
            if release
            else simulation_start
        )

    due_times = {}

    for job_id, job in job_map.items():
        due = _read(job, "due_time")

        due_times[job_id] = (
            _parse_time(due, f"{job_id}.due_time")
            if due
            else datetime.max
        )

    completed = {}
    remaining = set(operations)
    assignments = []

    while remaining:
        ready = []

        for operation_id in remaining:
            operation = operations[operation_id]

            predecessors = _read(
                operation, "predecessor_operation_ids", []
            )

            if all(item in completed for item in predecessors):
                job_id = _read(operation, "job_id")

                earliest_start = max(
                    release_times[job_id],
                    max(
                        (
                            completed[item]
                            for item in predecessors
                        ),
                        default=simulation_start,
                    ),
                )

                ready.append(
                    (
                        PRIORITY_RANK[
                            priorities.get(job_id, "medium")
                        ],
                        due_times[job_id],
                        operation_id,
                        earliest_start,
                    )
                )

        if not ready:
            raise ValueError(
                "Unresolved operation dependencies or dependency cycle."
            )

        candidates = []

        for (
            priority_rank,
            due_time,
            operation_id,
            earliest_start,
        ) in ready:
            operation = operations[operation_id]
            duration = float(_read(operation, "duration_hours"))

            for machine_id in _read(
                operation, "eligible_machines"
            ):
                slot = _find_earliest_slot(
                    machine_id,
                    earliest_start,
                    duration,
                    machine_available,
                    maintenance,
                )

                completion = slot + timedelta(hours=duration)

                candidates.append(
                    (
                        priority_rank,
                        due_time,
                        completion,
                        machine_id,
                        operation_id,
                        slot,
                    )
                )

        if not candidates:
            raise ValueError(
                "No compatible machine can schedule the remaining operations."
            )

        candidates.sort(
            key=lambda item: (
                item[0],
                item[1],
                item[2],
                item[3],
                item[4],
            )
        )

        (
            _,
            _,
            completion,
            machine_id,
            operation_id,
            slot,
        ) = candidates[0]

        operation = operations[operation_id]
        job_id = _read(operation, "job_id")

        assignments.append(
            {
                "job_id": job_id,
                "operation_id": operation_id,
                "assigned_machine_id": machine_id,
                "planned_start_time": slot.strftime(TIMESTAMP_FORMAT),
                "planned_end_time": completion.strftime(TIMESTAMP_FORMAT),
            }
        )

        machine_available[machine_id] = completion
        completed[operation_id] = completion
        remaining.remove(operation_id)

    return assignments
