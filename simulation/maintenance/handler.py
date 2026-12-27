"""Maintenance recommendation, schedule, and execution tracking (Section 7).

Key rules enforced:
1. Recommendations (``RECOMMENDED``) alone NEVER stop a machine.
2. Only scheduled maintenance (``SCHEDULED``) causes planned downtime.
3. Planned maintenance downtime is recorded separately from unexpected failure downtime.
4. Historical Replay Limitation: simulated maintenance does NOT alter future
   recorded sensor telemetry, risk scores, or historical failure labels, and
   must never claim to have prevented a recorded historical failure.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from simulation.models.state import MaintenanceStatus
from simulation.time_utils import format_timestamp, hours_between

DEFAULT_SERVICED_COMPONENTS: tuple[str, ...] = ("comp1", "comp2", "comp3", "comp4")
DEFAULT_PREVENTION_WINDOW_HOURS: float = 24.0


HISTORICAL_REPLAY_LIMITATION_NOTE = (
    "Historical replay limitation: simulated maintenance interventions do not modify "
    "recorded future sensor telemetry, risk signals, or ground-truth historical failure "
    "timestamps in Azure PdM. Simulated maintenance records planned intervention downtime "
    "without claiming real-world failure prevention."
)

COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE = (
    "Counterfactual simulation assumption: executed preventive maintenance servicing "
    "the matching machine and failed component completed strictly prior to the recorded "
    "failure within the configured prevention window suppressed this failure within "
    "this simulation run only; does not alter historical CSVs, telemetry, risk scores, "
    "or prove real-world failure prevention."
)


class MaintenanceRecommendation(BaseModel):
    """Advisory recommendation from an external Maintenance Decision Engine."""

    model_config = ConfigDict(extra="forbid")

    recommendation_id: str = Field(..., min_length=1)
    machine_id: str = Field(..., min_length=1)
    recommended_at: str = Field(..., min_length=1)
    recommended_duration_hours: float = Field(..., gt=0.0)
    policy_reference: str = Field(default="unspecified_policy")
    reason: str = Field(default="maintenance_recommended")
    status: MaintenanceStatus = MaintenanceStatus.RECOMMENDED


class ScheduledMaintenanceWindow(BaseModel):
    """Explicit planned maintenance window included in the active schedule."""

    model_config = ConfigDict(extra="forbid")

    maintenance_id: str = Field(..., min_length=1)
    machine_id: str = Field(..., min_length=1)
    scheduled_start_time: str = Field(..., min_length=1)
    duration_hours: Optional[float] = Field(
        default=None,
        gt=0.0,
        description=(
            "Optional window duration in hours; when omitted, inherits "
            "ProductionConfig.default_maintenance_duration_hours."
        ),
    )
    recommendation_id: Optional[str] = None
    serviced_components: List[str] = Field(
        default_factory=lambda: list(DEFAULT_SERVICED_COMPONENTS),
        description=(
            "Explicit list of machine components serviced by this preventive maintenance "
            "(Round 1 default covers all four Azure PdM components: comp1..comp4)."
        ),
    )
    prevention_window_hours: Optional[float] = Field(
        default=None,
        gt=0.0,
        description="Optional override for counterfactual prevention window in hours.",
    )
    policy_reference: str = Field(default="schedule_plan")
    preempt_running_operation: bool = Field(
        default=False,
        description="If False, wait until an active operation finishes before starting maintenance.",
    )

    @field_validator("serviced_components")
    @classmethod
    def _validate_serviced_components(cls, value: List[str]) -> List[str]:
        cleaned = [c.strip() for c in value if c and c.strip()]
        if not cleaned:
            raise ValueError("serviced_components must contain at least one component.")
        if len(set(cleaned)) != len(cleaned):
            raise ValueError("serviced_components must not contain duplicates.")
        return cleaned


class MaintenanceRecord(BaseModel):
    """Tracked lifecycle record for a maintenance recommendation or scheduled window."""

    model_config = ConfigDict(extra="forbid")

    record_id: str
    machine_id: str
    status: MaintenanceStatus
    timestamp: str
    duration_hours: float = Field(..., gt=0.0)
    actual_start_time: Optional[str] = None
    actual_end_time: Optional[str] = None
    serviced_components: List[str] = Field(default_factory=list)
    recommendation_id: Optional[str] = None
    policy_reference: str
    reason: str
    simulated_action: bool = True
    historical_replay_note: str = HISTORICAL_REPLAY_LIMITATION_NOTE


class MaintenanceManager:
    """Tracks RECOMMENDED, SCHEDULED, and EXECUTED maintenance records."""

    def __init__(self) -> None:
        self._records: Dict[str, MaintenanceRecord] = {}
        self._scheduled_windows: Dict[str, ScheduledMaintenanceWindow] = {}

    def register_recommendation(
        self, rec: MaintenanceRecommendation
    ) -> MaintenanceRecord:
        """Record a recommendation without scheduling or stopping any machine."""
        record = MaintenanceRecord(
            record_id=rec.recommendation_id,
            machine_id=rec.machine_id,
            status=MaintenanceStatus.RECOMMENDED,
            timestamp=format_timestamp(rec.recommended_at),
            duration_hours=rec.recommended_duration_hours,
            policy_reference=rec.policy_reference,
            reason=rec.reason,
        )
        self._records[record.record_id] = record
        return record

    def register_scheduled(
        self,
        window: ScheduledMaintenanceWindow,
        *,
        default_duration_hours: Optional[float] = None,
    ) -> MaintenanceRecord:
        """Register a scheduled maintenance window eligible to cause planned downtime."""
        ts = format_timestamp(window.scheduled_start_time)
        resolved_duration = (
            window.duration_hours
            if window.duration_hours is not None
            else default_duration_hours
        )
        if resolved_duration is None or resolved_duration <= 0:
            raise ValueError(
                f"ScheduledMaintenanceWindow {window.maintenance_id!r} has no valid duration_hours."
            )
        normalized = window.model_copy(
            update={"scheduled_start_time": ts, "duration_hours": float(resolved_duration)}
        )
        self._scheduled_windows[normalized.maintenance_id] = normalized
        record = MaintenanceRecord(
            record_id=normalized.maintenance_id,
            machine_id=normalized.machine_id,
            status=MaintenanceStatus.SCHEDULED,
            timestamp=ts,
            duration_hours=float(resolved_duration),
            serviced_components=list(normalized.serviced_components),
            recommendation_id=normalized.recommendation_id,
            policy_reference=normalized.policy_reference,
            reason="scheduled_maintenance",
        )
        self._records[record.record_id] = record
        return record

    def mark_started(self, maintenance_id: str, actual_start_time: str) -> None:
        if maintenance_id not in self._records:
            raise KeyError(f"Unknown maintenance_id: {maintenance_id!r}")
        self._records[maintenance_id].actual_start_time = format_timestamp(actual_start_time)

    def mark_executed(
        self, maintenance_id: str, actual_end_time: str
    ) -> MaintenanceRecord:
        if maintenance_id not in self._records:
            raise KeyError(f"Unknown maintenance_id: {maintenance_id!r}")
        rec = self._records[maintenance_id]
        rec.status = MaintenanceStatus.EXECUTED
        rec.actual_end_time = format_timestamp(actual_end_time)
        return rec

    def get_window(self, maintenance_id: str) -> ScheduledMaintenanceWindow:
        if maintenance_id not in self._scheduled_windows:
            raise KeyError(f"Unknown scheduled maintenance_id: {maintenance_id!r}")
        return self._scheduled_windows[maintenance_id]

    def all_records(self) -> List[MaintenanceRecord]:
        return list(self._records.values())

    def find_executed_maintenance_for_component(
        self,
        machine_id: str,
        component: str,
        failure_timestamp: str,
        default_prevention_window_hours: float = DEFAULT_PREVENTION_WINDOW_HOURS,
    ) -> Optional[tuple[MaintenanceRecord, float]]:
        """Return executed maintenance covering ``component`` within the prevention window.

        Condition:
            0 < failure_time - maintenance_end_time <= prevention_window_hours
        """
        cleaned_comp = component.strip() if component else ""
        if not cleaned_comp:
            return None
        for rec in self._records.values():
            if rec.status != MaintenanceStatus.EXECUTED:
                continue
            if rec.machine_id != machine_id:
                continue
            if cleaned_comp not in rec.serviced_components:
                continue
            if rec.actual_end_time is None:
                continue
            window_spec = self._scheduled_windows.get(rec.record_id)
            window_hours = (
                window_spec.prevention_window_hours
                if window_spec is not None and window_spec.prevention_window_hours is not None
                else default_prevention_window_hours
            )
            elapsed_since_maint = hours_between(rec.actual_end_time, failure_timestamp)
            if 0.0 < elapsed_since_maint <= window_hours:
                return rec, window_hours
        return None
