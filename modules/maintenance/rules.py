
from enum import Enum

import math
class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


def validate_risk_score(risk_score: float) -> None:
    """Validate a machine risk score between 0 and 1."""
    if not math.isfinite(risk_score):
        raise ValueError("Risk score must be finite.")
    if isinstance(risk_score, bool) or not isinstance(
        risk_score, (int, float)
    ):
        raise TypeError("Risk score must be a number.")

    if not 0 <= risk_score <= 1:
        raise ValueError("Risk score must be between 0 and 1.")


def classify_risk(
    risk_score: float,
    medium_threshold: float = 0.30,
    high_threshold: float = 0.50,
    critical_threshold: float = 0.75,
) -> RiskLevel:
    """Classify risk using configurable thresholds."""

    validate_risk_score(risk_score)

    thresholds = (
        medium_threshold,
        high_threshold,
        critical_threshold,
    )

    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        for value in thresholds
    ):
        raise TypeError("Risk thresholds must be numeric.")

    if not (
        0 <= medium_threshold
        < high_threshold
        < critical_threshold
        <= 1
    ):
        raise ValueError(
            "Thresholds must satisfy: "
            "0 <= medium < high < critical <= 1."
        )

    if risk_score >= critical_threshold:
        return RiskLevel.CRITICAL

    if risk_score >= high_threshold:
        return RiskLevel.HIGH

    if risk_score >= medium_threshold:
        return RiskLevel.MEDIUM

    return RiskLevel.LOW


def requires_maintenance(risk_level: RiskLevel) -> bool:
    """Determine whether a risk level requires a recommendation."""

    return risk_level in (
        RiskLevel.HIGH,
        RiskLevel.CRITICAL,
    )
