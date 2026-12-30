"""Machine state management enforcing KAIROS operational rules (Section 5)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from simulation.models.production import MachineConfig, ProductionConfig, RestartPolicy
from simulation.models.results import MachineOutput
from simulation.models.state import (
    MachineState,
    MachineStateTransition,
    OperationRuntime,
    OperationStatus,
)
from simulation.time_utils import format_timestamp, hours_between


@dataclass
class MachineRuntime:
    """Internal mutable state tracker for a single machine."""

    config: MachineConfig
    state: MachineState = MachineState.IDLE
    last_state_change_time: str = ""
    active_job_id: Optional[str] = None
    active_operation_id: Optional[str] = None
    interrupted_job_id: Optional[str] = None
    interrupted_operation_id: Optional[str] = None
    processing_time_hours: float = 0.0
    idle_time_hours: float = 0.0
    planned_maintenance_downtime_hours: float = 0.0
    unexpected_failure_downtime_hours: float = 0.0
    state_history: List[MachineStateTransition] = field(default_factory=list)


class MachineManager:
    """Manages machine states, capacity constraints, and state-transition history."""

    def __init__(self, config: ProductionConfig, start_time: str) -> None:
        self._config = config
        self._start_time = format_timestamp(start_time)
        self._machines: Dict[str, MachineRuntime] = {
            m.machine_id: MachineRuntime(
                config=m,
                state=MachineState.IDLE,
                last_state_change_time=self._start_time,
            )
            for m in config.machines
        }

    def get(self, machine_id: str) -> MachineRuntime:
        if machine_id not in self._machines:
            raise KeyError(f"Unknown machine_id: {machine_id!r}")
        return self._machines[machine_id]

    def all_machines(self) -> List[MachineRuntime]:
        return list(self._machines.values())

    def is_available(self, machine_id: str) -> bool:
        runtime = self.get(machine_id)
        return runtime.state == MachineState.IDLE and runtime.active_operation_id is None

    def _accumulate_duration(self, runtime: MachineRuntime, until_time: str) -> None:
        elapsed = hours_between(runtime.last_state_change_time, until_time)
        if elapsed < 0:
            raise ValueError(
                f"Cannot transition machine {runtime.config.machine_id!r} backwards in time "
                f"from {runtime.last_state_change_time} to {until_time}."
            )
        if elapsed == 0:
            return

        if runtime.state == MachineState.IDLE:
            runtime.idle_time_hours += elapsed
        elif runtime.state == MachineState.PROCESSING:
            runtime.processing_time_hours += elapsed
        elif runtime.state == MachineState.MAINTENANCE:
            runtime.planned_maintenance_downtime_hours += elapsed
        elif runtime.state in (MachineState.FAILED, MachineState.REPAIR):
            runtime.unexpected_failure_downtime_hours += elapsed

    def transition(
        self,
        machine_id: str,
        to_state: MachineState,
        timestamp: str,
        time_step: int,
        reason: str,
        event_id: str,
        *,
        job_id: Optional[str] = None,
        operation_id: Optional[str] = None,
    ) -> MachineStateTransition:
        """Explicitly transition a machine state and record the transition history."""
        runtime = self.get(machine_id)
        ts = format_timestamp(timestamp)
        from_state = runtime.state

        if from_state == to_state:
            raise ValueError(
                f"Invalid no-op transition for machine {machine_id!r}: already in {to_state.value}."
            )

        self._accumulate_duration(runtime, ts)
        runtime.state = to_state
        runtime.last_state_change_time = ts

        record = MachineStateTransition(
            machine_id=machine_id,
            stage_id=runtime.config.stage_id,
            from_state=from_state,
            to_state=to_state,
            timestamp=ts,
            time_step=time_step,
            reason=reason,
            event_id=event_id,
            job_id=job_id,
            operation_id=operation_id,
        )
        runtime.state_history.append(record)
        return record

    def start_operation(
        self,
        machine_id: str,
        op_runtime: OperationRuntime,
        timestamp: str,
        time_step: int,
        event_id: str,
        *,
        reason: str = "operation_started",
    ) -> MachineStateTransition:
        """Assign and begin an operation on an IDLE machine."""
        runtime = self.get(machine_id)
        if runtime.state != MachineState.IDLE:
            raise RuntimeError(
                f"Machine {machine_id!r} cannot start operation {op_runtime.operation_id!r}: "
                f"current state is {runtime.state.value}."
            )
        if runtime.active_operation_id is not None:
            raise RuntimeError(
                f"Machine {machine_id!r} cannot process two jobs simultaneously "
                f"(active: {runtime.active_operation_id!r})."
            )
        if runtime.config.stage_id != op_runtime.stage_id:
            raise ValueError(
                f"Machine {machine_id!r} (stage {runtime.config.stage_id!r}) cannot execute "
                f"operation {op_runtime.operation_id!r} (stage {op_runtime.stage_id!r})."
            )
        if op_runtime.operation_type not in runtime.config.capable_operations:
            raise ValueError(
                f"Machine {machine_id!r} is not capable of operation type "
                f"{op_runtime.operation_type!r}."
            )

        ts = format_timestamp(timestamp)
        transition = self.transition(
            machine_id,
            MachineState.PROCESSING,
            ts,
            time_step,
            reason,
            event_id,
            job_id=op_runtime.job_id,
            operation_id=op_runtime.operation_id,
        )
        runtime.active_job_id = op_runtime.job_id
        runtime.active_operation_id = op_runtime.operation_id

        if op_runtime.actual_start_time is None:
            op_runtime.actual_start_time = ts
        op_runtime.assigned_machine_id = machine_id
        op_runtime.last_started_work_time = ts
        op_runtime.status = OperationStatus.PROCESSING
        return transition

    def complete_operation(
        self,
        machine_id: str,
        op_runtime: OperationRuntime,
        timestamp: str,
        time_step: int,
        event_id: str,
    ) -> MachineStateTransition:
        """Complete the currently active operation on a PROCESSING machine."""
        runtime = self.get(machine_id)
        if runtime.state != MachineState.PROCESSING:
            raise RuntimeError(
                f"Machine {machine_id!r} cannot complete operation in state {runtime.state.value}."
            )
        if runtime.active_operation_id != op_runtime.operation_id:
            raise RuntimeError(
                f"Machine {machine_id!r} active operation mismatch: "
                f"{runtime.active_operation_id!r} vs {op_runtime.operation_id!r}."
            )

        ts = format_timestamp(timestamp)
        if op_runtime.last_started_work_time is not None:
            worked = hours_between(op_runtime.last_started_work_time, ts)
            op_runtime.elapsed_work_hours += max(0.0, worked)
        op_runtime.remaining_work_hours = 0.0
        op_runtime.actual_end_time = ts
        op_runtime.last_started_work_time = None
        op_runtime.status = OperationStatus.COMPLETED

        runtime.active_job_id = None
        runtime.active_operation_id = None
        return self.transition(
            machine_id,
            MachineState.IDLE,
            ts,
            time_step,
            "operation_completed",
            event_id,
            job_id=op_runtime.job_id,
            operation_id=op_runtime.operation_id,
        )

    def fail_machine(
        self,
        machine_id: str,
        timestamp: str,
        time_step: int,
        event_id: str,
        reason: str,
        active_operation: Optional[OperationRuntime] = None,
    ) -> tuple[MachineStateTransition, float]:
        """Transition a machine to FAILED and interrupt any active operation.

        Returns:
            Tuple of ``(state_transition, lost_or_completed_work_hours)``.
        """
        runtime = self.get(machine_id)
        if runtime.state in (MachineState.FAILED, MachineState.REPAIR):
            raise RuntimeError(
                f"Machine {machine_id!r} is already in {runtime.state.value}."
            )

        ts = format_timestamp(timestamp)
        worked_before_failure = 0.0
        job_id = runtime.active_job_id
        op_id = runtime.active_operation_id

        if runtime.state == MachineState.PROCESSING and active_operation is not None:
            if active_operation.last_started_work_time is not None:
                worked_before_failure = max(
                    0.0, hours_between(active_operation.last_started_work_time, ts)
                )
            active_operation.interruption_count += 1
            active_operation.last_started_work_time = None
            active_operation.status = OperationStatus.INTERRUPTED

            if self._config.restart_policy == RestartPolicy.RESUME_REMAINING:
                active_operation.elapsed_work_hours += worked_before_failure
                active_operation.remaining_work_hours = max(
                    0.0,
                    active_operation.nominal_duration_hours
                    - active_operation.elapsed_work_hours,
                )
            else:
                # RESTART_OPERATION discards partial work on the interrupted attempt.
                active_operation.elapsed_work_hours = 0.0
                active_operation.remaining_work_hours = (
                    active_operation.nominal_duration_hours
                )

            runtime.interrupted_job_id = job_id
            runtime.interrupted_operation_id = op_id
            runtime.active_job_id = None
            runtime.active_operation_id = None

        transition = self.transition(
            machine_id,
            MachineState.FAILED,
            ts,
            time_step,
            reason,
            event_id,
            job_id=job_id,
            operation_id=op_id,
        )
        return transition, worked_before_failure

    def start_repair(
        self,
        machine_id: str,
        timestamp: str,
        time_step: int,
        event_id: str,
        reason: str = "repair_started",
    ) -> MachineStateTransition:
        runtime = self.get(machine_id)
        if runtime.state != MachineState.FAILED:
            raise RuntimeError(
                f"Cannot start repair on machine {machine_id!r} in state {runtime.state.value}."
            )
        return self.transition(
            machine_id, MachineState.REPAIR, timestamp, time_step, reason, event_id
        )

    def complete_repair(
        self,
        machine_id: str,
        timestamp: str,
        time_step: int,
        event_id: str,
        reason: str = "repair_completed",
    ) -> MachineStateTransition:
        runtime = self.get(machine_id)
        if runtime.state != MachineState.REPAIR:
            raise RuntimeError(
                f"Cannot complete repair on machine {machine_id!r} in state {runtime.state.value}."
            )
        return self.transition(
            machine_id, MachineState.IDLE, timestamp, time_step, reason, event_id
        )

    def start_maintenance(
        self,
        machine_id: str,
        timestamp: str,
        time_step: int,
        event_id: str,
        reason: str = "scheduled_maintenance_started",
    ) -> MachineStateTransition:
        runtime = self.get(machine_id)
        if runtime.state != MachineState.IDLE:
            raise RuntimeError(
                f"Cannot start planned maintenance on machine {machine_id!r} in state {runtime.state.value}."
            )
        return self.transition(
            machine_id, MachineState.MAINTENANCE, timestamp, time_step, reason, event_id
        )

    def complete_maintenance(
        self,
        machine_id: str,
        timestamp: str,
        time_step: int,
        event_id: str,
        reason: str = "scheduled_maintenance_completed",
    ) -> MachineStateTransition:
        runtime = self.get(machine_id)
        if runtime.state != MachineState.MAINTENANCE:
            raise RuntimeError(
                f"Cannot complete maintenance on machine {machine_id!r} in state {runtime.state.value}."
            )
        return self.transition(
            machine_id, MachineState.IDLE, timestamp, time_step, reason, event_id
        )

    def finalize_horizon(
        self,
        end_time: str,
        operations_by_id: Optional[Dict[str, OperationRuntime]] = None,
    ) -> None:
        """Account for final state duration and active operation progress up to end_time."""
        ts = format_timestamp(end_time)
        for runtime in self._machines.values():
            self._accumulate_duration(runtime, ts)
            if (
                operations_by_id is not None
                and runtime.state == MachineState.PROCESSING
                and runtime.active_operation_id in operations_by_id
            ):
                op = operations_by_id[runtime.active_operation_id]
                if op.last_started_work_time is not None:
                    worked = max(0.0, hours_between(op.last_started_work_time, ts))
                    op.elapsed_work_hours += worked
                    op.remaining_work_hours = max(
                        0.0, op.nominal_duration_hours - op.elapsed_work_hours
                    )
                    op.last_started_work_time = ts
            runtime.last_state_change_time = ts

    def build_outputs(
        self,
        total_period_hours: float,
        operations_by_id: Dict[str, OperationRuntime],
    ) -> List[MachineOutput]:
        """Convert machine runtime states into serializable MachineOutput objects."""
        outputs: List[MachineOutput] = []
        for runtime in self._machines.values():
            downtime = (
                runtime.planned_maintenance_downtime_hours
                + runtime.unexpected_failure_downtime_hours
            )
            utilization = (
                min(1.0, runtime.processing_time_hours / total_period_hours)
                if total_period_hours > 0
                else 0.0
            )
            progress = 0.0
            if runtime.active_operation_id and runtime.active_operation_id in operations_by_id:
                op = operations_by_id[runtime.active_operation_id]
                progress = min(
                    1.0,
                    max(0.0, op.elapsed_work_hours / op.nominal_duration_hours),
                )

            outputs.append(
                MachineOutput(
                    machine_id=runtime.config.machine_id,
                    stage_id=runtime.config.stage_id,
                    current_state=runtime.state,
                    state_history=list(runtime.state_history),
                    current_job_id=runtime.active_job_id,
                    current_operation_id=runtime.active_operation_id,
                    processing_progress=round(progress, 6),
                    downtime_hours=round(downtime, 6),
                    planned_maintenance_downtime_hours=round(
                        runtime.planned_maintenance_downtime_hours, 6
                    ),
                    unexpected_failure_downtime_hours=round(
                        runtime.unexpected_failure_downtime_hours, 6
                    ),
                    processing_time_hours=round(runtime.processing_time_hours, 6),
                    idle_time_hours=round(runtime.idle_time_hours, 6),
                    utilization=round(utilization, 6),
                    position_3d=runtime.config.position_3d,
                )
            )
        return outputs
