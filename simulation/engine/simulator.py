"""Discrete-event Production Simulation Engine for KAIROS 2027."""

from __future__ import annotations

import heapq
import random
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from simulation.adapters.risk_adapter import RiskSignalProvider
from simulation.adapters.schedule_adapter import (
    PlannedOperationAssignment,
    SimulatorScheduleInput,
)
from simulation.failure.loader import FailureRecord, HistoricalFailureRepository
from simulation.machine.manager import MachineManager
from simulation.maintenance.handler import (
    COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE,
    MaintenanceManager,
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from simulation.material_flow.tracker import MaterialFlowTracker
from simulation.metrics.calculator import compute_production_metrics
from simulation.models.events import EventSource, EventType, SimulationEvent
from simulation.models.production import JobSpec, OperationSpec, ProductionConfig
from simulation.models.results import (
    JobOutput,
    MissingRiskObservation,
    RiskSignalSnapshot,
    ScenarioMetadata,
    SimulationResult,
    SuppressedAlertRecord,
    SuppressedFailureRecord,
)
from simulation.models.state import (
    JobRuntime,
    JobStatus,
    MachineState,
    OperationRuntime,
    OperationStatus,
)
from simulation.time_utils import (
    add_hours,
    compute_time_step,
    format_timestamp,
    hours_between,
    parse_timestamp,
)

# Priority order for simultaneous events at the exact same timestamp
_PRIO_RECOVERY_DONE = 0
_PRIO_OP_DONE = 1
_PRIO_FAILURE = 2
_PRIO_REPAIR_START = 3
_PRIO_MAINT_START = 4
_PRIO_RISK_CHECK = 5
_PRIO_DISPATCH = 6


@dataclass(order=True)
class _QueuedEvent:
    at_dt: datetime
    priority: int
    seq: int
    kind: str = field(compare=False)
    payload: Dict[str, Any] = field(compare=False, default_factory=dict)


class ProductionSimulator:
    """Discrete-event simulator executing a schedule over configurable stages."""

    def __init__(
        self,
        production_config: ProductionConfig,
        *,
        failure_repository: Optional[HistoricalFailureRepository] = None,
        risk_provider: Optional[RiskSignalProvider] = None,
        risk_warning_threshold: float = 0.5,
        risk_check_interval_hours: Optional[int] = 1,
    ) -> None:
        self._config = production_config
        self._failure_repo = failure_repository
        self._risk_provider = risk_provider
        self._risk_warning_threshold = risk_warning_threshold
        self._risk_check_interval_hours = risk_check_interval_hours

    def run(
        self,
        schedule: SimulatorScheduleInput,
        *,
        scenario_id: str,
        start_time: str,
        end_time: str,
        strategy_name: str = "baseline",
        random_seed: int = 42,
        maintenance_recommendations: Optional[List[MaintenanceRecommendation]] = None,
        scenario_configuration: Optional[Dict[str, Any]] = None,
    ) -> SimulationResult:
        """Execute a discrete-event simulation for ``[start_time, end_time]``."""
        start_dt = parse_timestamp(start_time)
        end_dt = parse_timestamp(end_time)
        if end_dt <= start_dt:
            raise ValueError(
                f"end_time ({end_time}) must be strictly after start_time ({start_time})."
            )
        start_ts = format_timestamp(start_dt)
        end_ts = format_timestamp(end_dt)

        schedule.validate_against_production(self._config)
        rng = random.Random(random_seed)
        _ = rng  # Retained for deterministic stochastic extensions

        machine_mgr = MachineManager(self._config, start_ts)
        maint_mgr = MaintenanceManager()
        material_tracker = MaterialFlowTracker(self._config)

        events: List[SimulationEvent] = []
        event_counter = 0
        seq_counter = 0
        queue: List[_QueuedEvent] = []
        observed_signals: List[RiskSignalSnapshot] = []
        missing_risk_observations: List[MissingRiskObservation] = []
        suppressed_failures: List[SuppressedFailureRecord] = []
        suppressed_alerts: List[SuppressedAlertRecord] = []
        scheduled_dispatch_dts: set[datetime] = set()
        scheduled_maint_check_dts: set[tuple[str, datetime]] = set()
        active_maintenance_by_machine: Dict[str, str] = {}
        maint_completion_event_ids: Dict[str, str] = {}
        alert_suppressed_until: Dict[str, datetime] = {}
        alert_suppression_maint_id: Dict[str, str] = {}
        alert_suppression_maint_done_ev: Dict[str, str] = {}
        suppressed_recommendation_ids: set[str] = set()

        def next_event_id() -> str:
            nonlocal event_counter
            event_counter += 1
            return f"EVT_{event_counter:06d}"

        def push_event(
            at_dt: datetime, priority: int, kind: str, payload: Dict[str, Any]
        ) -> None:
            nonlocal seq_counter
            if at_dt > end_dt:
                return
            seq_counter += 1
            heapq.heappush(
                queue,
                _QueuedEvent(
                    at_dt=at_dt,
                    priority=priority,
                    seq=seq_counter,
                    kind=kind,
                    payload=payload,
                ),
            )

        def schedule_dispatch(at_dt: datetime) -> None:
            if at_dt <= end_dt and at_dt not in scheduled_dispatch_dts:
                scheduled_dispatch_dts.add(at_dt)
                push_event(at_dt, _PRIO_DISPATCH, "DISPATCH", {})

        def schedule_maint_check(machine_id: str, at_dt: datetime) -> None:
            key = (machine_id, at_dt)
            if at_dt <= end_dt and key not in scheduled_maint_check_dts:
                scheduled_maint_check_dts.add(key)
                push_event(
                    at_dt,
                    _PRIO_MAINT_START,
                    "MAINT_CHECK",
                    {"machine_id": machine_id},
                )

        def emit_event(
            *,
            event_type: EventType,
            timestamp: str,
            description: str,
            source: EventSource = EventSource.SIMULATOR,
            machine_id: Optional[str] = None,
            job_id: Optional[str] = None,
            operation_id: Optional[str] = None,
            stage_id: Optional[str] = None,
            related_entities: Optional[List[str]] = None,
            causal_event_ids: Optional[List[str]] = None,
            metadata: Optional[Dict[str, Any]] = None,
        ) -> SimulationEvent:
            ts = format_timestamp(timestamp)
            step = compute_time_step(ts, start_time=start_ts)
            ev = SimulationEvent(
                event_id=next_event_id(),
                event_type=event_type,
                timestamp=ts,
                time_step=step,
                machine_id=machine_id,
                job_id=job_id,
                operation_id=operation_id,
                stage_id=stage_id,
                related_entities=related_entities or [],
                description=description,
                source=source,
                causal_event_ids=causal_event_ids or [],
                metadata=metadata or {},
            )
            events.append(ev)
            return ev

        # Build runtime maps for jobs and operations
        assignments_by_op: Dict[str, PlannedOperationAssignment] = {
            a.operation_id: a for a in schedule.assignments
        }
        jobs_by_id: Dict[str, JobSpec] = {j.job_id: j for j in schedule.jobs}
        job_runtimes: Dict[str, JobRuntime] = {}
        op_runtimes: Dict[str, OperationRuntime] = {}
        op_specs: Dict[str, OperationSpec] = {}
        active_attempt_id: Dict[str, int] = {}
        op_disruption_cause: Dict[str, str] = {}
        op_shortage_logged: Dict[str, bool] = {}
        op_delay_logged: Dict[str, bool] = {}
        machine_last_disruption: Dict[str, str] = {}
        pending_maintenance: Dict[str, List[str]] = {}
        waiting_buffer_ops: List[Tuple[str, Optional[str]]] = []

        for job in schedule.jobs:
            job_planned_end = max(
                (
                    assignments_by_op[op.operation_id].planned_end_time
                    for op in job.operations
                ),
                key=parse_timestamp,
            )
            if job.due_time is not None:
                job_planned_end = format_timestamp(job.due_time)

            job_runtimes[job.job_id] = JobRuntime(
                job_id=job.job_id,
                product_id=job.product_id,
                current_operation_id=job.operations[0].operation_id,
                current_stage_id=job.operations[0].stage_id,
                total_operations=len(job.operations),
                planned_end_time=job_planned_end,
            )
            for op in job.operations:
                assign = assignments_by_op[op.operation_id]
                op_specs[op.operation_id] = op
                op_runtimes[op.operation_id] = OperationRuntime(
                    operation_id=op.operation_id,
                    job_id=op.job_id,
                    stage_id=op.stage_id,
                    operation_type=op.operation_type,
                    assigned_machine_id=assign.assigned_machine_id,
                    planned_start_time=format_timestamp(assign.planned_start_time),
                    planned_end_time=format_timestamp(assign.planned_end_time),
                    nominal_duration_hours=op.duration_hours,
                    remaining_work_hours=op.duration_hours,
                )
                schedule_dispatch(parse_timestamp(assign.planned_start_time))

        # Enqueue maintenance recommendations chronologically (advisory only — never stops machines!)
        for rec in maintenance_recommendations or []:
            rec_dt = parse_timestamp(rec.recommended_at)
            if start_dt <= rec_dt <= end_dt:
                push_event(
                    rec_dt,
                    _PRIO_RISK_CHECK,
                    "MAINT_RECOMMENDATION",
                    {"recommendation": rec},
                )

        # Register scheduled maintenance windows
        for mw in schedule.scheduled_maintenances:
            m_rec = maint_mgr.register_scheduled(
                mw,
                default_duration_hours=self._config.default_maintenance_duration_hours,
            )
            mw_dt = parse_timestamp(mw.scheduled_start_time)
            if start_dt <= mw_dt <= end_dt:
                emit_event(
                    event_type=EventType.MAINTENANCE_SCHEDULED,
                    timestamp=m_rec.timestamp,
                    machine_id=mw.machine_id,
                    related_entities=[mw.machine_id, mw.maintenance_id],
                    description=(
                        f"Scheduled maintenance {mw.maintenance_id} planned for "
                        f"{mw.machine_id} ({m_rec.duration_hours}h)."
                    ),
                    source=EventSource.SCHEDULE_ADAPTER,
                    metadata={
                        "duration_hours": m_rec.duration_hours,
                        "serviced_components": list(m_rec.serviced_components),
                    },
                )
                push_event(
                    mw_dt,
                    _PRIO_MAINT_START,
                    "MAINTENANCE_START",
                    {"maintenance_id": mw.maintenance_id},
                )

        # Schedule ground-truth failures exclusively from FailureRepository
        machine_id_list = [m.machine_id for m in self._config.machines]
        unexpected_failure_count = 0
        if self._failure_repo is not None:
            for fail in self._failure_repo.get_failures_for_window(
                start_ts, end_ts, machine_ids=machine_id_list
            ):
                push_event(
                    parse_timestamp(fail.timestamp),
                    _PRIO_FAILURE,
                    "MACHINE_FAILURE",
                    {"failure": fail},
                )

        # Schedule periodic risk checks if a RiskSignalProvider is configured
        if self._risk_provider is not None and self._risk_check_interval_hours:
            cur_dt = start_dt
            while cur_dt <= end_dt:
                push_event(cur_dt, _PRIO_RISK_CHECK, "RISK_CHECK", {})
                cur_dt = add_hours(cur_dt, self._risk_check_interval_hours)

        def find_upstream_stage(op_spec: OperationSpec) -> Optional[str]:
            if not op_spec.predecessor_operation_ids:
                return None
            last_pred_id = op_spec.predecessor_operation_ids[-1]
            pred_stage = op_specs[last_pred_id].stage_id
            return pred_stage if pred_stage != op_spec.stage_id else None

        def find_downstream_stage(op_spec: OperationSpec) -> Optional[str]:
            job = jobs_by_id[op_spec.job_id]
            for candidate in job.operations:
                if candidate.sequence_index == op_spec.sequence_index + 1:
                    return (
                        candidate.stage_id
                        if candidate.stage_id != op_spec.stage_id
                        else None
                    )
            return None

        def release_operation_to_downstream(
            op_id: str, at_dt: datetime, causal_ids: List[str]
        ) -> bool:
            op_rt = op_runtimes[op_id]
            op_sp = op_specs[op_id]
            at_ts = format_timestamp(at_dt)
            downstream_stage = find_downstream_stage(op_sp)
            if not material_tracker.can_deposit_downstream(
                op_sp.stage_id, downstream_stage, op_sp.material_produced
            ):
                return False

            dep_event = emit_event(
                event_type=EventType.MATERIAL_MOVEMENT,
                timestamp=at_ts,
                machine_id=op_rt.assigned_machine_id,
                job_id=op_sp.job_id,
                operation_id=op_id,
                stage_id=op_sp.stage_id,
                related_entities=[
                    op_sp.job_id,
                    op_id,
                    op_sp.stage_id,
                    downstream_stage or "FINISHED_GOODS",
                ],
                causal_event_ids=causal_ids,
                description=(
                    f"Job {op_sp.job_id} moved {op_sp.material_produced} unit(s) "
                    f"from {op_sp.stage_id} to {downstream_stage or 'FINISHED_GOODS'}."
                ),
            )
            buf = material_tracker.deposit_downstream(
                op_sp.stage_id,
                downstream_stage,
                op_sp.job_id,
                op_sp.material_produced,
                dep_event.event_id,
            )
            if buf is not None:
                emit_event(
                    event_type=EventType.BUFFER_CHANGE,
                    timestamp=at_ts,
                    job_id=op_sp.job_id,
                    stage_id=downstream_stage,
                    related_entities=[buf.config.buffer_id, op_sp.job_id],
                    causal_event_ids=[dep_event.event_id],
                    description=(
                        f"Buffer {buf.config.buffer_id} quantity changed to "
                        f"{buf.quantity}/{buf.config.capacity}."
                    ),
                    metadata={
                        "buffer_id": buf.config.buffer_id,
                        "quantity": buf.quantity,
                        "capacity": buf.config.capacity,
                    },
                )
            emit_event(
                event_type=EventType.JOB_MOVEMENT,
                timestamp=at_ts,
                job_id=op_sp.job_id,
                operation_id=op_id,
                stage_id=downstream_stage or op_sp.stage_id,
                related_entities=[op_sp.job_id, op_id],
                causal_event_ids=[dep_event.event_id],
                description=(
                    f"Job {op_sp.job_id} completed {op_id} and advanced "
                    f"to {downstream_stage or 'COMPLETION'}."
                ),
            )
            op_rt.status = OperationStatus.COMPLETED
            op_rt.actual_end_time = at_ts
            op_rt.remaining_work_hours = 0.0

            job_rt = job_runtimes[op_sp.job_id]
            job_rt.completed_operations += 1

            # Check schedule-relative delay upon operation completion
            if op_rt.planned_end_time is not None:
                op_delay = max(0.0, hours_between(op_rt.planned_end_time, at_ts))
                op_rt.delay_hours = round(op_delay, 6)
                if op_delay > 0 and not op_delay_logged.get(op_id):
                    op_delay_logged[op_id] = True
                    cause = op_disruption_cause.get(op_id)
                    if cause is None:
                        for pid in op_sp.predecessor_operation_ids:
                            if pid in op_disruption_cause:
                                cause = op_disruption_cause[pid]
                                break
                    delay_ev = emit_event(
                        event_type=EventType.PRODUCTION_DELAY,
                        timestamp=at_ts,
                        machine_id=op_rt.assigned_machine_id,
                        job_id=op_sp.job_id,
                        operation_id=op_id,
                        stage_id=op_sp.stage_id,
                        related_entities=[op_sp.job_id, op_id, op_sp.stage_id],
                        causal_event_ids=[cause] if cause else [],
                        description=(
                            f"Operation {op_id} (job {op_sp.job_id}) finished "
                            f"{op_delay:.2f}h after planned end."
                        ),
                        metadata={"delay_hours": round(op_delay, 6)},
                    )
                    op_disruption_cause[op_id] = delay_ev.event_id
                    if f"op:{op_id}" not in job_rt.delay_reasons:
                        job_rt.delay_reasons.append(f"op:{op_id}")

            job_spec = jobs_by_id[op_sp.job_id]
            if job_rt.completed_operations >= job_rt.total_operations:
                job_rt.status = JobStatus.COMPLETED
                job_rt.is_completed = True
                job_rt.current_operation_id = None
                job_rt.assigned_machine_id = None
                job_rt.actual_completion_time = at_ts
                if job_rt.planned_end_time is not None:
                    job_rt.delay_hours = round(
                        max(0.0, hours_between(job_rt.planned_end_time, at_ts)), 6
                    )
            else:
                next_op = job_spec.operations[op_sp.sequence_index + 1]
                job_rt.current_operation_id = next_op.operation_id
                job_rt.current_stage_id = next_op.stage_id
                job_rt.status = JobStatus.IN_PROGRESS
            return True

        def flush_waiting_buffers(at_dt: datetime) -> None:
            nonlocal waiting_buffer_ops
            still_waiting: List[Tuple[str, Optional[str]]] = []
            for w_op_id, cause_ev_id in waiting_buffer_ops:
                if not release_operation_to_downstream(
                    w_op_id, at_dt, [cause_ev_id] if cause_ev_id else []
                ):
                    still_waiting.append((w_op_id, cause_ev_id))
            waiting_buffer_ops = still_waiting

        def try_start_maintenance(machine_id: str, at_dt: datetime) -> None:
            pending_list = pending_maintenance.get(machine_id, [])
            if not machine_mgr.is_available(machine_id):
                return
            window = None
            maint_id = ""
            while pending_list:
                candidate_id = pending_list.pop(0)
                candidate_win = maint_mgr.get_window(candidate_id)
                if (
                    candidate_win.recommendation_id is not None
                    and candidate_win.recommendation_id in suppressed_recommendation_ids
                ):
                    continue
                maint_id = candidate_id
                window = candidate_win
                break
            if window is None:
                return
            assert window.duration_hours is not None
            at_ts = format_timestamp(at_dt)
            step = compute_time_step(at_ts, start_time=start_ts)
            ev = emit_event(
                event_type=EventType.MAINTENANCE_START,
                timestamp=at_ts,
                machine_id=machine_id,
                stage_id=machine_mgr.get(machine_id).config.stage_id,
                related_entities=[machine_id, maint_id],
                description=(
                    f"Planned maintenance {maint_id} started on {machine_id} "
                    f"for {window.duration_hours}h."
                ),
                source=EventSource.MAINTENANCE_ENGINE,
                metadata={"maintenance_id": maint_id, "duration_hours": window.duration_hours},
            )
            machine_mgr.start_maintenance(
                machine_id, at_ts, step, ev.event_id, reason=f"maintenance:{maint_id}"
            )
            active_maintenance_by_machine[machine_id] = maint_id
            maint_mgr.mark_started(maint_id, at_ts)
            push_event(
                add_hours(at_dt, window.duration_hours),
                _PRIO_RECOVERY_DONE,
                "MAINTENANCE_COMPLETION",
                {"maintenance_id": maint_id, "start_event_id": ev.event_id},
            )

        def try_dispatch_ready_operations(at_dt: datetime) -> None:
            at_ts = format_timestamp(at_dt)
            # Sort deterministically by planned_start_time then operation_id
            candidates = sorted(
                op_runtimes.values(),
                key=lambda o: (
                    parse_timestamp(o.planned_start_time or start_ts),
                    o.operation_id,
                ),
            )
            for op_rt in candidates:
                if op_rt.status not in (
                    OperationStatus.PENDING,
                    OperationStatus.INTERRUPTED,
                    OperationStatus.WAITING_MATERIAL,
                ):
                    continue
                if op_rt.planned_start_time and parse_timestamp(op_rt.planned_start_time) > at_dt:
                    continue

                op_sp = op_specs[op_rt.operation_id]
                job_rt = job_runtimes[op_rt.job_id]
                mid = op_rt.assigned_machine_id
                if mid is None:
                    continue

                # Predecessors must be completed
                preds_done = all(
                    op_runtimes[pid].status == OperationStatus.COMPLETED
                    for pid in op_sp.predecessor_operation_ids
                )
                upstream_stage = find_upstream_stage(op_sp)

                if not preds_done:
                    # If predecessor already finished processing and is blocked on a full
                    # downstream buffer, do not misclassify the job as lacking material.
                    if any(
                        op_runtimes[pid].status == OperationStatus.WAITING_BUFFER
                        for pid in op_sp.predecessor_operation_ids
                    ):
                        continue
                    # Downstream disruption propagation: predecessor not yet complete
                    if not op_shortage_logged.get(op_rt.operation_id):
                        upstream_causes = [
                            op_disruption_cause[pid]
                            for pid in op_sp.predecessor_operation_ids
                            if pid in op_disruption_cause
                        ]
                        # Also check if predecessor's machine has a recorded disruption
                        for pid in op_sp.predecessor_operation_ids:
                            pred_mid = op_runtimes[pid].assigned_machine_id
                            if (
                                not upstream_causes
                                and pred_mid
                                and pred_mid in machine_last_disruption
                            ):
                                upstream_causes.append(machine_last_disruption[pred_mid])

                        if upstream_causes:
                            op_shortage_logged[op_rt.operation_id] = True
                            op_rt.status = OperationStatus.WAITING_MATERIAL
                            if job_rt.status != JobStatus.WAITING_BUFFER:
                                job_rt.status = JobStatus.WAITING_MATERIAL
                            shortage_ev = emit_event(
                                event_type=EventType.MATERIAL_SHORTAGE,
                                timestamp=at_ts,
                                machine_id=mid,
                                job_id=op_rt.job_id,
                                operation_id=op_rt.operation_id,
                                stage_id=op_rt.stage_id,
                                related_entities=[
                                    op_rt.stage_id,
                                    op_rt.job_id,
                                    op_rt.operation_id,
                                    mid,
                                ],
                                causal_event_ids=upstream_causes,
                                description=(
                                    f"Material/WIP shortage at {op_rt.stage_id} for "
                                    f"{op_rt.operation_id} (job {op_rt.job_id}); "
                                    f"upstream predecessor delayed."
                                ),
                            )
                            material_tracker.record_shortage(
                                op_rt.stage_id,
                                shortage_ev.event_id,
                                from_stage_id=upstream_stage,
                            )
                            if machine_mgr.is_available(mid):
                                emit_event(
                                    event_type=EventType.MACHINE_IDLE_WAIT,
                                    timestamp=at_ts,
                                    machine_id=mid,
                                    job_id=op_rt.job_id,
                                    operation_id=op_rt.operation_id,
                                    stage_id=op_rt.stage_id,
                                    related_entities=[mid, op_rt.stage_id, op_rt.job_id],
                                    causal_event_ids=[shortage_ev.event_id],
                                    description=(
                                        f"Machine {mid} idle waiting for upstream WIP "
                                        f"for {op_rt.operation_id}."
                                    ),
                                )
                            delay_ev = emit_event(
                                event_type=EventType.PRODUCTION_DELAY,
                                timestamp=at_ts,
                                machine_id=mid,
                                job_id=op_rt.job_id,
                                operation_id=op_rt.operation_id,
                                stage_id=op_rt.stage_id,
                                related_entities=[op_rt.job_id, op_rt.operation_id, op_rt.stage_id],
                                causal_event_ids=[shortage_ev.event_id] + upstream_causes,
                                description=(
                                    f"Downstream operation {op_rt.operation_id} delayed "
                                    f"at {op_rt.stage_id} due to upstream shortage."
                                ),
                            )
                            op_disruption_cause[op_rt.operation_id] = delay_ev.event_id
                            op_delay_logged[op_rt.operation_id] = True
                            if f"shortage:{op_rt.operation_id}" not in job_rt.delay_reasons:
                                job_rt.delay_reasons.append(f"shortage:{op_rt.operation_id}")
                    continue

                # Check material / WIP availability in input buffer
                if not material_tracker.can_consume(
                    op_sp.stage_id,
                    op_sp.job_id,
                    op_sp.material_required,
                    from_stage_id=upstream_stage,
                ):
                    if not op_shortage_logged.get(op_rt.operation_id):
                        op_shortage_logged[op_rt.operation_id] = True
                        op_rt.status = OperationStatus.WAITING_MATERIAL
                        if job_rt.status != JobStatus.WAITING_BUFFER:
                            job_rt.status = JobStatus.WAITING_MATERIAL
                        shortage_ev = emit_event(
                            event_type=EventType.MATERIAL_SHORTAGE,
                            timestamp=at_ts,
                            machine_id=mid,
                            job_id=op_rt.job_id,
                            operation_id=op_rt.operation_id,
                            stage_id=op_rt.stage_id,
                            related_entities=[op_rt.stage_id, op_rt.job_id, op_rt.operation_id],
                            description=(
                                f"Insufficient input material at {op_rt.stage_id} for "
                                f"{op_rt.operation_id} (job {op_rt.job_id})."
                            ),
                        )
                        material_tracker.record_shortage(
                            op_rt.stage_id,
                            shortage_ev.event_id,
                            from_stage_id=upstream_stage,
                        )
                    continue

                # Check machine availability (also give priority to pending maintenance)
                if pending_maintenance.get(mid) or not machine_mgr.is_available(mid):
                    continue

                # Start or resume operation!
                is_resume = op_rt.status == OperationStatus.INTERRUPTED
                if (
                    op_rt.actual_start_time is None
                    and op_rt.planned_start_time is not None
                    and at_dt > parse_timestamp(op_rt.planned_start_time)
                    and op_rt.operation_id not in op_disruption_cause
                    and mid in machine_last_disruption
                ):
                    op_disruption_cause[op_rt.operation_id] = machine_last_disruption[mid]

                step = compute_time_step(at_ts, start_time=start_ts)
                causal_start: List[str] = []
                if is_resume and op_rt.operation_id in op_disruption_cause:
                    causal_start.append(op_disruption_cause[op_rt.operation_id])
                elif op_sp.predecessor_operation_ids:
                    for pid in op_sp.predecessor_operation_ids:
                        if pid in op_disruption_cause:
                            causal_start.append(op_disruption_cause[pid])

                # Consume material only on initial start (not on resume after interruption)
                if op_rt.actual_start_time is None and op_sp.material_required > 0:
                    mat_ev = emit_event(
                        event_type=EventType.MATERIAL_MOVEMENT,
                        timestamp=at_ts,
                        machine_id=mid,
                        job_id=op_sp.job_id,
                        operation_id=op_sp.operation_id,
                        stage_id=op_sp.stage_id,
                        related_entities=[op_sp.stage_id, op_sp.job_id, mid],
                        description=(
                            f"Consumed {op_sp.material_required} unit(s) at {op_sp.stage_id} "
                            f"for {op_sp.operation_id}."
                        ),
                    )
                    consumed_buf = material_tracker.consume(
                        op_sp.stage_id,
                        op_sp.job_id,
                        op_sp.material_required,
                        mat_ev.event_id,
                        from_stage_id=upstream_stage,
                    )
                    if consumed_buf is not None:
                        emit_event(
                            event_type=EventType.BUFFER_CHANGE,
                            timestamp=at_ts,
                            job_id=op_sp.job_id,
                            stage_id=op_sp.stage_id,
                            related_entities=[consumed_buf.config.buffer_id, op_sp.job_id],
                            causal_event_ids=[mat_ev.event_id],
                            description=(
                                f"Buffer {consumed_buf.config.buffer_id} quantity changed to "
                                f"{consumed_buf.quantity}/{consumed_buf.config.capacity}."
                            ),
                            metadata={
                                "buffer_id": consumed_buf.config.buffer_id,
                                "quantity": consumed_buf.quantity,
                                "capacity": consumed_buf.config.capacity,
                            },
                        )
                        # Consuming from buffer may free space for blocked upstream ops
                        flush_waiting_buffers(at_dt)

                ev_type = (
                    EventType.OPERATION_RESUMED if is_resume else EventType.OPERATION_START
                )
                start_ev = emit_event(
                    event_type=ev_type,
                    timestamp=at_ts,
                    machine_id=mid,
                    job_id=op_rt.job_id,
                    operation_id=op_rt.operation_id,
                    stage_id=op_rt.stage_id,
                    related_entities=[mid, op_rt.job_id, op_rt.operation_id, op_rt.stage_id],
                    causal_event_ids=causal_start,
                    description=(
                        f"{'Resumed' if is_resume else 'Started'} {op_rt.operation_id} "
                        f"(job {op_rt.job_id}) on {mid} (remaining {op_rt.remaining_work_hours:.2f}h)."
                    ),
                    metadata={
                        "nominal_duration_hours": op_rt.nominal_duration_hours,
                        "elapsed_work_hours": round(op_rt.elapsed_work_hours, 6),
                        "remaining_work_hours": round(op_rt.remaining_work_hours, 6),
                    },
                )
                machine_mgr.start_operation(
                    mid,
                    op_rt,
                    at_ts,
                    step,
                    start_ev.event_id,
                    reason="operation_resumed" if is_resume else "operation_started",
                )
                job_rt.status = JobStatus.IN_PROGRESS
                job_rt.current_operation_id = op_rt.operation_id
                job_rt.current_stage_id = op_rt.stage_id
                job_rt.assigned_machine_id = mid

                attempt = active_attempt_id.get(op_rt.operation_id, 0) + 1
                active_attempt_id[op_rt.operation_id] = attempt
                push_event(
                    add_hours(at_dt, op_rt.remaining_work_hours),
                    _PRIO_OP_DONE,
                    "OPERATION_COMPLETION",
                    {"operation_id": op_rt.operation_id, "attempt": attempt},
                )

        # Main discrete-event loop
        while queue:
            item = heapq.heappop(queue)
            cur_dt = item.at_dt
            cur_ts = format_timestamp(cur_dt)
            cur_step = compute_time_step(cur_ts, start_time=start_ts)

            if item.kind == "MAINTENANCE_COMPLETION":
                maint_id = item.payload["maintenance_id"]
                start_ev_id = item.payload["start_event_id"]
                win = maint_mgr.get_window(maint_id)
                mid = win.machine_id
                if (
                    machine_mgr.get(mid).state == MachineState.MAINTENANCE
                    and active_maintenance_by_machine.get(mid) == maint_id
                ):
                    done_ev = emit_event(
                        event_type=EventType.MAINTENANCE_COMPLETION,
                        timestamp=cur_ts,
                        machine_id=mid,
                        stage_id=machine_mgr.get(mid).config.stage_id,
                        related_entities=[mid, maint_id],
                        causal_event_ids=[start_ev_id],
                        description=f"Planned maintenance {maint_id} completed on {mid}.",
                        source=EventSource.MAINTENANCE_ENGINE,
                        metadata={"maintenance_id": maint_id},
                    )
                    machine_mgr.complete_maintenance(mid, cur_ts, cur_step, done_ev.event_id)
                    active_maintenance_by_machine.pop(mid, None)
                    maint_completion_event_ids[maint_id] = done_ev.event_id
                    maint_mgr.mark_executed(maint_id, cur_ts)
                    if self._config.enable_counterfactual_maintenance_prevention:
                        win_hours = (
                            win.prevention_window_hours
                            if win.prevention_window_hours is not None
                            else self._config.counterfactual_prevention_window_hours
                        )
                        alert_suppressed_until[mid] = add_hours(cur_dt, win_hours)
                        alert_suppression_maint_id[mid] = maint_id
                        alert_suppression_maint_done_ev[mid] = done_ev.event_id
                    schedule_maint_check(mid, cur_dt)
                    schedule_dispatch(cur_dt)

            elif item.kind == "REPAIR_COMPLETION":
                mid = item.payload["machine_id"]
                repair_start_ev_id = item.payload["repair_start_event_id"]
                if machine_mgr.get(mid).state == MachineState.REPAIR:
                    done_ev = emit_event(
                        event_type=EventType.REPAIR_COMPLETION,
                        timestamp=cur_ts,
                        machine_id=mid,
                        stage_id=machine_mgr.get(mid).config.stage_id,
                        related_entities=[mid],
                        causal_event_ids=[repair_start_ev_id],
                        description=f"Repair completed on {mid}; machine availability restored.",
                    )
                    machine_mgr.complete_repair(mid, cur_ts, cur_step, done_ev.event_id)
                    schedule_maint_check(mid, cur_dt)
                    schedule_dispatch(cur_dt)

            elif item.kind == "OPERATION_COMPLETION":
                op_id = item.payload["operation_id"]
                attempt = item.payload["attempt"]
                op_rt = op_runtimes[op_id]
                if (
                    op_rt.status != OperationStatus.PROCESSING
                    or active_attempt_id.get(op_id) != attempt
                ):
                    continue
                mid = op_rt.assigned_machine_id
                assert mid is not None
                comp_ev = emit_event(
                    event_type=EventType.OPERATION_COMPLETION,
                    timestamp=cur_ts,
                    machine_id=mid,
                    job_id=op_rt.job_id,
                    operation_id=op_id,
                    stage_id=op_rt.stage_id,
                    related_entities=[mid, op_rt.job_id, op_id, op_rt.stage_id],
                    description=f"Operation {op_id} (job {op_rt.job_id}) finished processing on {mid}.",
                    metadata={
                        "nominal_duration_hours": op_rt.nominal_duration_hours,
                        "elapsed_work_hours": op_rt.nominal_duration_hours,
                        "remaining_work_hours": 0.0,
                    },
                )
                machine_mgr.complete_operation(mid, op_rt, cur_ts, cur_step, comp_ev.event_id)
                if not release_operation_to_downstream(op_id, cur_dt, [comp_ev.event_id]):
                    # Downstream buffer is full: respect WIP buffer limit and block release
                    op_rt.status = OperationStatus.WAITING_BUFFER
                    job_runtimes[op_rt.job_id].status = JobStatus.WAITING_BUFFER
                    downstream = find_downstream_stage(op_specs[op_id])
                    buf = material_tracker.get_input_buffer(
                        downstream, from_stage_id=op_rt.stage_id
                    ) if downstream else None
                    buf_id = buf.config.buffer_id if buf else "downstream_buffer"
                    emit_event(
                        event_type=EventType.BUFFER_CHANGE,
                        timestamp=cur_ts,
                        machine_id=mid,
                        job_id=op_rt.job_id,
                        operation_id=op_id,
                        stage_id=op_rt.stage_id,
                        related_entities=[buf_id, op_rt.job_id, op_id],
                        causal_event_ids=[comp_ev.event_id],
                        description=(
                            f"Downstream buffer {buf_id} is at capacity; "
                            f"{op_id} waiting to transfer WIP."
                        ),
                        metadata={"buffer_full": True, "buffer_id": buf_id},
                    )
                    delay_ev = emit_event(
                        event_type=EventType.PRODUCTION_DELAY,
                        timestamp=cur_ts,
                        machine_id=mid,
                        job_id=op_rt.job_id,
                        operation_id=op_id,
                        stage_id=op_rt.stage_id,
                        related_entities=[op_rt.job_id, op_id, buf_id],
                        causal_event_ids=[comp_ev.event_id],
                        description=(
                            f"Operation {op_id} blocked by full WIP buffer {buf_id}."
                        ),
                    )
                    op_disruption_cause[op_id] = delay_ev.event_id
                    waiting_buffer_ops.append((op_id, delay_ev.event_id))

                schedule_maint_check(mid, cur_dt)
                schedule_dispatch(cur_dt)

            elif item.kind == "MACHINE_FAILURE":
                fail: FailureRecord = item.payload["failure"]
                mid = fail.machine_id
                m_rt = machine_mgr.get(mid)

                # Counterfactual maintenance prevention check (within this run only)
                active_components = list(fail.failed_components)
                if (
                    self._config.enable_counterfactual_maintenance_prevention
                    and active_components
                ):
                    remaining_components: List[str] = []
                    for comp in active_components:
                        match = maint_mgr.find_executed_maintenance_for_component(
                            machine_id=mid,
                            component=comp,
                            failure_timestamp=fail.timestamp,
                            default_prevention_window_hours=self._config.counterfactual_prevention_window_hours,
                        )
                        if match is not None:
                            matched_maint, window_hours = match
                            sup_rec = SuppressedFailureRecord(
                                failure_id=fail.failure_id,
                                failure_timestamp=fail.timestamp,
                                machine_id=mid,
                                component=comp,
                                maintenance_id=matched_maint.record_id,
                                maintenance_completed_at=matched_maint.actual_end_time
                                or cur_ts,
                                serviced_components=list(matched_maint.serviced_components),
                                prevention_window_hours=window_hours,
                                counterfactual_assumption=COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE,
                            )
                            suppressed_failures.append(sup_rec)
                            if (
                                alert_suppression_maint_id.get(mid)
                                == matched_maint.record_id
                            ):
                                alert_suppressed_until[mid] = cur_dt
                            maint_done_ev = maint_completion_event_ids.get(
                                matched_maint.record_id
                            )
                            emit_event(
                                event_type=EventType.FAILURE_SUPPRESSED_COUNTERFACTUAL,
                                timestamp=cur_ts,
                                machine_id=mid,
                                stage_id=m_rt.config.stage_id,
                                related_entities=[
                                    mid,
                                    fail.failure_id,
                                    matched_maint.record_id,
                                ],
                                causal_event_ids=[maint_done_ev]
                                if maint_done_ev
                                else [],
                                description=(
                                    f"Counterfactual suppression: historical failure {fail.failure_id} "
                                    f"({comp}) on {mid} suppressed by prior executed maintenance "
                                    f"{matched_maint.record_id} (servicing {matched_maint.serviced_components}) "
                                    f"within {window_hours:.1f}h window."
                                ),
                                source=EventSource.SIMULATOR,
                                metadata={
                                    "failure_id": fail.failure_id,
                                    "failure_timestamp": fail.timestamp,
                                    "machine_id": mid,
                                    "component": comp,
                                    "maintenance_id": matched_maint.record_id,
                                    "maintenance_completed_at": matched_maint.actual_end_time,
                                    "serviced_components": list(
                                        matched_maint.serviced_components
                                    ),
                                    "prevention_window_hours": window_hours,
                                    "counterfactual_assumption": COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE,
                                    "is_counterfactual": True,
                                },
                            )
                        else:
                            remaining_components.append(comp)
                    active_components = remaining_components
                    if not active_components:
                        continue

                unexpected_failure_count += 1

                if m_rt.state in (MachineState.FAILED, MachineState.REPAIR):
                    # Machine already failed/under repair; still record historical observation
                    emit_event(
                        event_type=EventType.MACHINE_FAILURE,
                        timestamp=cur_ts,
                        machine_id=mid,
                        stage_id=m_rt.config.stage_id,
                        related_entities=[mid, fail.failure_id],
                        description=(
                            f"Historical failure {fail.failure_id} ({active_components}) "
                            f"recorded while {mid} was already in {m_rt.state.value}."
                        ),
                        source=EventSource.HISTORICAL_DATASET,
                        metadata={
                            "failure_id": fail.failure_id,
                            "components": active_components,
                            "already_down": True,
                        },
                    )
                    continue

                during_maint = m_rt.state == MachineState.MAINTENANCE
                if during_maint:
                    active_maintenance_by_machine.pop(mid, None)
                active_op = (
                    op_runtimes[m_rt.active_operation_id]
                    if m_rt.active_operation_id
                    else None
                )
                fail_ev = emit_event(
                    event_type=EventType.MACHINE_FAILURE,
                    timestamp=cur_ts,
                    machine_id=mid,
                    job_id=active_op.job_id if active_op else None,
                    operation_id=active_op.operation_id if active_op else None,
                    stage_id=m_rt.config.stage_id,
                    related_entities=[mid, fail.failure_id]
                    + ([active_op.job_id, active_op.operation_id] if active_op else []),
                    description=(
                        f"Failure {fail.failure_id} ({', '.join(active_components)}) "
                        f"occurred on {mid}."
                    ),
                    source=EventSource.HISTORICAL_DATASET,
                    metadata={
                        "failure_id": fail.failure_id,
                        "components": active_components,
                        "during_simulated_maintenance": during_maint,
                    },
                )
                machine_last_disruption[mid] = fail_ev.event_id

                _, worked = machine_mgr.fail_machine(
                    mid,
                    cur_ts,
                    cur_step,
                    fail_ev.event_id,
                    reason=f"failure:{fail.failure_id}",
                    active_operation=active_op,
                )

                if active_op is not None:
                    active_attempt_id[active_op.operation_id] = (
                        active_attempt_id.get(active_op.operation_id, 0) + 1
                    )
                    job_rt = job_runtimes[active_op.job_id]
                    job_rt.status = JobStatus.INTERRUPTED
                    job_rt.assigned_machine_id = None
                    if f"failure:{fail.failure_id}" not in job_rt.delay_reasons:
                        job_rt.delay_reasons.append(f"failure:{fail.failure_id}")

                    int_ev = emit_event(
                        event_type=EventType.OPERATION_INTERRUPTED,
                        timestamp=cur_ts,
                        machine_id=mid,
                        job_id=active_op.job_id,
                        operation_id=active_op.operation_id,
                        stage_id=active_op.stage_id,
                        related_entities=[
                            mid,
                            active_op.job_id,
                            active_op.operation_id,
                            active_op.stage_id,
                        ],
                        causal_event_ids=[fail_ev.event_id],
                        description=(
                            f"Operation {active_op.operation_id} (job {active_op.job_id}) "
                            f"interrupted on {mid} after {worked:.2f}h "
                            f"(restart_policy={self._config.restart_policy.value})."
                        ),
                        metadata={
                            "worked_before_failure_hours": round(worked, 6),
                            "remaining_work_hours": round(active_op.remaining_work_hours, 6),
                            "restart_policy": self._config.restart_policy.value,
                        },
                    )
                    op_disruption_cause[active_op.operation_id] = int_ev.event_id

                # Schedule repair start & completion per configured repair policy
                comp_durations = [
                    self._config.repair_policy.get_repair_duration(c)
                    for c in active_components
                ]
                repair_duration = (
                    max(comp_durations)
                    if comp_durations
                    else self._config.repair_policy.get_repair_duration(None)
                )
                repair_start_dt = add_hours(
                    cur_dt, self._config.repair_policy.repair_delay_hours
                )
                push_event(
                    repair_start_dt,
                    _PRIO_REPAIR_START,
                    "REPAIR_START",
                    {
                        "machine_id": mid,
                        "failure_event_id": fail_ev.event_id,
                        "repair_duration_hours": repair_duration,
                    },
                )

            elif item.kind == "REPAIR_START":
                mid = item.payload["machine_id"]
                fail_ev_id = item.payload["failure_event_id"]
                duration = float(item.payload["repair_duration_hours"])
                if machine_mgr.get(mid).state == MachineState.FAILED:
                    rep_ev = emit_event(
                        event_type=EventType.REPAIR_START,
                        timestamp=cur_ts,
                        machine_id=mid,
                        stage_id=machine_mgr.get(mid).config.stage_id,
                        related_entities=[mid],
                        causal_event_ids=[fail_ev_id],
                        description=f"Repair started on {mid} (duration {duration:.2f}h).",
                        metadata={"duration_hours": duration},
                    )
                    machine_mgr.start_repair(mid, cur_ts, cur_step, rep_ev.event_id)
                    push_event(
                        add_hours(cur_dt, duration),
                        _PRIO_RECOVERY_DONE,
                        "REPAIR_COMPLETION",
                        {"machine_id": mid, "repair_start_event_id": rep_ev.event_id},
                    )

            elif item.kind == "MAINTENANCE_START":
                maint_id = item.payload["maintenance_id"]
                win = maint_mgr.get_window(maint_id)
                mid = win.machine_id
                pending_maintenance.setdefault(mid, []).append(maint_id)
                try_start_maintenance(mid, cur_dt)

            elif item.kind == "MAINT_CHECK":
                mid = item.payload["machine_id"]
                try_start_maintenance(mid, cur_dt)

            elif item.kind == "MAINT_RECOMMENDATION":
                rec: MaintenanceRecommendation = item.payload["recommendation"]
                sup_until = alert_suppressed_until.get(rec.machine_id)
                if (
                    self._config.enable_counterfactual_maintenance_prevention
                    and sup_until is not None
                    and cur_dt <= sup_until
                ):
                    suppressed_recommendation_ids.add(rec.recommendation_id)
                    maint_id = alert_suppression_maint_id[rec.machine_id]
                    maint_done_ev = alert_suppression_maint_done_ev.get(rec.machine_id)
                    sup_until_ts = format_timestamp(sup_until)
                    suppressed_alerts.append(
                        SuppressedAlertRecord(
                            machine_id=rec.machine_id,
                            timestamp=cur_ts,
                            time_step=cur_step,
                            alert_type="MAINTENANCE_RECOMMENDATION",
                            risk_score=None,
                            maintenance_id=maint_id,
                            suppressed_until=sup_until_ts,
                            reason="post_maintenance_alert_suppression",
                        )
                    )
                    emit_event(
                        event_type=EventType.ALERT_SUPPRESSED_POST_MAINTENANCE,
                        timestamp=cur_ts,
                        machine_id=rec.machine_id,
                        stage_id=machine_mgr.get(rec.machine_id).config.stage_id,
                        related_entities=[rec.machine_id, maint_id, rec.recommendation_id],
                        causal_event_ids=[maint_done_ev] if maint_done_ev else [],
                        description=(
                            f"Suppressed duplicate maintenance recommendation "
                            f"{rec.recommendation_id} on {rec.machine_id} following "
                            f"executed maintenance {maint_id}."
                        ),
                        source=EventSource.SIMULATOR,
                        metadata={
                            "alert_type": "MAINTENANCE_RECOMMENDATION",
                            "recommendation_id": rec.recommendation_id,
                            "maintenance_id": maint_id,
                            "suppressed_until": sup_until_ts,
                            "is_counterfactual": True,
                        },
                    )
                else:
                    rec_record = maint_mgr.register_recommendation(rec)
                    emit_event(
                        event_type=EventType.MAINTENANCE_RECOMMENDED,
                        timestamp=rec_record.timestamp,
                        machine_id=rec_record.machine_id,
                        related_entities=[rec_record.machine_id, rec_record.record_id],
                        description=(
                            f"Advisory maintenance recommendation {rec_record.record_id} "
                            f"for {rec_record.machine_id} (does not stop machine)."
                        ),
                        source=EventSource.MAINTENANCE_ENGINE,
                        metadata={"policy_reference": rec_record.policy_reference},
                    )

            elif item.kind == "RISK_CHECK":
                if self._risk_provider is not None:
                    signals = self._risk_provider.query_at_time(
                        machine_ids=machine_id_list,
                        at_time=cur_ts,
                        start_time=start_ts,
                        scenario_id=scenario_id,
                    )
                    returned_ids = set()
                    for sig in signals:
                        returned_ids.add(sig.machine_id)
                        observed_signals.append(sig)
                        if sig.risk_score >= self._risk_warning_threshold:
                            sup_until = alert_suppressed_until.get(sig.machine_id)
                            if (
                                self._config.enable_counterfactual_maintenance_prevention
                                and sup_until is not None
                                and cur_dt <= sup_until
                            ):
                                maint_id = alert_suppression_maint_id[sig.machine_id]
                                maint_done_ev = alert_suppression_maint_done_ev.get(
                                    sig.machine_id
                                )
                                sup_until_ts = format_timestamp(sup_until)
                                suppressed_alerts.append(
                                    SuppressedAlertRecord(
                                        machine_id=sig.machine_id,
                                        timestamp=cur_ts,
                                        time_step=cur_step,
                                        alert_type="RISK_WARNING",
                                        risk_score=sig.risk_score,
                                        maintenance_id=maint_id,
                                        suppressed_until=sup_until_ts,
                                        reason="post_maintenance_alert_suppression",
                                    )
                                )
                                emit_event(
                                    event_type=EventType.ALERT_SUPPRESSED_POST_MAINTENANCE,
                                    timestamp=cur_ts,
                                    machine_id=sig.machine_id,
                                    stage_id=machine_mgr.get(sig.machine_id).config.stage_id,
                                    related_entities=[sig.machine_id, maint_id],
                                    causal_event_ids=[maint_done_ev]
                                    if maint_done_ev
                                    else [],
                                    description=(
                                        f"Post-maintenance alert suppression active on "
                                        f"{sig.machine_id}: risk_score={sig.risk_score:.4f} "
                                        f"preserved without emitting maintenance-triggering alert."
                                    ),
                                    source=EventSource.SIMULATOR,
                                    metadata={
                                        "alert_type": "RISK_WARNING",
                                        "risk_score": sig.risk_score,
                                        "horizon": sig.horizon,
                                        "model_version": sig.model_version,
                                        "signal_source": sig.source,
                                        "maintenance_id": maint_id,
                                        "suppressed_until": sup_until_ts,
                                        "is_counterfactual": True,
                                    },
                                )
                            else:
                                emit_event(
                                    event_type=EventType.RISK_WARNING,
                                    timestamp=cur_ts,
                                    machine_id=sig.machine_id,
                                    stage_id=machine_mgr.get(sig.machine_id).config.stage_id,
                                    related_entities=[sig.machine_id],
                                    description=(
                                        f"Risk signal warning on {sig.machine_id}: "
                                        f"score={sig.risk_score:.4f} (horizon={sig.horizon}h)."
                                    ),
                                    source=EventSource.RISK_SIGNAL,
                                    metadata={
                                        "risk_score": sig.risk_score,
                                        "horizon": sig.horizon,
                                        "model_version": sig.model_version,
                                        "signal_source": sig.source,
                                    },
                                )
                    for mid in machine_id_list:
                        if mid not in returned_ids:
                            missing_risk_observations.append(
                                MissingRiskObservation(
                                    machine_id=mid,
                                    timestamp=cur_ts,
                                    time_step=cur_step,
                                    scenario_id=scenario_id,
                                )
                            )

            elif item.kind == "DISPATCH":
                try_dispatch_ready_operations(cur_dt)

        # Finalize accounting up to end_time
        machine_mgr.finalize_horizon(end_ts, operations_by_id=op_runtimes)
        total_period_hours = max(0.0, hours_between(start_ts, end_ts))

        machine_outputs = machine_mgr.build_outputs(total_period_hours, op_runtimes)

        job_outputs: List[JobOutput] = []
        for job in schedule.jobs:
            jrt = job_runtimes[job.job_id]
            progress = jrt.completed_operations / jrt.total_operations
            delay_h = jrt.delay_hours
            if not jrt.is_completed and jrt.planned_end_time is not None:
                if parse_timestamp(end_ts) > parse_timestamp(jrt.planned_end_time):
                    delay_h = round(
                        max(delay_h, hours_between(jrt.planned_end_time, end_ts)), 6
                    )
            job_outputs.append(
                JobOutput(
                    job_id=jrt.job_id,
                    product_id=jrt.product_id,
                    current_operation_id=jrt.current_operation_id,
                    current_stage_id=jrt.current_stage_id,
                    assigned_machine_id=jrt.assigned_machine_id,
                    job_status=jrt.status,
                    completed=jrt.is_completed,
                    processing_progress=round(progress, 6),
                    completed_operations=jrt.completed_operations,
                    total_operations=jrt.total_operations,
                    planned_end_time=jrt.planned_end_time,
                    delay_hours=delay_h,
                    delay_reasons=list(jrt.delay_reasons),
                    completion_timestamp=jrt.actual_completion_time,
                )
            )

        material_outputs = material_tracker.build_outputs()
        planned_exec_count = sum(
            1 for rec in maint_mgr.all_records() if rec.status.value == "EXECUTED"
        )
        metrics = compute_production_metrics(
            start_time=start_ts,
            end_time=end_ts,
            machines=machine_outputs,
            jobs=job_outputs,
            events=events,
            planned_maintenance_executions=planned_exec_count,
            unexpected_failure_count=unexpected_failure_count,
            suppressed_failure_count=len(suppressed_failures),
            suppressed_alert_count=len(suppressed_alerts),
        )

        all_completed = all(j.completed for j in job_outputs)
        exec_status = "COMPLETED" if all_completed else "COMPLETED_HORIZON_REACHED"

        metadata = ScenarioMetadata(
            scenario_id=scenario_id,
            strategy_name=strategy_name,
            scenario_configuration=scenario_configuration or {},
            initial_conditions={
                "machine_count": len(self._config.machines),
                "stage_count": len(self._config.stages),
                "job_count": len(schedule.jobs),
                "schedule_id": schedule.schedule_id,
                "source_adapter": schedule.source_adapter,
                "restart_policy": self._config.restart_policy.value,
                "counterfactual_maintenance_prevention": self._config.enable_counterfactual_maintenance_prevention,
            },
            random_seed=random_seed,
            start_time=start_ts,
            end_time=end_ts,
            simulation_period_hours=round(total_period_hours, 6),
            execution_status=exec_status,
            notes=[
                "Metrics derived strictly from discrete simulation events.",
                "Job delay_hours measures schedule-relative end deviation unless due_time is specified.",
            ],
        )

        return SimulationResult(
            scenario_metadata=metadata,
            production_config=self._config,
            machines=machine_outputs,
            jobs=job_outputs,
            materials=material_outputs,
            events=events,
            metrics=metrics,
            risk_signals_observed=observed_signals,
            missing_risk_observations=missing_risk_observations,
            suppressed_failures=suppressed_failures,
            suppressed_alerts=suppressed_alerts,
            maintenance_records=[r.model_dump() for r in maint_mgr.all_records()],
        )
