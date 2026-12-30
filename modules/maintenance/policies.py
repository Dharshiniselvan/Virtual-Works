import math
from dataclasses import dataclass

from modules.maintenance.rules import RiskLevel


@dataclass(frozen=True)
class MaintenancePolicy:
    """Configurable thresholds and maintenance planning defaults."""

    medium_threshold: float = 0.30
    high_threshold: float = 0.50
    critical_threshold: float = 0.75

    default_duration_hours: float = 4.0
    urgent_duration_hours: float = 6.0

    def __post_init__(self):
        thresholds = (
            self.medium_threshold,
            self.high_threshold,
            self.critical_threshold,
        )

        if any(
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            for value in thresholds
        ):
            raise TypeError("Risk thresholds must be numeric.")

        if not (
            0 <= self.medium_threshold
            < self.high_threshold
            < self.critical_threshold
            <= 1
        ):
            raise ValueError("Invalid maintenance risk thresholds.")

        for value in (
            self.default_duration_hours,
            self.urgent_duration_hours,
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
               or not math.isfinite(value)
                or value <= 0
            ):
                raise ValueError(
                    "Maintenance durations must be positive numbers."
                )

        if self.urgent_duration_hours < self.default_duration_hours:
            raise ValueError(
                "Urgent duration cannot be shorter than default duration."
            )

    def duration_for(self, risk_level: RiskLevel) -> float:
        """Return the initial planning duration for a risk level."""

        if risk_level == RiskLevel.CRITICAL:
            return self.urgent_duration_hours

        if risk_level == RiskLevel.HIGH:
            return self.default_duration_hours

        raise ValueError(
            "Maintenance duration is only assigned to HIGH or CRITICAL risk."
        )
