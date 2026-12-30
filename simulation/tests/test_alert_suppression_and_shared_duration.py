"""Regression tests for post-maintenance alert suppression and shared maintenance duration."""

import pytest

from simulation.adapters import RiskSignalProvider
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.maintenance import MaintenanceRecommendation, ScheduledMaintenanceWindow
from simulation.models import EventType, MaintenanceStatus
from simulation.scenario import (
    ScenarioDefinition,
    ScenarioRunner,
    build_sequential_jobs,
    build_three_stage_azure_config,
)


def test_post_maintenance_alert_suppression_lifecycle_and_baseline_replay() -> None:
    """Covers alert suppression tests 1, 2, 3, 4, 5, and 7:
    - M1 executes maintenance 00:00 -> 02:00 (counterfactual enabled).
    - M1 has a suppressed failure at 06:00.
    - High-risk signals for M1 at 03:00, 04:00, 05:00, 06:00, 07:00 and M2 at 04:00.
    - Original risk scores remain untouched in risk_signals_observed.
    - M1 RISK_WARNING & duplicate recommendations at 04:00/05:00 are suppressed until 06:00 passes.
    - At 07:00 (> 06:00), suppression ends and M1 emits RISK_WARNING again.
    - M2 (unrelated machine) emits RISK_WARNING normally at 04:00.
    - Baseline historical replay (counterfactual=False) emits all RISK_WARNINGs unchanged.
    """
    cfg_cf = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        maintenance_duration_hours=2.0,
        enable_counterfactual_maintenance_prevention=True,
        counterfactual_prevention_window_hours=24.0,
    )
    cfg_base = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        maintenance_duration_hours=2.0,
        enable_counterfactual_maintenance_prevention=False,
    )
    jobs = build_sequential_jobs(cfg_cf, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))

    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_M1_06H",
                machine_id="M1",
                timestamp="2015-11-01 06:00:00",
                failed_components=["comp2"],
            )
        ]
    )

    preloaded = [
        {
            "machine_id": "M1",
            "risk_score": score,
            "time_step": step,
            "scenario_id": "TEMPLATE",
            "horizon": 24,
            "source": "mock",
            "model_version": "mock-v0",
        }
        for step, score in [(3, 0.91), (4, 0.94), (5, 0.96), (6, 0.98), (7, 0.88)]
    ] + [
        {
            "machine_id": "M2",
            "risk_score": 0.89,
            "time_step": 4,
            "scenario_id": "TEMPLATE",
            "horizon": 24,
            "source": "mock",
            "model_version": "mock-v0",
        }
    ]
    provider = RiskSignalProvider(preloaded_signals=preloaded)

    sc_base = ScenarioDefinition(
        scenario_id="BASE_REPLAY",
        strategy_name="baseline_with_maint",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
        random_seed=42,
        production_config=cfg_base,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_BASE",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
            )
        ],
    )
    sc_cf = ScenarioDefinition(
        scenario_id="CF_ALERT_SUPP",
        strategy_name="counterfactual_with_alert_suppression",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
        random_seed=42,
        production_config=cfg_cf,
        jobs=jobs,
        maintenance_recommendations=[
            # Duplicate recommendation during suppression window (04:00) -> suppressed
            MaintenanceRecommendation(
                recommendation_id="REC_DUP_M1",
                machine_id="M1",
                recommended_at="2015-11-01 04:00:00",
                recommended_duration_hours=2.0,
                reason="Duplicate alert-triggered recommendation",
            )
        ],
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_CF",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
            ),
            # Duplicate scheduled window linked to suppressed recommendation -> skipped
            ScheduledMaintenanceWindow(
                maintenance_id="MW_DUP_FROM_REC",
                machine_id="M1",
                scheduled_start_time="2015-11-01 05:00:00",
                recommendation_id="REC_DUP_M1",
            ),
        ],
    )

    results, _ = ScenarioRunner(
        failure_repository=fail_repo,
        risk_provider=provider,
        risk_warning_threshold=0.5,
        risk_check_interval_hours=1,
    ).run_comparison([sc_base, sc_cf])

    res_base = results["BASE_REPLAY"]
    res_cf = results["CF_ALERT_SUPP"]

    # Test 7: Baseline historical replay emits all 5 M1 + 1 M2 warnings unchanged
    base_m1_warnings = [
        e.time_step
        for e in res_base.events
        if e.event_type == EventType.RISK_WARNING and e.machine_id == "M1"
    ]
    assert base_m1_warnings == [3, 4, 5, 6, 7]
    assert res_base.suppressed_alerts == []

    # Test 3: Original risk scores remain completely unchanged in risk_signals_observed
    assert [
        (s.machine_id, s.time_step, s.risk_score)
        for s in res_cf.risk_signals_observed
    ] == [
        (s.machine_id, s.time_step, s.risk_score)
        for s in res_base.risk_signals_observed
    ]

    # Tests 1, 2, 5: M1 RISK_WARNINGs at steps 3..6 are suppressed; step 7 (> 06:00) fires again!
    cf_m1_warnings = [
        e.time_step
        for e in res_cf.events
        if e.event_type == EventType.RISK_WARNING and e.machine_id == "M1"
    ]
    assert cf_m1_warnings == [7]

    # Test 2: Duplicate recommendation & duplicate scheduled window did not execute
    assert res_cf.metrics.planned_maintenance_executions == 1
    assert not any(
        r["record_id"] == "REC_DUP_M1" for r in res_cf.maintenance_records
    )
    dup_mw_rec = next(
        r for r in res_cf.maintenance_records if r["record_id"] == "MW_DUP_FROM_REC"
    )
    assert dup_mw_rec["status"] == MaintenanceStatus.SCHEDULED.value

    # Test 4: Unrelated machine M2 alert at step 4 is unaffected
    cf_m2_warnings = [
        e.time_step
        for e in res_cf.events
        if e.event_type == EventType.RISK_WARNING and e.machine_id == "M2"
    ]
    assert cf_m2_warnings == [4]

    # Explicit suppressed_alerts records logged (4 risk warnings + 1 duplicate recommendation)
    assert res_cf.metrics.suppressed_alert_count == 5
    assert len(res_cf.suppressed_alerts) == 5


def test_alert_suppression_does_not_persist_indefinitely_without_suppressed_failure() -> None:
    """Test 6: Machine without a corresponding suppressed failure stops suppressing after window expires."""
    cfg = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        maintenance_duration_hours=2.0,
        enable_counterfactual_maintenance_prevention=True,
        counterfactual_prevention_window_hours=6.0,
    )
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))
    # No failures in repository! M1 finishes maintenance at 02:00 -> window expires at 08:00.
    provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.90,
                "time_step": step,
                "scenario_id": "NO_FAIL",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            }
            for step in (4, 8, 9)
        ]
    )
    sc = ScenarioDefinition(
        scenario_id="NO_FAIL_BOUNDED",
        strategy_name="counterfactual_bounded",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_BOUNDED",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
            )
        ],
    )
    res = ScenarioRunner(
        failure_repository=HistoricalFailureRepository.from_records([]),
        risk_provider=provider,
        risk_warning_threshold=0.5,
        risk_check_interval_hours=1,
    ).run_scenario(sc)

    # Steps 4 and 8 (<= 08:00) suppressed; step 9 (> 08:00) fires again (never indefinite!)
    m1_warning_steps = [
        e.time_step
        for e in res.events
        if e.event_type == EventType.RISK_WARNING and e.machine_id == "M1"
    ]
    assert m1_warning_steps == [9]
    assert res.metrics.suppressed_alert_count == 2


def test_shared_preventive_maintenance_duration_validation() -> None:
    """Covers maintenance duration tests 8, 9, 10, and 11."""
    cfg = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        maintenance_duration_hours=3.0,
    )
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))

    # Test 11: Strategy without preventive maintenance is unaffected
    sc_rtf = ScenarioDefinition(
        scenario_id="RTF",
        strategy_name="run_to_failure",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 16:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
    )
    # Test 8: Preventive strategies omitting duration_hours inherit shared 3.0h centrally
    sc_fixed = ScenarioDefinition(
        scenario_id="FIXED_MAINT",
        strategy_name="fixed_interval",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 16:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_FIXED",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
            )
        ],
    )
    sc_risk = ScenarioDefinition(
        scenario_id="RISK_MAINT",
        strategy_name="risk_based",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 16:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_RISK",
                machine_id="M2",
                scheduled_start_time="2015-11-01 00:00:00",
                duration_hours=3.0,
            )
        ],
    )

    results, _ = ScenarioRunner().run_comparison([sc_rtf, sc_fixed, sc_risk])
    assert results["RTF"].metrics.planned_maintenance_downtime_hours == 0.0
    assert results["FIXED_MAINT"].metrics.planned_maintenance_downtime_hours == 3.0
    assert results["RISK_MAINT"].metrics.planned_maintenance_downtime_hours == 3.0

    # Tests 9 & 10: Actual scheduled window with inconsistent duration (5.0h vs shared 3.0h) is rejected
    sc_inconsistent = ScenarioDefinition(
        scenario_id="INCONSISTENT_MAINT",
        strategy_name="inconsistent_strategy",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 16:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_BAD",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
                duration_hours=5.0,
            )
        ],
    )
    with pytest.raises(ValueError, match="expected shared preventive maintenance duration 3.0h"):
        ScenarioRunner().run_comparison([sc_rtf, sc_fixed, sc_inconsistent])
