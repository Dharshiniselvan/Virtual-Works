"""Model-based RiskSignal prediction helper using the saved Azure PdM model.

Loads the already-trained ``data/model.joblib`` and precomputed
``data/features.csv`` without retraining or modifying the RiskSignal schema.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

import joblib
import pandas as pd

from .schema import RiskSignal, signals_to_dataframe

DEFAULT_MODEL_PATH = Path("data/model.joblib")
DEFAULT_FEATURES_PATH = Path("data/features.csv")
DEFAULT_SAMPLE_OUTPUT_PATH = Path("outputs/sample_signals.csv")
DEFAULT_MODEL_VERSION = "azure-hgb-v1"
DEFAULT_HORIZON = 24
DEFAULT_SCENARIO_ID = "azure-pdm-val"
DEFAULT_SAMPLE_MACHINES: tuple[str, ...] = ("M1", "M2", "M3", "M4", "M5")
DEFAULT_SAMPLE_START = "2015-09-01 00:00:00"
DEFAULT_SAMPLE_HOURS = 48


def parse_machine_id(machine_id: int | str) -> int:
    """Parse a machine identifier like ``'M1'`` or ``1`` into its integer ID."""
    if isinstance(machine_id, bool):
        raise ValueError(f"Invalid machine_id: {machine_id!r}")
    if isinstance(machine_id, int):
        if machine_id <= 0:
            raise ValueError(f"machine_id must be positive, got {machine_id}.")
        return machine_id
    if isinstance(machine_id, str):
        cleaned = machine_id.strip()
        if cleaned.upper().startswith("M") and cleaned[1:].isdigit():
            parsed = int(cleaned[1:])
        elif cleaned.isdigit():
            parsed = int(cleaned)
        else:
            raise ValueError(
                f"Invalid machine_id {machine_id!r}. Expected format like 'M1' or 1."
            )
        if parsed <= 0:
            raise ValueError(f"machine_id must be positive, got {machine_id!r}.")
        return parsed
    raise ValueError(f"Unsupported machine_id type: {type(machine_id).__name__}.")


def format_machine_id(machine_id: int | str) -> str:
    """Format a machine identifier as ``'M<number>'`` (e.g. ``1 -> 'M1'``)."""
    return f"M{parse_machine_id(machine_id)}"


def compute_time_step(
    at_time: str | pd.Timestamp,
    start_time: str | pd.Timestamp | None = None,
) -> int:
    """Return ``time_step`` as whole hours elapsed since ``start_time``."""
    at_ts = pd.Timestamp(at_time)
    start_ts = at_ts if start_time is None else pd.Timestamp(start_time)

    delta_seconds = (at_ts - start_ts).total_seconds()
    if delta_seconds < 0:
        raise ValueError(
            f"at_time ({at_ts}) must not be earlier than start_time ({start_ts})."
        )
    if delta_seconds % 3600 != 0:
        raise ValueError(
            f"Offset between at_time ({at_ts}) and start_time ({start_ts}) "
            "must be a whole number of hours."
        )
    return int(delta_seconds // 3600)


def load_model_artifact(
    model_path: str | Path = DEFAULT_MODEL_PATH,
) -> tuple[Any, list[str]]:
    """Load the saved ``{'model': ..., 'columns': ...}`` artifact from disk."""
    artifact = joblib.load(model_path)
    if not isinstance(artifact, dict) or "model" not in artifact or "columns" not in artifact:
        raise ValueError(
            f"Expected model artifact at {model_path} to contain 'model' and 'columns'."
        )
    return artifact["model"], list(artifact["columns"])


def load_features(
    features_path: str | Path = DEFAULT_FEATURES_PATH,
) -> pd.DataFrame:
    """Load the precomputed feature table with parsed ``datetime`` values."""
    return pd.read_csv(features_path, parse_dates=["datetime"])


def _select_rows_at_time(
    features_df: pd.DataFrame,
    parsed_ids: list[int],
    at_ts: pd.Timestamp,
    skip_missing: bool = False,
) -> pd.DataFrame:
    """Return exactly one row per requested machine at ``at_ts`` in request order."""
    required_cols = {"machineID", "datetime"}
    missing_meta = required_cols - set(features_df.columns)
    if missing_meta:
        raise ValueError(
            f"features_df is missing required columns: {sorted(missing_meta)}"
        )

    subset = features_df[
        (features_df["datetime"] == at_ts) & (features_df["machineID"].isin(parsed_ids))
    ].copy()

    found_ids = set(subset["machineID"].tolist())
    missing_ids = [mid for mid in parsed_ids if mid not in found_ids]
    if missing_ids and not skip_missing:
        labels = [format_machine_id(mid) for mid in missing_ids]
        raise ValueError(
            f"Feature row unavailable at {at_ts} for machine(s): {labels} "
            "(missing machine-hours are never treated as zero risk)."
        )

    if subset.empty:
        return subset

    duplicates = subset[subset.duplicated(subset=["machineID"], keep=False)]
    if not duplicates.empty:
        dup_labels = sorted(
            {format_machine_id(mid) for mid in duplicates["machineID"].tolist()}
        )
        raise ValueError(
            f"Multiple feature rows found at {at_ts} for machine(s): {dup_labels}."
        )

    # Preserve the exact caller-supplied machine order.
    order = {mid: idx for idx, mid in enumerate(parsed_ids)}
    subset["_order"] = subset["machineID"].map(order)
    return subset.sort_values("_order").drop(columns="_order").reset_index(drop=True)


def _prepare_model_matrix(
    rows: pd.DataFrame,
    feature_columns: list[str],
) -> pd.DataFrame:
    """One-hot encode ``model`` and align columns exactly to ``feature_columns``."""
    base_required = [c for c in feature_columns if not c.startswith("model_")]
    missing_features = [c for c in base_required if c not in rows.columns]
    if missing_features:
        raise ValueError(
            f"Missing required feature columns for prediction: {missing_features}"
        )

    encoded = pd.get_dummies(rows, columns=["model"]) if "model" in rows.columns else rows.copy()
    return encoded.reindex(columns=feature_columns, fill_value=0)


def predict_risk_signals(
    machine_ids: Sequence[int | str],
    at_time: str | pd.Timestamp,
    start_time: str | pd.Timestamp | None = None,
    scenario_id: str = DEFAULT_SCENARIO_ID,
    *,
    model: Any | None = None,
    feature_columns: Sequence[str] | None = None,
    features_df: pd.DataFrame | None = None,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    features_path: str | Path = DEFAULT_FEATURES_PATH,
    model_version: str = DEFAULT_MODEL_VERSION,
    horizon: int = DEFAULT_HORIZON,
    skip_missing: bool = False,
) -> list[RiskSignal]:
    """Predict ``RiskSignal`` objects for the given machines using only the row at ``at_time``.

    Args:
        machine_ids: Machine IDs such as ``["M1", "M2"]`` or ``[1, 2]``.
        at_time: Timestamp whose single feature row will be scored.
        start_time: Reference timestamp used to compute ``time_step`` (hours since
            ``start_time``). Defaults to ``at_time`` (``time_step = 0``).
        scenario_id: Scenario label placed on each emitted ``RiskSignal``.
        model: Optional preloaded classifier (avoids disk reload in loops/tests).
        feature_columns: Optional ordered feature column list matching ``model``.
        features_df: Optional preloaded features DataFrame.
        model_path: Path to ``model.joblib`` when ``model`` is not supplied.
        features_path: Path to ``features.csv`` when ``features_df`` is not supplied.
        model_version: Model version string placed on each ``RiskSignal``.
        horizon: Prediction horizon in hours placed on each ``RiskSignal``.
        skip_missing: If ``False`` (default), raise ``ValueError`` when a requested
            machine-hour is unavailable. If ``True``, omit unavailable rows.
            Missing machine-hours are **never** returned as zero risk.

    Returns:
        List of validated ``RiskSignal`` objects with ``source="model"``.
    """
    if not machine_ids:
        raise ValueError("machine_ids must not be empty.")

    parsed_ids = [parse_machine_id(mid) for mid in machine_ids]
    if len(set(parsed_ids)) != len(parsed_ids):
        raise ValueError("machine_ids must not contain duplicates.")

    at_ts = pd.Timestamp(at_time)
    time_step = compute_time_step(at_ts, start_time=start_time)

    if (model is None) != (feature_columns is None):
        raise ValueError("Pass both 'model' and 'feature_columns', or neither.")
    if model is None:
        model, cols = load_model_artifact(model_path)
    else:
        cols = list(feature_columns)  # type: ignore[arg-type]

    df = load_features(features_path) if features_df is None else features_df

    rows = _select_rows_at_time(df, parsed_ids, at_ts, skip_missing=skip_missing)
    if rows.empty:
        return []

    X = _prepare_model_matrix(rows, cols)
    probs = model.predict_proba(X)[:, 1]

    signals: list[RiskSignal] = []
    for machine_int, prob in zip(rows["machineID"].tolist(), probs):
        signals.append(
            RiskSignal(
                machine_id=format_machine_id(int(machine_int)),
                risk_score=float(prob),
                time_step=time_step,
                scenario_id=scenario_id,
                horizon=horizon,
                source="model",
                model_version=model_version,
            )
        )
    return signals


def export_sample_signals(
    output_path: str | Path = DEFAULT_SAMPLE_OUTPUT_PATH,
    machine_ids: Sequence[int | str] = DEFAULT_SAMPLE_MACHINES,
    start_time: str | pd.Timestamp = DEFAULT_SAMPLE_START,
    hours: int = DEFAULT_SAMPLE_HOURS,
    scenario_id: str = DEFAULT_SCENARIO_ID,
    model_path: str | Path = DEFAULT_MODEL_PATH,
    features_path: str | Path = DEFAULT_FEATURES_PATH,
) -> pd.DataFrame:
    """Generate and save a small CSV of real model RiskSignals for teammates."""
    if isinstance(hours, bool) or not isinstance(hours, int) or hours <= 0:
        raise ValueError(f"hours must be a positive integer, got {hours!r}.")

    model, cols = load_model_artifact(model_path)
    features_df = load_features(features_path)
    start_ts = pd.Timestamp(start_time)

    all_signals: list[RiskSignal] = []
    for hour in range(hours):
        at_ts = start_ts + pd.Timedelta(hours=hour)
        all_signals.extend(
            predict_risk_signals(
                machine_ids=machine_ids,
                at_time=at_ts,
                start_time=start_ts,
                scenario_id=scenario_id,
                model=model,
                feature_columns=cols,
                features_df=features_df,
                skip_missing=True,
            )
        )

    out_df = signals_to_dataframe(all_signals)
    target_path = Path(output_path)
    target_path.parent.mkdir(parents=True, exist_ok=True)
    out_df.to_csv(target_path, index=False)
    return out_df


def main() -> None:
    out_df = export_sample_signals()
    print(f"Saved sample signals to: {DEFAULT_SAMPLE_OUTPUT_PATH}")
    print(f"Rows: {len(out_df)} | Columns: {list(out_df.columns)}")
    print(
        f"Machines: {out_df['machine_id'].unique().tolist()} | "
        f"time_step range: {out_df['time_step'].min()}..{out_df['time_step'].max()}"
    )
    print(
        f"source values: {out_df['source'].unique().tolist()} | "
        f"horizon: {out_df['horizon'].unique().tolist()} | "
        f"model_version: {out_df['model_version'].unique().tolist()}"
    )
    print(f"Risk score range: {out_df['risk_score'].min():.6f} .. {out_df['risk_score'].max():.6f}")
    expected_rows = len(DEFAULT_SAMPLE_MACHINES) * DEFAULT_SAMPLE_HOURS
    if len(out_df) < expected_rows:
        print(
            f"Note: {expected_rows - len(out_df)} machine-hour row(s) had no feature row "
            "(for example, failure timestamps dropped by labels.py) and were omitted."
        )
    print("\nFirst 10 rows:")
    print(out_df.head(10).to_string(index=False))


if __name__ == "__main__":
    main()
