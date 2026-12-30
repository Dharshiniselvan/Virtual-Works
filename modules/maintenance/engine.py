
from datetime import datetime
from uuid import uuid4

from core.schemas import RiskSignal
from modules.maintenance.policies import MaintenancePolicy
from modules.maintenance.rules import classify_risk, requires_maintenance


TIMESTAMP_FORMAT = "%Y-%m-%d %H:%M:%S"
POLICY_REFERENCE = "kairos_risk_policy_v1"


def _format_timestamp(value: str | datetime) -> str:
    """Validate and normalize a simulator-compatible timestamp."""

    if isinstance(value, datetime):
        if value.tzinfo is not None:
            raise ValueError("Timestamps must be timezone-naive.")
        return value.replace(microsecond=0).strftime(TIMESTAMP_FORMAT)

    if not isinstance(value, str) or not value.strip():
        raise ValueError("evaluated_at must be a valid timestamp.")

    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError as exc:
        raise ValueError("Invalid evaluation timestamp.") from exc

    if parsed.tzinfo is not None:
        raise ValueError("Timestamps must be timezone-naive.")

    return parsed.replace(microsecond=0).strftime(TIMESTAMP_FORMAT)


def generate_recommendations(
    risk_signals: list[RiskSignal],
    policy: MaintenancePolicy | None = None,
    evaluated_at: str | datetime | None = None,
) -> list[dict]:
    """
    Generate advisory maintenance recommendations.

    Only HIGH and CRITICAL risks generate recommendations.
    This function does not schedule or execute maintenance.
    """

    if evaluated_at is None:
        raise ValueError("evaluated_at must be provided explicitly.")

    timestamp = _format_timestamp(evaluated_at)
    active_policy = policy or MaintenancePolicy()

    # Validate and normalize incoming signals.
    validated_signals = [
        RiskSignal.model_validate(signal)
        for signal in risk_signals
    ]

    if not validated_signals:
        return []

    scenario_ids = {signal.scenario_id for signal in validated_signals}

    if len(scenario_ids) != 1:
        raise ValueError("Risk signals must belong to the same scenario.")

    # Keep the highest risk score for each machine.
    highest_risk_by_machine = {}

    for signal in validated_signals:
        current = highest_risk_by_machine.get(signal.machine_id)

        if current is None or signal.risk_score > current.risk_score:
            highest_risk_by_machine[signal.machine_id] = signal

    recommendations = []

    for machine_id, signal in sorted(highest_risk_by_machine.items()):

        risk_level = classify_risk(
            signal.risk_score,
            medium_threshold=active_policy.medium_threshold,
            high_threshold=active_policy.high_threshold,
            critical_threshold=active_policy.critical_threshold,
        )

        if not requires_maintenance(risk_level):
            continue

        duration = active_policy.duration_for(risk_level)

        recommendation = {
            "recommendation_id": f"REC-{uuid4().hex[:12].upper()}",
            "machine_id": machine_id,
            "recommended_at": timestamp,
            "recommended_duration_hours": duration,
            "policy_reference": POLICY_REFERENCE,
            "reason": (
                f"{risk_level.value.upper()} risk detected "
                f"({signal.risk_score:.2f}). "
                f"Model: {signal.model_version}; "
                f"horizon: {signal.horizon}."
            ),
            "status": "RECOMMENDED",
        }

        recommendations.append(recommendation)

    return recommendations
