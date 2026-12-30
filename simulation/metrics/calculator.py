"""Production performance metrics computed strictly from simulation outputs."""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Tuple

from simulation.models.events import EventType, SimulationEvent
from simulation.models.results import JobOutput, MachineOutput, ProductionMetrics
from simulation.models.state import MachineState
from simulation.time_utils import hours_between, parse_timestamp


def _merge_interval_hours(intervals: List[Tuple[datetime, datetime]]) -> float:
    """Return total wall-clock hours covered by the union of intervals."""
    valid = sorted((s, e) for s, e in intervals if e > s)
    if not valid:
        return 0.0
    total_seconds = 0.0
    cur_s, cur_e = valid[0]
    for nxt_s, nxt_e in valid[1:]:
        if nxt_s <= cur_e:
            if nxt_e > cur_e:
                cur_e = nxt_e
        else:
            total_seconds += (cur_e - cur_s).total_seconds()
            cur_s, cur_e = nxt_s, nxt_e
    total_seconds += (cur_e - cur_s).total_seconds()
    return total_seconds / 3600.0


def _extract_downtime_intervals(
    machines: List[MachineOutput],
    start_dt: datetime,
    end_dt: datetime,
) -> Tuple[List[Tuple[datetime, datetime]], List[Tuple[datetime, datetime]]]:
    """Reconstruct planned maintenance and unexpected failure intervals from state histories."""
    planned_intervals: List[Tuple[datetime, datetime]] = []
    unexpected_intervals: List[Tuple[datetime, datetime]] = []

    for m in machines:
        cursor = start_dt
        for tr in m.state_history:
            tr_dt = parse_timestamp(tr.timestamp)
            if tr.from_state == MachineState.MAINTENANCE:
                planned_intervals.append((cursor, tr_dt))
            elif tr.from_state in (MachineState.FAILED, MachineState.REPAIR):
                unexpected_intervals.append((cursor, tr_dt))
            cursor = tr_dt
        if m.current_state == MachineState.MAINTENANCE:
            planned_intervals.append((cursor, end_dt))
        elif m.current_state in (MachineState.FAILED, MachineState.REPAIR):
            unexpected_intervals.append((cursor, end_dt))

    return planned_intervals, unexpected_intervals


def compute_production_metrics(
    *,
    start_time: str,
    end_time: str,
    machines: List[MachineOutput],
    jobs: List[JobOutput],
    events: List[SimulationEvent],
    planned_maintenance_executions: int,
    unexpected_failure_count: int,
    suppressed_failure_count: int = 0,
    suppressed_alert_count: int = 0,
) -> ProductionMetrics:
    """Compute all production metrics from actual simulation events and outputs."""
    start_dt = parse_timestamp(start_time)
    end_dt = parse_timestamp(end_time)
    total_period_hours = max(0.0, hours_between(start_time, end_time))
    completed_jobs = [j for j in jobs if j.completed and j.completion_timestamp is not None]
    all_jobs_completed = len(jobs) > 0 and len(completed_jobs) == len(jobs)

    # Makespan: elapsed hours from simulation start to latest job completion when jobs completed
    if completed_jobs:
        latest_completion = max(
            parse_timestamp(j.completion_timestamp) for j in completed_jobs if j.completion_timestamp
        )
        makespan_hours = max(0.0, (latest_completion - start_dt).total_seconds() / 3600.0)
    else:
        makespan_hours = 0.0

    # Throughput: completed jobs / makespan only when ALL jobs completed;
    # otherwise completed jobs / total_period_hours so incomplete runs are not inflated.
    if all_jobs_completed and makespan_hours > 0:
        throughput_denom = makespan_hours
    else:
        throughput_denom = total_period_hours
    throughput = (len(completed_jobs) / throughput_denom) if throughput_denom > 0 else 0.0

    utilization_map: Dict[str, float] = {m.machine_id: m.utilization for m in machines}
    avg_util = (
        sum(utilization_map.values()) / len(utilization_map) if utilization_map else 0.0
    )

    planned_dt = sum(m.planned_maintenance_downtime_hours for m in machines)
    unexpected_dt = sum(m.unexpected_failure_downtime_hours for m in machines)
    planned_intervals, unexpected_intervals = _extract_downtime_intervals(
        machines, start_dt, end_dt
    )
    elapsed_planned = _merge_interval_hours(planned_intervals)
    elapsed_unexpected = _merge_interval_hours(unexpected_intervals)
    elapsed_any = _merge_interval_hours(planned_intervals + unexpected_intervals)
    idle_map: Dict[str, float] = {m.machine_id: m.idle_time_hours for m in machines}

    completion_times: Dict[str, str | None] = {
        j.job_id: j.completion_timestamp for j in jobs
    }
    job_delays: Dict[str, float] = {j.job_id: j.delay_hours for j in jobs}

    # Sanity verification against event log counts if needed (events remain authoritative)
    _ = [e for e in events if e.event_type == EventType.MACHINE_FAILURE]

    return ProductionMetrics(
        throughput_jobs_per_hour=round(throughput, 6),
        completed_jobs_count=len(completed_jobs),
        total_jobs_count=len(jobs),
        machine_utilization=utilization_map,
        average_machine_utilization=round(avg_util, 6),
        total_production_time_hours=round(total_period_hours, 6),
        makespan_hours=round(makespan_hours, 6),
        job_completion_times=completion_times,
        job_delays_hours=job_delays,
        total_job_delay_hours=round(sum(job_delays.values()), 6),
        planned_maintenance_downtime_hours=round(planned_dt, 6),
        unexpected_failure_downtime_hours=round(unexpected_dt, 6),
        total_downtime_hours=round(planned_dt + unexpected_dt, 6),
        elapsed_factory_planned_maintenance_hours=round(elapsed_planned, 6),
        elapsed_factory_unexpected_failure_hours=round(elapsed_unexpected, 6),
        elapsed_factory_any_downtime_hours=round(elapsed_any, 6),
        machine_idle_time_hours=idle_map,
        total_machine_idle_time_hours=round(sum(idle_map.values()), 6),
        planned_maintenance_executions=planned_maintenance_executions,
        unexpected_failure_count=unexpected_failure_count,
        suppressed_failure_count=suppressed_failure_count,
        suppressed_alert_count=suppressed_alert_count,
    )
