"""Data contract for the KAIROS Risk Signal module.

This schema is intentionally target-neutral: it represents a normalized
machine risk signal without locking in the final prediction target.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
import numbers
from typing import Any, Literal, Mapping, Optional, Sequence

import pandas as pd

SourceType = Literal["mock", "model"]

VALID_SOURCES: tuple[str, ...] = ("mock", "model")

REQUIRED_FIELDS: tuple[str, ...] = (
    "machine_id",
    "risk_score",
    "time_step",
    "scenario_id",
    "source",
    "model_version",
)

ALL_FIELDS: tuple[str, ...] = (
    "machine_id",
    "risk_score",
    "time_step",
    "scenario_id",
    "horizon",
    "source",
    "model_version",
)


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _require_non_negative_int(value: Any, field_name: str) -> int:
    # In Python, bool is a subclass of int, so reject booleans explicitly.
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise ValueError(f"{field_name} must be an integer.")
    int_value = int(value)
    if int_value < 0:
        raise ValueError(f"{field_name} must be >= 0, got {int_value}.")
    return int_value


def _require_risk_score(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError("risk_score must be a number between 0 and 1.")
    score = float(value)
    if not math.isfinite(score) or score < 0.0 or score > 1.0:
        raise ValueError(f"risk_score must be between 0.0 and 1.0, got {value}.")
    return score


@dataclass(frozen=True)
class RiskSignal:
    """Single risk signal emitted for one machine at one time step.

    Attributes:
        machine_id: Stable machine identifier.
        risk_score: Normalized risk score in [0.0, 1.0].
        time_step: Non-negative discrete time step index.
        scenario_id: Identifier of the scenario this signal belongs to.
        source: Provenance label ("mock" for synthetic values, "model" for ML output).
        model_version: Version label for the generator or model (e.g. "mock-v0").
        horizon: Optional non-negative prediction horizon in time steps.
    """

    machine_id: str
    risk_score: float
    time_step: int
    scenario_id: str
    source: SourceType
    model_version: str
    horizon: Optional[int] = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "machine_id", _require_non_empty_str(self.machine_id, "machine_id")
        )
        object.__setattr__(self, "risk_score", _require_risk_score(self.risk_score))
        object.__setattr__(
            self, "time_step", _require_non_negative_int(self.time_step, "time_step")
        )
        object.__setattr__(
            self, "scenario_id", _require_non_empty_str(self.scenario_id, "scenario_id")
        )
        if self.horizon is not None:
            object.__setattr__(
                self, "horizon", _require_non_negative_int(self.horizon, "horizon")
            )
        if self.source not in VALID_SOURCES:
            raise ValueError(
                f"source must be one of {VALID_SOURCES}, got {self.source!r}."
            )
        object.__setattr__(
            self,
            "model_version",
            _require_non_empty_str(self.model_version, "model_version"),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert this RiskSignal into a plain dictionary for handoff or JSON export."""
        return {
            "machine_id": self.machine_id,
            "risk_score": self.risk_score,
            "time_step": self.time_step,
            "scenario_id": self.scenario_id,
            "horizon": self.horizon,
            "source": self.source,
            "model_version": self.model_version,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RiskSignal":
        """Create a validated RiskSignal from a dictionary."""
        missing = [field for field in REQUIRED_FIELDS if field not in data]
        if missing:
            raise ValueError(f"Missing required RiskSignal fields: {missing}")

        raw_horizon = data.get("horizon")
        # Treat pandas NaN/NA as None when converting rows from a DataFrame.
        if raw_horizon is not None and pd.isna(raw_horizon):
            raw_horizon = None

        return cls(
            machine_id=data["machine_id"],
            risk_score=data["risk_score"],
            time_step=data["time_step"],
            scenario_id=data["scenario_id"],
            horizon=raw_horizon,
            source=data["source"],
            model_version=data["model_version"],
        )


def signals_to_dataframe(signals: Sequence[RiskSignal]) -> pd.DataFrame:
    """Convert a sequence of RiskSignal objects into a pandas DataFrame."""
    rows = [signal.to_dict() for signal in signals]
    return pd.DataFrame(rows, columns=list(ALL_FIELDS))


def dataframe_to_signals(df: pd.DataFrame) -> list[RiskSignal]:
    """Convert a pandas DataFrame into a list of validated RiskSignal objects."""
    missing = [field for field in REQUIRED_FIELDS if field not in df.columns]
    if missing:
        raise ValueError(f"Missing required RiskSignal columns: {missing}")

    signals: list[RiskSignal] = []
    for record in df.to_dict(orient="records"):
        # Ensure numpy integer scalars from pandas become plain Python ints.
        if record.get("time_step") is not None and not pd.isna(record["time_step"]):
            if isinstance(record["time_step"], float) and record["time_step"].is_integer():
                record["time_step"] = int(record["time_step"])
        raw_horizon = record.get("horizon")
        if raw_horizon is not None and not pd.isna(raw_horizon):
            if isinstance(raw_horizon, float) and raw_horizon.is_integer():
                record["horizon"] = int(raw_horizon)
        signals.append(RiskSignal.from_dict(record))
    return signals
