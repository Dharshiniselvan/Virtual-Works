"""Real trained-model integration tests using Janani's Azure PdM artifact."""

from pathlib import Path
import pytest

from simulation.adapters import (
    RiskSignalProvider,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import HistoricalFailureRepository
from simulation.models import EventType
from simulation.scenario import build_sequential_jobs, build_three_stage_azure_config

MODEL_PATH = Path("handoff/data/model.joblib")
FEATURES_PATH = Path("handoff/data/features.csv")
FAILURES_PATH = Path("handoff/simulator_only/PdM_failures.csv")


@pytest.mark.skipif(
    not (MODEL_PATH.exists() and FEATURES_PATH.exists() and FAILURES_PATH.exists()),
    reason="Azure PdM model/features/failures artifacts not present on disk.",
)
def test_real_trained_model_integration_with_missing_rows_and_isolation() -> None:
    machines = ("M15", "M69", "M90", "M26", "M43", "M78")
    cfg = build_three_stage_azure_config(machine_ids=machines)
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))
    start_time = "2015-11-01 00:00:00"
    end_time = "2015-11-02 00:00:00"

    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time=start_time,
    )
    fail_repo = HistoricalFailureRepository.from_csv(
        FAILURES_PATH,
        start_time=start_time,
        end_time=end_time,
        machine_ids=machines,
    )
    provider = RiskSignalProvider(
        model_path=MODEL_PATH,
        features_path=FEATURES_PATH,
    )
    sim = ProductionSimulator(
        cfg,
        failure_repository=fail_repo,
        risk_provider=provider,
        risk_warning_threshold=0.5,
        risk_check_interval_hours=6,
    )
    result = sim.run(
        sched,
        scenario_id="REAL_MODEL_TEST",
        start_time=start_time,
        end_time=end_time,
    )

    # 5 check timestamps (0, 6, 12, 18, 24) * 6 machines = 30 queries.
    # M15, M69, M90 fail at 2015-11-01 06:00:00 so those 3 rows were dropped by labels.py -> 27 observed, 3 missing.
    assert len(result.risk_signals_observed) == 27
    assert len(result.missing_risk_observations) == 3
    missing_at_step_6 = {
        (m.machine_id, m.time_step, m.status)
        for m in result.missing_risk_observations
    }
    assert missing_at_step_6 == {
        ("M15", 6, "UNAVAILABLE_MISSING_FEATURE_ROW"),
        ("M69", 6, "UNAVAILABLE_MISSING_FEATURE_ROW"),
        ("M90", 6, "UNAVAILABLE_MISSING_FEATURE_ROW"),
    }

    # Verify real model metadata & horizon=24
    for sig in result.risk_signals_observed:
        assert sig.source == "model"
        assert sig.model_version == "azure-hgb-v1"
        assert sig.horizon == 24
        assert sig.scenario_id == "REAL_MODEL_TEST"

    # At time_step=0 (00:00), M15/M69/M90 (which fail 6h later) have high predicted risk
    step0_scores = {
        s.machine_id: s.risk_score
        for s in result.risk_signals_observed
        if s.time_step == 0
    }
    assert step0_scores["M15"] > 0.99
    assert step0_scores["M69"] > 0.99
    assert step0_scores["M90"] > 0.99
    assert step0_scores["M26"] < 0.01

    # Risk warnings match real model signals >= 0.5
    warnings = [
        e for e in result.events if e.event_type == EventType.RISK_WARNING
    ]
    assert len(warnings) == 15
    assert all(w.metadata["signal_source"] == "model" for w in warnings)


def test_risk_provider_rejects_partial_paths_and_non_whole_hour_queries() -> None:
    with pytest.raises(ValueError, match="Pass both"):
        RiskSignalProvider(model_path=MODEL_PATH)

    provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.25,
                "time_step": 0,
                "scenario_id": "S1",
                "horizon": float("nan"),
                "source": "mock",
                "model_version": "mock-v0",
            }
        ]
    )
    snaps = provider.query_at_time(
        ["M1"], "2015-11-01 00:00:00", "2015-11-01 00:00:00", "S1"
    )
    assert len(snaps) == 1
    assert snaps[0].horizon is None

    with pytest.raises(ValueError, match="whole number of hours"):
        provider.query_at_time(
            ["M1"], "2015-11-01 00:30:00", "2015-11-01 00:00:00", "S1"
        )
