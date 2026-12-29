"""Integration tests using the real saved model and features.csv.

Automatically skipped when ``data/model.joblib`` or ``data/features.csv`` is absent.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from risk_signal.predict import (
    DEFAULT_HORIZON,
    DEFAULT_MODEL_VERSION,
    load_features,
    load_model_artifact,
    predict_risk_signals,
)
from risk_signal.schema import RiskSignal

MODEL_PATH = Path("data/model.joblib")
FEATURES_PATH = Path("data/features.csv")

DATA_AVAILABLE = MODEL_PATH.exists() and FEATURES_PATH.exists()
pytestmark = pytest.mark.skipif(
    not DATA_AVAILABLE,
    reason="data/model.joblib or data/features.csv is absent",
)


@pytest.fixture(scope="module")
def real_assets():
    model, cols = load_model_artifact(MODEL_PATH)
    features_df = load_features(FEATURES_PATH)
    return model, cols, features_df


def test_real_model_predictions_normal_and_high_risk(real_assets) -> None:
    model, cols, features_df = real_assets
    start_time = "2015-09-01 00:00:00"

    normal = predict_risk_signals(
        machine_ids=["M1", "M2", "M3"],
        at_time="2015-09-01 00:00:00",
        start_time=start_time,
        model=model,
        feature_columns=cols,
        features_df=features_df,
    )
    assert len(normal) == 3
    assert all(isinstance(s, RiskSignal) for s in normal)
    assert [s.machine_id for s in normal] == ["M1", "M2", "M3"]
    assert all(s.time_step == 0 for s in normal)
    assert all(s.source == "model" for s in normal)
    assert all(s.horizon == DEFAULT_HORIZON == 24 for s in normal)
    assert all(s.model_version == DEFAULT_MODEL_VERSION == "azure-hgb-v1" for s in normal)
    assert all(0.0 <= s.risk_score <= 1.0 for s in normal)
    assert normal[0].risk_score < 0.1

    warning = predict_risk_signals(
        machine_ids=["M1", "M2"],
        at_time="2015-09-01 06:00:00",
        start_time=start_time,
        model=model,
        feature_columns=cols,
        features_df=features_df,
    )
    assert [s.time_step for s in warning] == [6, 6]
    assert warning[0].risk_score > 0.5
    assert warning[1].risk_score < 0.1


def test_real_features_include_complete_failure_hour(real_assets) -> None:
    model, cols, features_df = real_assets
    assert "label" not in features_df.columns

    # M1 failed at 2015-09-02 06:00:00; with label-free features.csv it is now scorable.
    signals = predict_risk_signals(
        machine_ids=["M1"],
        at_time="2015-09-02 06:00:00",
        start_time="2015-09-01 00:00:00",
        model=model,
        feature_columns=cols,
        features_df=features_df,
    )
    assert len(signals) == 1
    assert signals[0].machine_id == "M1"
    assert signals[0].time_step == 30
    assert 0.0 <= signals[0].risk_score <= 1.0


def test_real_model_missing_row_is_unavailable_not_zero(real_assets) -> None:
    model, cols, features_df = real_assets

    # Warm-up hour before rolling/maintenance features are complete.
    with pytest.raises(ValueError, match="unavailable"):
        predict_risk_signals(
            machine_ids=["M1"],
            at_time="2015-01-01 06:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )

    omitted = predict_risk_signals(
        machine_ids=["M1"],
        at_time="2015-01-01 06:00:00",
        model=model,
        feature_columns=cols,
        features_df=features_df,
        skip_missing=True,
    )
    assert omitted == []

    # Unknown machine combined with a valid machine.
    with pytest.raises(ValueError, match="unavailable"):
        predict_risk_signals(
            machine_ids=["M1", "M999"],
            at_time="2015-09-01 00:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )

    partial = predict_risk_signals(
        machine_ids=["M1", "M999"],
        at_time="2015-09-01 00:00:00",
        model=model,
        feature_columns=cols,
        features_df=features_df,
        skip_missing=True,
    )
    assert [s.machine_id for s in partial] == ["M1"]


@pytest.mark.parametrize("bad_id", ["X1", "M0", 0, -1, ""])
def test_real_model_rejects_invalid_machine_ids(real_assets, bad_id) -> None:
    model, cols, features_df = real_assets
    with pytest.raises(ValueError):
        predict_risk_signals(
            machine_ids=[bad_id],
            at_time="2015-09-01 00:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )


def test_real_model_rejects_duplicate_ids_and_bad_time_steps(real_assets) -> None:
    model, cols, features_df = real_assets

    with pytest.raises(ValueError, match="duplicates"):
        predict_risk_signals(
            machine_ids=["M1", 1],
            at_time="2015-09-01 00:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )

    with pytest.raises(ValueError, match="earlier"):
        predict_risk_signals(
            machine_ids=["M1"],
            at_time="2015-09-01 00:00:00",
            start_time="2015-09-01 01:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )

    with pytest.raises(ValueError, match="whole number of hours"):
        predict_risk_signals(
            machine_ids=["M1"],
            at_time="2015-09-01 00:30:00",
            start_time="2015-09-01 00:00:00",
            model=model,
            feature_columns=cols,
            features_df=features_df,
        )
