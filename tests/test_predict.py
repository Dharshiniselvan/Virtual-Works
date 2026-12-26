"""Unit tests for risk_signal.predict (runs without the data/ folder)."""

from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import pytest

from risk_signal.predict import (
    DEFAULT_HORIZON,
    DEFAULT_MODEL_VERSION,
    compute_time_step,
    export_sample_signals,
    format_machine_id,
    parse_machine_id,
    predict_risk_signals,
)
from risk_signal.schema import ALL_FIELDS, RiskSignal


class _DummyRiskModel:
    """Tiny picklable model stub returning sigmoid-like score from ``volt``."""

    def __init__(self, expected_columns: list[str]) -> None:
        self.expected_columns = expected_columns
        self.seen_columns: list[str] | None = None

    def predict_proba(self, X: pd.DataFrame) -> np.ndarray:
        self.seen_columns = list(X.columns)
        assert self.seen_columns == self.expected_columns
        # Scale volt in [0, 100] into [0.0, 1.0] deterministically.
        p1 = np.clip(X["volt"].to_numpy(dtype=float) / 100.0, 0.0, 1.0)
        return np.column_stack([1.0 - p1, p1])


def _make_sample_features() -> pd.DataFrame:
    rows = []
    start = pd.Timestamp("2015-09-01 00:00:00")
    # 3 hours, 2 machines with distinct models and distinct volt per hour
    for hour in range(3):
        ts = start + pd.Timedelta(hours=hour)
        rows.append(
            {
                "datetime": ts,
                "machineID": 1,
                "volt": 10.0 + hour * 20.0,
                "age": 5,
                "model": "model1",
            }
        )
        rows.append(
            {
                "datetime": ts,
                "machineID": 2,
                "volt": 25.0 + hour * 30.0,
                "age": 10,
                "model": "model2",
            }
        )
    return pd.DataFrame(rows)


FEATURE_COLUMNS = ["volt", "age", "model_model1", "model_model2", "model_model3"]


def test_machine_id_parsing_and_formatting() -> None:
    assert parse_machine_id(1) == 1
    assert parse_machine_id("M1") == 1
    assert parse_machine_id("m12") == 12
    assert parse_machine_id("7") == 7
    assert format_machine_id(1) == "M1"
    assert format_machine_id("m5") == "M5"

    for bad in [0, -1, True, "", "X1", "M0", "M-2", "abc"]:
        with pytest.raises(ValueError):
            parse_machine_id(bad)  # type: ignore[arg-type]


def test_compute_time_step() -> None:
    assert compute_time_step("2015-09-01 00:00:00") == 0
    assert compute_time_step("2015-09-01 05:00:00", "2015-09-01 00:00:00") == 5
    assert compute_time_step("2015-09-03 00:00:00", "2015-09-01 00:00:00") == 48

    with pytest.raises(ValueError, match="earlier"):
        compute_time_step("2015-09-01 00:00:00", "2015-09-01 01:00:00")
    with pytest.raises(ValueError, match="whole number of hours"):
        compute_time_step("2015-09-01 00:30:00", "2015-09-01 00:00:00")


def test_predict_returns_schema_compliant_signals_and_order() -> None:
    model = _DummyRiskModel(FEATURE_COLUMNS)
    features_df = _make_sample_features()

    signals = predict_risk_signals(
        machine_ids=["M2", 1],
        at_time="2015-09-01 02:00:00",
        start_time="2015-09-01 00:00:00",
        scenario_id="unit-test-scenario",
        model=model,
        feature_columns=FEATURE_COLUMNS,
        features_df=features_df,
    )

    assert len(signals) == 2
    assert all(isinstance(s, RiskSignal) for s in signals)
    assert [s.machine_id for s in signals] == ["M2", "M1"]
    assert [s.time_step for s in signals] == [2, 2]
    assert all(s.source == "model" for s in signals)
    assert all(s.horizon == DEFAULT_HORIZON == 24 for s in signals)
    assert all(s.model_version == DEFAULT_MODEL_VERSION == "azure-hgb-v1" for s in signals)
    assert all(s.scenario_id == "unit-test-scenario" for s in signals)
    # Only hour 2 rows used: M2 volt=85 -> 0.85, M1 volt=50 -> 0.50
    assert signals[0].risk_score == pytest.approx(0.85)
    assert signals[1].risk_score == pytest.approx(0.50)


def test_predict_uses_only_exact_time_row_and_aligns_one_hot_columns() -> None:
    model = _DummyRiskModel(FEATURE_COLUMNS)
    features_df = _make_sample_features()

    # Corrupt both past and future rows for machine 1; prediction at hour 1 must not change.
    features_df.loc[
        (features_df["machineID"] == 1)
        & (features_df["datetime"] != pd.Timestamp("2015-09-01 01:00:00")),
        "volt",
    ] = 99.0

    signals = predict_risk_signals(
        machine_ids=["M1"],
        at_time="2015-09-01 01:00:00",
        start_time="2015-09-01 00:00:00",
        model=model,
        feature_columns=FEATURE_COLUMNS,
        features_df=features_df,
    )

    assert len(signals) == 1
    assert signals[0].machine_id == "M1"
    assert signals[0].time_step == 1
    assert signals[0].risk_score == pytest.approx(0.30)
    assert model.seen_columns == FEATURE_COLUMNS


def test_predict_error_cases() -> None:
    model = _DummyRiskModel(FEATURE_COLUMNS)
    features_df = _make_sample_features()

    with pytest.raises(ValueError, match="empty"):
        predict_risk_signals(
            [], "2015-09-01 00:00:00",
            model=model, feature_columns=FEATURE_COLUMNS, features_df=features_df,
        )

    with pytest.raises(ValueError, match="duplicates"):
        predict_risk_signals(
            ["M1", 1], "2015-09-01 00:00:00",
            model=model, feature_columns=FEATURE_COLUMNS, features_df=features_df,
        )

    with pytest.raises(ValueError, match="No feature row"):
        predict_risk_signals(
            ["M1", "M3"], "2015-09-01 00:00:00",
            model=model, feature_columns=FEATURE_COLUMNS, features_df=features_df,
        )

    dup_df = pd.concat([features_df, features_df.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError, match="Multiple feature rows"):
        predict_risk_signals(
            ["M1"], "2015-09-01 00:00:00",
            model=model, feature_columns=FEATURE_COLUMNS, features_df=dup_df,
        )

    bad_cols_df = features_df.drop(columns=["age"])
    with pytest.raises(ValueError, match="Missing required feature columns"):
        predict_risk_signals(
            ["M1"], "2015-09-01 00:00:00",
            model=model, feature_columns=FEATURE_COLUMNS, features_df=bad_cols_df,
        )


def test_predict_skip_missing_omits_absent_rows() -> None:
    model = _DummyRiskModel(FEATURE_COLUMNS)
    features_df = _make_sample_features()

    signals = predict_risk_signals(
        ["M2", "M99", "M1"],
        "2015-09-01 00:00:00",
        model=model,
        feature_columns=FEATURE_COLUMNS,
        features_df=features_df,
        skip_missing=True,
    )
    assert [s.machine_id for s in signals] == ["M2", "M1"]

    empty = predict_risk_signals(
        ["M99"],
        "2015-09-01 00:00:00",
        model=model,
        feature_columns=FEATURE_COLUMNS,
        features_df=features_df,
        skip_missing=True,
    )
    assert empty == []


def test_export_sample_signals_round_trip_with_tmp_files(tmp_path: Path) -> None:
    model_path = tmp_path / "model.joblib"
    features_path = tmp_path / "features.csv"
    output_path = tmp_path / "outputs" / "sample_signals.csv"

    joblib.dump(
        {"model": _DummyRiskModel(FEATURE_COLUMNS), "columns": FEATURE_COLUMNS},
        model_path,
    )
    _make_sample_features().to_csv(features_path, index=False)

    out_df = export_sample_signals(
        output_path=output_path,
        machine_ids=["M1", "M2"],
        start_time="2015-09-01 00:00:00",
        hours=3,
        scenario_id="tmp-scenario",
        model_path=model_path,
        features_path=features_path,
    )

    assert output_path.exists()
    loaded = pd.read_csv(output_path)
    assert list(loaded.columns) == list(ALL_FIELDS)
    assert len(loaded) == len(out_df) == 6
    assert sorted(loaded["machine_id"].unique().tolist()) == ["M1", "M2"]
    assert sorted(loaded["time_step"].unique().tolist()) == [0, 1, 2]
    assert (loaded["source"] == "model").all()
    assert (loaded["horizon"] == 24).all()
    assert (loaded["model_version"] == "azure-hgb-v1").all()
