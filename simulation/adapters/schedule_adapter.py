"""Isolated scheduling integration boundary and temporary adapter (Section 10).

Shree is independently implementing the Production Impact Analysis and
Scheduling Optimization module (``ScheduleResult``). Because her final schema
is pending, the simulator NEVER imports or depends on Shree's future types.
Instead, it consumes ``SimulatorScheduleInput`` via a ``ScheduleAdapter``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, model_validator

from simulation.maintenance.handler import ScheduledMaintenanceWindow
from simulation.models.production import JobSpec, OperationSpec, ProductionConfig
from simulation.time_utils import add_hours, format_timestamp, parse_timestamp


class PlannedOperationAssignment(BaseModel):
    """Simulator-internal planned execution assignment for one operation."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(..., min_length=1)
    operation_id: str = Field(..., min_length=1)
    assigned_machine_id: str = Field(..., min_length=1)
    planned_start_time: str = Field(..., min_length=1)
    planned_end_time: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def _validate_times(self) -> "PlannedOperationAssignment":
        start_dt = parse_timestamp(self.planned_start_time)
        end_dt = parse_timestamp(self.planned_end_time)
        if end_dt <= start_dt:
            raise ValueError(
                f"Assignment for {self.operation_id!r} has planned_end_time "
                f"({self.planned_end_time}) <= planned_start_time ({self.planned_start_time})."
            )
        return self


class SimulatorScheduleInput(BaseModel):
    """Canonical schedule input consumed by ``ProductionSimulator``.

    Any future adapter for Shree's ``ScheduleResult`` must translate into this
    model so the simulation engine stays completely decoupled.
    """

    model_config = ConfigDict(extra="forbid")

    schedule_id: str = Field(..., min_length=1)
    jobs: List[JobSpec] = Field(default_factory=list)
    assignments: List[PlannedOperationAssignment] = Field(default_factory=list)
    scheduled_maintenances: List[ScheduledMaintenanceWindow] = Field(
        default_factory=list
    )
    source_adapter: str = Field(default="temporary_schedule_adapter")
    constraints_validated: bool = Field(default=True)
    metadata: Dict[str, Any] = Field(default_factory=dict)

    def validate_against_production(self, config: ProductionConfig) -> None:
        """Verify job routes, machine eligibility, precedence, and machine non-overlap."""
        op_map: Dict[str, OperationSpec] = {}
        for job in self.jobs:
            config.validate_job(job)
            for op in job.operations:
                if op.operation_id in op_map:
                    raise ValueError(f"Duplicate operation_id {op.operation_id!r} across jobs.")
                op_map[op.operation_id] = op

        assignment_map: Dict[str, PlannedOperationAssignment] = {}
        machine_intervals: Dict[str, List[Tuple[str, str, str]]] = {}

        for assign in self.assignments:
            if assign.operation_id in assignment_map:
                raise ValueError(
                    f"Duplicate schedule assignment for operation {assign.operation_id!r}."
                )
            if assign.operation_id not in op_map:
                raise ValueError(
                    f"Assignment references unknown operation_id {assign.operation_id!r}."
                )
            op = op_map[assign.operation_id]
            if assign.job_id != op.job_id:
                raise ValueError(
                    f"Assignment job_id mismatch for {assign.operation_id!r}: "
                    f"{assign.job_id!r} vs {op.job_id!r}."
                )
            if assign.assigned_machine_id not in op.eligible_machines:
                raise ValueError(
                    f"Machine {assign.assigned_machine_id!r} is not eligible for "
                    f"operation {assign.operation_id!r} (eligible: {op.eligible_machines})."
                )
            assignment_map[assign.operation_id] = assign
            machine_intervals.setdefault(assign.assigned_machine_id, []).append(
                (assign.planned_start_time, assign.planned_end_time, assign.operation_id)
            )

        missing_ops = sorted(set(op_map.keys()) - set(assignment_map.keys()))
        if missing_ops:
            raise ValueError(f"Schedule is missing assignments for operations: {missing_ops}")

        # Precedence check
        for op_id, op in op_map.items():
            op_start = parse_timestamp(assignment_map[op_id].planned_start_time)
            for pred_id in op.predecessor_operation_ids:
                pred_end = parse_timestamp(assignment_map[pred_id].planned_end_time)
                if op_start < pred_end:
                    raise ValueError(
                        f"Precedence violation: {op_id!r} starts at {op_start} "
                        f"before predecessor {pred_id!r} ends at {pred_end}."
                    )

        # Non-overlap check per machine (operations + scheduled maintenance windows)
        maint_by_machine: Dict[str, List[Tuple[str, str, str]]] = {}
        known_machines = {m.machine_id for m in config.machines}
        for mw in self.scheduled_maintenances:
            if mw.machine_id not in known_machines:
                raise ValueError(
                    f"Scheduled maintenance {mw.maintenance_id!r} references unknown machine {mw.machine_id!r}."
                )
            dur = (
                mw.duration_hours
                if mw.duration_hours is not None
                else config.default_maintenance_duration_hours
            )
            end_ts = format_timestamp(add_hours(mw.scheduled_start_time, dur))
            maint_by_machine.setdefault(mw.machine_id, []).append(
                (format_timestamp(mw.scheduled_start_time), end_ts, mw.maintenance_id)
            )

        for mid, intervals in machine_intervals.items():
            combined = list(intervals) + maint_by_machine.get(mid, [])
            combined.sort(key=lambda item: (parse_timestamp(item[0]), parse_timestamp(item[1])))
            for idx in range(1, len(combined)):
                prev_start, prev_end, prev_id = combined[idx - 1]
                cur_start, _cur_end, cur_id = combined[idx]
                if parse_timestamp(cur_start) < parse_timestamp(prev_end):
                    raise ValueError(
                        f"Machine {mid!r} overlap between {prev_id!r} (ends {prev_end}) "
                        f"and {cur_id!r} (starts {cur_start})."
                    )


class ScheduleAdapter(ABC):
    """Abstract adapter interface separating external schedulers from the simulator."""

    @abstractmethod
    def adapt(
        self,
        schedule_payload: Any,
        production_config: ProductionConfig,
        *,
        start_time: Optional[str] = None,
    ) -> SimulatorScheduleInput:
        """Convert an external schedule object into ``SimulatorScheduleInput``."""


class TemporarySchedulePayload(BaseModel):
    """Temporary development payload used before Shree's ``ScheduleResult`` exists."""

    model_config = ConfigDict(extra="forbid")

    schedule_id: str = Field(default="TEMP_SCHED_01", min_length=1)
    jobs: List[JobSpec] = Field(default_factory=list)
    assignments: Optional[List[PlannedOperationAssignment]] = Field(
        default=None,
        description="Explicit operation assignments, or None to auto-build a feasible baseline schedule.",
    )
    scheduled_maintenances: List[ScheduledMaintenanceWindow] = Field(
        default_factory=list
    )
    preferred_machines: Dict[str, str] = Field(
        default_factory=dict,
        description="Optional operation_id -> machine_id preferences when auto-building.",
    )


class TemporaryScheduleAdapter(ScheduleAdapter):
    """Temporary schedule adapter for independent simulator development and testing.

    Supports either:
    1. Adapting explicit ``TemporarySchedulePayload`` (or equivalent dict) assignments.
    2. Deterministically constructing a feasible baseline schedule respecting
       eligibility, operation precedence, machine non-overlap, and maintenance windows.
    """

    def adapt(
        self,
        schedule_payload: TemporarySchedulePayload | Dict[str, Any],
        production_config: ProductionConfig,
        *,
        start_time: Optional[str] = None,
    ) -> SimulatorScheduleInput:
        payload = (
            schedule_payload
            if isinstance(schedule_payload, TemporarySchedulePayload)
            else TemporarySchedulePayload.model_validate(schedule_payload)
        )

        for job in payload.jobs:
            production_config.validate_job(job)

        if payload.assignments is not None:
            schedule_input = SimulatorScheduleInput(
                schedule_id=payload.schedule_id,
                jobs=payload.jobs,
                assignments=payload.assignments,
                scheduled_maintenances=payload.scheduled_maintenances,
                source_adapter="temporary_schedule_adapter",
                metadata={"mode": "explicit_assignments"},
            )
            schedule_input.validate_against_production(production_config)
            return schedule_input

        if start_time is None:
            raise ValueError(
                "start_time must be provided when TemporarySchedulePayload.assignments is None."
            )

        generated = self._build_feasible_baseline_assignments(
            jobs=payload.jobs,
            scheduled_maintenances=payload.scheduled_maintenances,
            preferred_machines=payload.preferred_machines,
            start_time=start_time,
            default_maintenance_duration_hours=production_config.default_maintenance_duration_hours,
        )
        schedule_input = SimulatorScheduleInput(
            schedule_id=payload.schedule_id,
            jobs=payload.jobs,
            assignments=generated,
            scheduled_maintenances=payload.scheduled_maintenances,
            source_adapter="temporary_schedule_adapter",
            metadata={"mode": "auto_feasible_baseline"},
        )
        schedule_input.validate_against_production(production_config)
        return schedule_input

    def _build_feasible_baseline_assignments(
        self,
        jobs: List[JobSpec],
        scheduled_maintenances: List[ScheduledMaintenanceWindow],
        preferred_machines: Dict[str, str],
        start_time: str,
        default_maintenance_duration_hours: float = 2.0,
    ) -> List[PlannedOperationAssignment]:
        """Greedy list-scheduling respecting precedence, eligibility, and maintenance."""
        base_dt = parse_timestamp(start_time)
        # Track busy intervals per machine as sorted (start_dt, end_dt)
        busy: Dict[str, List[Tuple[Any, Any]]] = {}
        for mw in scheduled_maintenances:
            m_start = parse_timestamp(mw.scheduled_start_time)
            dur = (
                mw.duration_hours
                if mw.duration_hours is not None
                else default_maintenance_duration_hours
            )
            m_end = add_hours(m_start, dur)
            busy.setdefault(mw.machine_id, []).append((m_start, m_end))
        for mid in busy:
            busy[mid].sort()

        def find_earliest_slot(machine_id: str, earliest_dt: Any, duration_h: float) -> Tuple[Any, Any]:
            candidate_start = earliest_dt
            for b_start, b_end in busy.get(machine_id, []):
                candidate_end = add_hours(candidate_start, duration_h)
                if candidate_end <= b_start:
                    break
                if candidate_start < b_end:
                    candidate_start = b_end
            candidate_end = add_hours(candidate_start, duration_h)
            busy.setdefault(machine_id, []).append((candidate_start, candidate_end))
            busy[machine_id].sort()
            return candidate_start, candidate_end

        def peek_earliest_start(machine_id: str, earliest_dt: Any, duration_h: float) -> Any:
            candidate_start = earliest_dt
            for b_start, b_end in busy.get(machine_id, []):
                candidate_end = add_hours(candidate_start, duration_h)
                if candidate_end <= b_start:
                    break
                if candidate_start < b_end:
                    candidate_start = b_end
            return candidate_start

        op_end_times: Dict[str, Any] = {}
        assignments: List[PlannedOperationAssignment] = []

        # Schedule operation-by-operation in topological order across jobs
        for job in jobs:
            release_dt = (
                parse_timestamp(job.release_time) if job.release_time else base_dt
            )
            for op in job.operations:
                earliest = max(base_dt, release_dt)
                for pred_id in op.predecessor_operation_ids:
                    if pred_id in op_end_times and op_end_times[pred_id] > earliest:
                        earliest = op_end_times[pred_id]

                pref = preferred_machines.get(op.operation_id)
                if pref and pref in op.eligible_machines:
                    chosen_machine = pref
                else:
                    chosen_machine = min(
                        op.eligible_machines,
                        key=lambda mid: (
                            peek_earliest_start(mid, earliest, op.duration_hours),
                            mid,
                        ),
                    )

                s_dt, e_dt = find_earliest_slot(chosen_machine, earliest, op.duration_hours)
                op_end_times[op.operation_id] = e_dt
                assignments.append(
                    PlannedOperationAssignment(
                        job_id=job.job_id,
                        operation_id=op.operation_id,
                        assigned_machine_id=chosen_machine,
                        planned_start_time=format_timestamp(s_dt),
                        planned_end_time=format_timestamp(e_dt),
                    )
                )

        return assignments
