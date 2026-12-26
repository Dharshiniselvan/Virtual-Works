"""Unit tests for the KAIROS Risk Signal module."""

from __future__ import annotations

import pandas as pd
import pytest
from sklearn.metrics import brier_score_loss

from risk_signal import (
    ALL_FIELDS,
    DEFAULT_MOCK_VERSION,
    RiskSignal,
    dataframe_to_signals,
    evaluate_against_labels,
    generate_mock_dataframe,
    generate_mock_signals,
    signals_to_dataframe,
    summarize_signals,
    validate_signals_dataframe,
)


def test_valid_risk_signal_with_and_without_horizon() -> None:
    sig_no_horizon = RiskSignal(
        machine_id="M1",
        risk_score=0.25,
        time_step=0,
        scenario_id="SCENARIO_01",
        source="mock",
        model_version="mock-v0",
    )
    assert sig_no_horizon.horizon is None
    assert sig_no_horizon.risk_score == 0.25

    sig_with_horizon = RiskSignal(
        machine_id="M2",
        risk_score=1,
        time_step=3,
        scenario_id="SCENARIO_01",
        horizon=5,
        source="model",
        model_version="v0.1",
    )
    assert sig_with_horizon.horizon == 5
    assert isinstance(sig_with_horizon.risk_score, float)
    assert sig_with_horizon.source == "model"


def test_dict_and_dataframe_round_trip() -> None:
    original = RiskSignal(
        machine_id="M1",
        risk_score=0.6,
        time_step=2,
        scenario_id="S1",
        horizon=4,
        source="mock",
        model_version="mock-v0",
    )
    as_dict = original.to_dict()
    assert tuple(as_dict.keys()) == ALL_FIELDS
    assert RiskSignal.from_dict(as_dict) == original

    df = signals_to_dataframe([original])
    assert list(df.columns) == list(ALL_FIELDS)
    assert dataframe_to_signals(df) == [original]


def test_from_dict_missing_required_field_raises() -> None:
    with pytest.raises(ValueError, match="Missing required RiskSignal fields"):
        RiskSignal.from_dict({"machine_id": "M1", "risk_score": 0.5})


@pytest.mark.parametrize("bad_score", [-0.01, 1.01, float("nan"), float("inf"), True, "0.5"])
def test_invalid_risk_score_rejected(bad_score: object) -> None:
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id="M1",
            risk_score=bad_score,  # type: ignore[arg-type]
            time_step=0,
            scenario_id="S1",
            source="mock",
            model_version="mock-v0",
        )


@pytest.mark.parametrize("bad_source", ["real", "simulated", "", "MOCK"])
def test_invalid_source_rejected(bad_source: str) -> None:
    with pytest.raises(ValueError, match="source"):
        RiskSignal(
            machine_id="M1",
            risk_score=0.5,
            time_step=0,
            scenario_id="S1",
            source=bad_source,  # type: ignore[arg-type]
            model_version="mock-v0",
        )


@pytest.mark.parametrize("bad_id", ["", "   "])
def test_empty_identifiers_rejected(bad_id: str) -> None:
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id=bad_id,
            risk_score=0.3,
            time_step=0,
            scenario_id="S1",
            source="mock",
            model_version="mock-v0",
        )
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id="M1",
            risk_score=0.3,
            time_step=0,
            scenario_id=bad_id,
            source="mock",
            model_version="mock-v0",
        )
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id="M1",
            risk_score=0.3,
            time_step=0,
            scenario_id="S1",
            source="mock",
            model_version=bad_id,
        )


@pytest.mark.parametrize("bad_step", [-1, 1.5, True])
def test_invalid_time_step_and_horizon_rejected(bad_step: object) -> None:
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id="M1",
            risk_score=0.4,
            time_step=bad_step,  # type: ignore[arg-type]
            scenario_id="S1",
            source="mock",
            model_version="mock-v0",
        )
    with pytest.raises(ValueError):
        RiskSignal(
            machine_id="M1",
            risk_score=0.4,
            time_step=0,
            scenario_id="S1",
            horizon=bad_step,  # type: ignore[arg-type]
            source="mock",
            model_version="mock-v0",
        )


def test_mock_signals_are_seeded_and_labelled_mock() -> None:
    run_a = generate_mock_signals(
        machine_ids=["M1", "M2"],
        scenario_id="SCENARIO_01",
        time_steps=3,
        seed=123,
        horizon=2,
    )
    run_b = generate_mock_signals(
        machine_ids=["M1", "M2"],
        scenario_id="SCENARIO_01",
        time_steps=3,
        seed=123,
        horizon=2,
    )
    run_other_seed = generate_mock_signals(
        machine_ids=["M1", "M2"],
        scenario_id="SCENARIO_01",
        time_steps=3,
        seed=999,
        horizon=2,
    )

    assert len(run_a) == 6
    assert run_a == run_b
    assert [s.risk_score for s in run_a] != [s.risk_score for s in run_other_seed]
    assert all(s.source == "mock" for s in run_a)
    assert all(s.model_version == DEFAULT_MOCK_VERSION for s in run_a)
    assert all(0.0 <= s.risk_score <= 1.0 for s in run_a)
    assert all(s.horizon == 2 for s in run_a)


def test_mock_dataframe_and_invalid_args() -> None:
    df = generate_mock_dataframe(["M1", "M2"], "S1", time_steps=2, seed=7)
    assert len(df) == 4
    assert list(df.columns) == list(ALL_FIELDS)
    assert (df["source"] == "mock").all()

    with pytest.raises(ValueError, match="machine_ids"):
        generate_mock_signals([], "S1", time_steps=2)
    with pytest.raises(ValueError, match="time_steps"):
        generate_mock_signals(["M1"], "S1", time_steps=0)


def test_validate_and_summarize_signals() -> None:
    signals = generate_mock_signals(["M2", "M1"], "S1", time_steps=2, seed=42)
    df = signals_to_dataframe(signals)

    assert validate_signals_dataframe(df) == []

    summary_from_list = summarize_signals(signals)
    summary_from_df = summarize_signals(df)
    assert summary_from_list == summary_from_df
    assert summary_from_list["count"] == 4
    assert summary_from_list["machines"] == ["M1", "M2"]
    assert summary_from_list["scenarios"] == ["S1"]
    assert summary_from_list["source_counts"] == {"mock": 4}
    assert summary_from_list["is_mock_only"] is True


def test_validate_signals_dataframe_catches_errors() -> None:
    assert validate_signals_dataframe(pd.DataFrame())  # missing columns

    bad_df = pd.DataFrame(
        [
            {
                "machine_id": "",
                "risk_score": 1.5,
                "time_step": -1,
                "scenario_id": "S1",
                "horizon": -2,
                "source": "unknown",
                "model_version": "mock-v0",
            }
        ]
    )
    errors = validate_signals_dataframe(bad_df)
    assert len(errors) >= 4


def test_evaluate_against_labels_scaffolding() -> None:
    with pytest.raises(NotImplementedError, match="not finalized"):
        evaluate_against_labels([0, 1], [0.2, 0.8])

    result = evaluate_against_labels([0, 1], [0.2, 0.8], metric_fn=brier_score_loss)
    assert result["metric"] == "brier_score_loss"
    assert result["sample_count"] == 2
    assert result["value"] == pytest.approx(0.04)

    with pytest.raises(ValueError, match="same length"):
        evaluate_against_labels([0, 1], [0.2], metric_fn=brier_score_loss)
    with pytest.raises(ValueError, match="\\[0.0, 1.0\\]"):
        evaluate_against_labels([0, 1], [0.2, 1.2], metric_fn=brier_score_loss)
