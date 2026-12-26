"""Target-neutral evaluation scaffolding for the Risk Signal module.

No final prediction target or model metrics are frozen here yet.
These helpers validate outputs, summarize signals (including mock vs. model
counts), and provide a placeholder hook for scikit-learn metrics once the
team agrees on the target.
"""

from __future__ import annotations

import math
import numbers
from typing import Any, Callable, Sequence

import pandas as pd

from .schema import REQUIRED_FIELDS, RiskSignal, VALID_SOURCES, signals_to_dataframe


def _is_non_negative_int_like(value: Any) -> bool:
    if isinstance(value, bool) or value is None:
        return False
    if isinstance(value, numbers.Integral):
        return int(value) >= 0
    if isinstance(value, numbers.Real):
        num = float(value)
        return math.isfinite(num) and num.is_integer() and num >= 0
    return False


def validate_signals_dataframe(df: pd.DataFrame) -> list[str]:
    """Validate a DataFrame of RiskSignal rows and return a list of error messages.

    An empty returned list means the DataFrame satisfies the RiskSignal contract.
    """
    errors: list[str] = []

    missing_columns = [col for col in REQUIRED_FIELDS if col not in df.columns]
    if missing_columns:
        errors.append(f"Missing required columns: {missing_columns}")
        return errors

    if df.empty:
        errors.append("RiskSignal DataFrame is empty.")
        return errors

    # Check non-empty string identifier fields.
    for col in ("machine_id", "scenario_id", "model_version"):
        invalid_mask = df[col].isna() | ~df[col].apply(
            lambda value: isinstance(value, str) and bool(value.strip())
        )
        if invalid_mask.any():
            errors.append(
                f"Column '{col}' contains empty or non-string values "
                f"at {int(invalid_mask.sum())} row(s)."
            )

    # Check risk_score is numeric, non-null, and in [0.0, 1.0].
    scores = pd.to_numeric(df["risk_score"], errors="coerce")
    if df["risk_score"].apply(lambda value: isinstance(value, bool)).any():
        errors.append("Column 'risk_score' must not contain boolean values.")
    elif scores.isna().any():
        errors.append("Column 'risk_score' contains missing or non-numeric values.")
    elif ((scores < 0.0) | (scores > 1.0)).any():
        errors.append("Column 'risk_score' contains values outside [0.0, 1.0].")

    # Check time_step is a non-negative integer.
    bad_steps = ~df["time_step"].apply(_is_non_negative_int_like)
    if bad_steps.any():
        errors.append("Column 'time_step' must contain only non-negative integers.")

    # Check optional horizon column when present.
    if "horizon" in df.columns:
        bad_horizon = df["horizon"].apply(
            lambda value: False if pd.isna(value) else not _is_non_negative_int_like(value)
        )
        if bad_horizon.any():
            errors.append(
                "Column 'horizon' must contain only non-negative integers or null."
            )

    # Check source labels.
    invalid_sources = ~df["source"].isin(VALID_SOURCES)
    if invalid_sources.any():
        bad_values = sorted({str(v) for v in df.loc[invalid_sources, "source"].tolist()})
        errors.append(
            f"Column 'source' must only contain {VALID_SOURCES}; found {bad_values}."
        )

    return errors


def summarize_signals(signals: Sequence[RiskSignal] | pd.DataFrame) -> dict[str, Any]:
    """Return a simple, target-neutral summary of a batch of risk signals."""
    df = signals if isinstance(signals, pd.DataFrame) else signals_to_dataframe(signals)

    errors = validate_signals_dataframe(df)
    if errors:
        raise ValueError(f"Invalid RiskSignal data: {'; '.join(errors)}")

    scores = df["risk_score"].astype(float)
    source_counts = {
        str(source): int(count)
        for source, count in df["source"].value_counts().sort_index().items()
    }

    return {
        "count": int(len(df)),
        "machines": sorted(df["machine_id"].unique().tolist()),
        "scenarios": sorted(df["scenario_id"].unique().tolist()),
        "min_risk_score": float(scores.min()),
        "max_risk_score": float(scores.max()),
        "mean_risk_score": round(float(scores.mean()), 4),
        "source_counts": source_counts,
        "is_mock_only": set(source_counts.keys()) == {"mock"},
    }


def evaluate_against_labels(
    y_true: Sequence[float],
    y_score: Sequence[float],
    metric_fn: Callable[[Sequence[float], Sequence[float]], float] | None = None,
) -> dict[str, Any]:
    """Placeholder hook for scoring risk predictions once the target is finalized.

    Pass a scikit-learn metric function (for example ``brier_score_loss``) as
    ``metric_fn`` to compute a score without hardcoding target-specific metrics
    before the team agrees on the final prediction target.
    """
    if len(y_true) != len(y_score):
        raise ValueError(
            f"y_true and y_score must have the same length, got {len(y_true)} and {len(y_score)}."
        )
    if len(y_true) == 0:
        raise ValueError("y_true and y_score must not be empty.")
    for score in y_score:
        if isinstance(score, bool) or not isinstance(score, numbers.Real):
            raise ValueError("All y_score values must be numbers between 0.0 and 1.0.")
        num = float(score)
        if not math.isfinite(num) or not (0.0 <= num <= 1.0):
            raise ValueError(f"All y_score values must be in [0.0, 1.0], got {score}.")

    if metric_fn is None:
        raise NotImplementedError(
            "Target-specific metrics are not finalized yet. "
            "Pass a scikit-learn metric_fn once the team agrees on the target."
        )

    return {
        "metric": getattr(metric_fn, "__name__", "custom_metric"),
        "value": float(metric_fn(y_true, y_score)),
        "sample_count": len(y_true),
    }
