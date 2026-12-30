
from datetime import datetime
from uuid import uuid4
import math

from core.contracts import MaintenanceDecision


TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"


def _format_timestamp(value: str | datetime) -> str:
    """Validate and normalize timezone-naive timestamps."""

    if isinstance(value, str):
        if not value.strip():
            raise ValueError("Timestamp cannot be empty.")

        try:
            value = datetime.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValueError("Invalid timestamp.") from exc

    if not isinstance(value, datetime):
        raise TypeError("Timestamp must be a datetime or ISO string.")

    if value.tzinfo is not None:
        raise ValueError("Timestamps must be timezone-naive.")

    return value.replace(microsecond=0).strftime(TIMESTAMP_FORMAT)


def _validate_future_time(
    future_time: str,
    reference_time: str,
    field_name: str,
) -> None:
    """Ensure a planned time is strictly after the reference time."""

    future = datetime.strptime(future_time, TIMESTAMP_FORMAT)
    reference = datetime.strptime(reference_time, TIMESTAMP_FORMAT)

    if future <= reference:
        raise ValueError(
            f"{field_name} must be after the decision time."
        )


def process_maintenance_decision(
    recommendation: dict,
    decision: MaintenanceDecision | dict,
    scheduled_start_time: str | datetime | None = None,
) -> dict:
    """
    Process an operator's maintenance decision.

    APPROVE: Creates a simulator-compatible maintenance window.
    REJECT: Records rejection without scheduling.
    DEFER: Records a future deferred start time.

    This handler never executes maintenance automatically.
    """

    if not isinstance(recommendation, dict):
        raise TypeError("Recommendation must be a dictionary.")

    required_fields = (
        "recommendation_id",
        "machine_id",
        "recommended_duration_hours",
        "policy_reference",
        "status",
    )

    for field in required_fields:
        if field not in recommendation:
            raise ValueError(
                f"Recommendation is missing required field: {field}"
            )

    if recommendation["status"] != "RECOMMENDED":
        raise ValueError(
            "Only RECOMMENDED maintenance items can be processed."
        )

    for field in ("recommendation_id", "machine_id", "policy_reference"):
        if not isinstance(recommendation[field], str) or not recommendation[field].strip():
            raise ValueError(f"{field} must be a non-empty string.")

    duration = recommendation["recommended_duration_hours"]

    if (
        isinstance(duration, bool)
        or not isinstance(duration, (int, float))
        or not math.isfinite(duration)
        or duration <= 0
    ):
        raise ValueError("Recommendation duration must be positive.")

    validated_decision = MaintenanceDecision.model_validate(decision)

    if (
        validated_decision.recommendation_id
        != recommendation["recommendation_id"]
    ):
        raise ValueError("Recommendation ID mismatch.")

    if validated_decision.machine_id != recommendation["machine_id"]:
        raise ValueError("Machine ID mismatch.")

    decided_at = _format_timestamp(validated_decision.decided_at)

    result = {
        "recommendation_id": recommendation["recommendation_id"],
        "machine_id": recommendation["machine_id"],
        "decision": validated_decision.decision,
        "decided_at": decided_at,
        "operator_note": validated_decision.operator_note,
        "scheduled_maintenance": None,
        "deferred_start_time": None,
    }

    if validated_decision.decision == "reject":

        if scheduled_start_time is not None:
            raise ValueError(
                "Rejected recommendations cannot have a scheduled time."
            )

        result["status"] = "REJECTED"
        return result

    if validated_decision.decision == "defer":

        if scheduled_start_time is not None:
            raise ValueError(
                "Deferred recommendations cannot be scheduled immediately."
            )

        deferred_time = _format_timestamp(
            validated_decision.deferred_start_time
        )

        _validate_future_time(
            deferred_time,
            decided_at,
            "Deferred start time",
        )

        result["status"] = "DEFERRED"
        result["deferred_start_time"] = deferred_time
        return result

    if scheduled_start_time is None:
        raise ValueError(
            "An explicit scheduled_start_time is required for approval."
        )

    scheduled_time = _format_timestamp(scheduled_start_time)

    _validate_future_time(
        scheduled_time,
        decided_at,
        "Scheduled start time",
    )

    window = {
        "maintenance_id": f"MNT-{uuid4().hex[:12].upper()}",
        "machine_id": recommendation["machine_id"],
        "scheduled_start_time": scheduled_time,
        "duration_hours": float(duration),
        "recommendation_id": recommendation["recommendation_id"],
        "policy_reference": recommendation["policy_reference"],
    }

    result["status"] = "SCHEDULED"
    result["scheduled_maintenance"] = window

    return result
