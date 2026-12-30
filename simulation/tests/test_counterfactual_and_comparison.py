"""Deterministic regression tests for all-four counterfactual maintenance, matched comparison, and risk scenario IDs."""

from pathlib import Path
import pytest

from oeg import (
    EvidenceTier,
    OEGEdgeType,
    OEGNodeType,
    ProvenanceCategory,
    build_oeg_from_simulation,
    export_oeg_to_dict,
)
from simulation.adapters import (
    RiskSignalProvider,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.maintenance import (
    COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE,
    DEFAULT_SERVICED_COMPONENTS,
    MaintenanceRecommendation,
    ScheduledMaintenanceWindow,
)
from simulation.models import EventType, ProductionConfig
from simulation.scenario import (
    ScenarioDefinition,
    ScenarioRunner,
    build_sequential_jobs,
    build_three_stage_azure_config,
)


def _base_config(
    *,
    counterfactual: bool = True,
    prevention_window_hours: float = 24.0,
    maintenance_duration_hours: float = 2.0,
) -> ProductionConfig:
    return build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        buffer_capacity=4,
        repair_duration_hours=4.0,
        maintenance_duration_hours=maintenance_duration_hours,
        enable_counterfactual_maintenance_prevention=counterfactual,
        counterfactual_prevention_window_hours=prevention_window_hours,
    )


def test_all_four_maintenance_24h_window_boundaries_and_oeg_visibility() -> None:
    """Covers tests 1-8 and OEG counterfactual classification:
    - M1 maintenance 00:00 -> 02:00 (services comp1..comp4 by default)
      - F_M1_EXACT_0H at 02:00 (delta = 0h) -> NOT suppressed
      - F_M1_WITHIN_10H (comp2) at 12:00 (delta = 10h) -> SUPPRESSED
      - F_M1_EXACT_24H (comp4) on Nov 2 02:00 (delta = 24h) -> SUPPRESSED
      - F_M1_OUTSIDE_25H (comp1) on Nov 2 03:00 (delta = 25h) -> NOT suppressed
    - M2 has NO maintenance -> F_M2_OTHER_MACHINE at 06:00 -> NOT suppressed by M1's maintenance
    - M3 has only MaintenanceRecommendation (no scheduled window) + scheduled-but-unexecuted
      future window -> F_M3_REC_ONLY at 10:00 -> NOT suppressed
    """
    cfg_cf = _base_config(counterfactual=True, prevention_window_hours=24.0)
    cfg_base = _base_config(counterfactual=False, prevention_window_hours=24.0)
    jobs = build_sequential_jobs(cfg_cf, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))

    raw_failures = [
        FailureRecord(
            failure_id="F_M1_EXACT_0H",
            machine_id="M1",
            timestamp="2015-11-01 02:00:00",
            failed_components=["comp1"],
        ),
        FailureRecord(
            failure_id="F_M1_WITHIN_10H",
            machine_id="M1",
            timestamp="2015-11-01 12:00:00",
            failed_components=["comp2"],
        ),
        FailureRecord(
            failure_id="F_M1_EXACT_24H",
            machine_id="M1",
            timestamp="2015-11-02 02:00:00",
            failed_components=["comp4"],
        ),
        FailureRecord(
            failure_id="F_M1_OUTSIDE_25H",
            machine_id="M1",
            timestamp="2015-11-02 03:00:00",
            failed_components=["comp1"],
        ),
        FailureRecord(
            failure_id="F_M2_OTHER_MACHINE",
            machine_id="M2",
            timestamp="2015-11-01 06:00:00",
            failed_components=["comp3"],
        ),
        FailureRecord(
            failure_id="F_M3_REC_ONLY",
            machine_id="M3",
            timestamp="2015-11-01 10:00:00",
            failed_components=["comp2"],
        ),
    ]
    fail_repo = HistoricalFailureRepository.from_records(raw_failures)
    repo_snapshot_before = [r.model_dump() for r in fail_repo.records]

    provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.91,
                "time_step": 0,
                "scenario_id": "SHARED",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            },
            {
                "machine_id": "M2",
                "risk_score": 0.85,
                "time_step": 0,
                "scenario_id": "SHARED",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            },
        ]
    )

    baseline = ScenarioDefinition(
        scenario_id="BASELINE_REPLAY",
        strategy_name="run_to_failure",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-02 08:00:00",
        random_seed=42,
        production_config=cfg_base,
        jobs=jobs,
    )
    counterfactual = ScenarioDefinition(
        scenario_id="CF_ALL4_MAINT",
        strategy_name="counterfactual_all4",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-02 08:00:00",
        random_seed=42,
        production_config=cfg_cf,
        jobs=jobs,
        maintenance_recommendations=[
            MaintenanceRecommendation(
                recommendation_id="REC_M3",
                machine_id="M3",
                recommended_at="2015-11-01 01:00:00",
                recommended_duration_hours=2.0,
                reason="Advisory only",
            )
        ],
        scheduled_maintenances=[
            # Default serviced_components -> all four (comp1..comp4)
            ScheduledMaintenanceWindow(
                maintenance_id="MW_M1_ALL4",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
                duration_hours=2.0,
            ),
            # Scheduled after failure timestamp -> unexecuted before 10:00
            ScheduledMaintenanceWindow(
                maintenance_id="MW_M3_LATE",
                machine_id="M3",
                scheduled_start_time="2015-11-01 18:00:00",
                duration_hours=2.0,
            ),
        ],
    )

    results, rows = ScenarioRunner(
        failure_repository=fail_repo,
        risk_provider=provider,
        risk_check_interval_hours=6,
    ).run_comparison([baseline, counterfactual])

    res_base = results["BASELINE_REPLAY"]
    res_cf = results["CF_ALL4_MAINT"]

    # Baseline retains all 6 historical failures
    assert res_base.metrics.unexpected_failure_count == 6
    assert res_base.metrics.suppressed_failure_count == 0
    assert res_base.suppressed_failures == []

    # Counterfactual suppresses ONLY F_M1_WITHIN_10H (comp2) and F_M1_EXACT_24H (comp4)
    assert res_cf.metrics.suppressed_failure_count == 2
    assert res_cf.metrics.unexpected_failure_count == 4
    suppressed_ids = {s.failure_id for s in res_cf.suppressed_failures}
    assert suppressed_ids == {"F_M1_WITHIN_10H", "F_M1_EXACT_24H"}

    for s in res_cf.suppressed_failures:
        assert s.machine_id == "M1"
        assert s.maintenance_id == "MW_M1_ALL4"
        assert s.maintenance_completed_at == "2015-11-01 02:00:00"
        assert s.serviced_components == list(DEFAULT_SERVICED_COMPONENTS)
        assert s.prevention_window_hours == 24.0
        assert s.counterfactual_assumption == COUNTERFACTUAL_PREVENTION_ASSUMPTION_NOTE

    active_failure_ids = {
        e.metadata["failure_id"]
        for e in res_cf.events
        if e.event_type == EventType.MACHINE_FAILURE
    }
    assert active_failure_ids == {
        "F_M1_EXACT_0H",
        "F_M1_OUTSIDE_25H",
        "F_M2_OTHER_MACHINE",
        "F_M3_REC_ONLY",
    }

    # Historical repository & risk predictions remain unchanged
    assert [r.model_dump() for r in fail_repo.records] == repo_snapshot_before
    assert [
        (s.machine_id, s.time_step, s.risk_score)
        for s in res_base.risk_signals_observed
    ] == [
        (s.machine_id, s.time_step, s.risk_score)
        for s in res_cf.risk_signals_observed
    ]

    # OEG represents counterfactual suppression with distinct node type and ASSUMPTION provenance
    graph = build_oeg_from_simulation(res_cf)
    exported = export_oeg_to_dict(graph)
    cf_nodes = [
        n
        for n in exported["nodes"]
        if n["node_type"] == OEGNodeType.COUNTERFACTUAL_SUPPRESSION.value
    ]
    assert len(cf_nodes) == 2
    for node in cf_nodes:
        assert node["provenance"] == ProvenanceCategory.ASSUMPTION.value
        assert node["tier"] == EvidenceTier.DERIVED_RELATIONSHIP.value
        meta = node["attributes"]["metadata"]
        assert meta["is_counterfactual"] is True
        assert meta["serviced_components"] == list(DEFAULT_SERVICED_COMPONENTS)
        assert meta["prevention_window_hours"] == 24.0

    # Counterfactual nodes link CAUSED_BY -> MaintenanceEvent (no PROPAGATED_TO edge)
    cf_node_ids = {n["node_id"] for n in cf_nodes}
    assert any(
        e["source_id"] in cf_node_ids
        and e["relationship"] == OEGEdgeType.CAUSED_BY.value
        and e["provenance"] == ProvenanceCategory.ASSUMPTION.value
        for e in exported["edges"]
    )
    assert not any(
        e["relationship"] == OEGEdgeType.PROPAGATED_TO.value
        and (e["source_id"] in cf_node_ids or e["target_id"] in cf_node_ids)
        for e in exported["edges"]
    )
    assert rows[1].suppressed_failure_count == 2


def test_configurable_maintenance_duration_and_prevention_window() -> None:
    """Test 9: Maintenance duration and prevention window are configurable."""
    cfg_short = _base_config(
        counterfactual=True,
        prevention_window_hours=6.0,
        maintenance_duration_hours=3.5,
    )
    jobs = build_sequential_jobs(cfg_short, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="F_8H_LATER",
                machine_id="M1",
                timestamp="2015-11-01 11:30:00",  # 8h after 03:30 completion
                failed_components=["comp1"],
            )
        ]
    )
    sched_short = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(
            jobs=jobs,
            scheduled_maintenances=[
                ScheduledMaintenanceWindow(
                    maintenance_id="MW_3_5H",
                    machine_id="M1",
                    scheduled_start_time="2015-11-01 00:00:00",
                    duration_hours=3.5,
                )
            ],
        ),
        cfg_short,
        start_time="2015-11-01 00:00:00",
    )

    # With 6h prevention window, failure 8h after 03:30 is NOT suppressed
    res_6h = ProductionSimulator(cfg_short, failure_repository=fail_repo).run(
        sched_short,
        scenario_id="WIN_6H",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 20:00:00",
    )
    assert res_6h.metrics.planned_maintenance_downtime_hours == 3.5
    assert res_6h.metrics.suppressed_failure_count == 0
    assert res_6h.metrics.unexpected_failure_count == 1

    # With 12h prevention window, failure 8h after 03:30 IS suppressed
    cfg_12h = _base_config(
        counterfactual=True,
        prevention_window_hours=12.0,
        maintenance_duration_hours=3.5,
    )
    res_12h = ProductionSimulator(cfg_12h, failure_repository=fail_repo).run(
        sched_short,
        scenario_id="WIN_12H",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 20:00:00",
    )
    assert res_12h.metrics.suppressed_failure_count == 1
    assert res_12h.suppressed_failures[0].prevention_window_hours == 12.0
    assert res_12h.metrics.unexpected_failure_count == 0


def test_maintenance_and_risk_modules_do_not_access_failure_repository() -> None:
    """Test 10: Maintenance decision logic & risk/schedule adapters never import or access failure repo."""
    import ast

    isolated_files = [
        Path("simulation/maintenance/handler.py"),
        Path("simulation/maintenance/__init__.py"),
        Path("simulation/adapters/risk_adapter.py"),
        Path("simulation/adapters/schedule_adapter.py"),
    ]
    for path in isolated_files:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert "simulation.failure" not in alias.name
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert "simulation.failure" not in mod
                for alias in node.names:
                    assert alias.name != "HistoricalFailureRepository"
            elif isinstance(node, ast.Name):
                assert node.id != "HistoricalFailureRepository"
        # Ensure no code line (outside docstrings/comments) reads PdM_failures
        for line in source.splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or "Never exposes" in stripped:
                continue
            assert "PdM_failures" not in stripped


def test_matched_scenario_validation_rejects_mismatched_conditions() -> None:
    cfg = _base_config(counterfactual=False)
    jobs = build_sequential_jobs(cfg, job_count=2, stage_durations_hours=(3.0, 2.0, 2.0))
    base = ScenarioDefinition(
        scenario_id="SC_BASE",
        strategy_name="baseline",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 12:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
    )
    runner = ScenarioRunner()

    bad_jobs = base.model_copy(
        update={
            "scenario_id": "SC_BAD_JOBS",
            "jobs": build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(3.0, 2.0, 2.0)),
        }
    )
    with pytest.raises(ValueError, match="jobs/operations do not match"):
        runner.run_comparison([base, bad_jobs])

    bad_seed = base.model_copy(update={"scenario_id": "SC_BAD_SEED", "random_seed": 99})
    with pytest.raises(ValueError, match="random_seed"):
        runner.run_comparison([base, bad_seed])

    bad_time = base.model_copy(
        update={"scenario_id": "SC_BAD_TIME", "end_time": "2015-11-01 14:00:00"}
    )
    with pytest.raises(ValueError, match="simulation period"):
        runner.run_comparison([base, bad_time])

    alt_buffers = [
        b.model_copy(update={"initial_quantity": 10})
        if b.buffer_id == "BUF_RAW_TO_STAGE_1"
        else b
        for b in cfg.buffers
    ]
    bad_wip_cfg = cfg.model_copy(update={"buffers": alt_buffers})
    bad_wip = base.model_copy(
        update={"scenario_id": "SC_BAD_WIP", "production_config": bad_wip_cfg}
    )
    with pytest.raises(ValueError, match="initial material/WIP buffer"):
        runner.run_comparison([base, bad_wip])


def test_preloaded_risk_provider_reused_across_scenarios_updates_scenario_id() -> None:
    cfg = _base_config(counterfactual=False)
    jobs = build_sequential_jobs(cfg, job_count=1, stage_durations_hours=(2.0, 2.0, 2.0))

    provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.77,
                "time_step": 0,
                "scenario_id": "SCENARIO_ALPHA",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            },
            {
                "machine_id": "M2",
                "risk_score": 0.12,
                "time_step": 0,
                "scenario_id": "SCENARIO_ALPHA",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            },
        ]
    )

    sc_alpha = ScenarioDefinition(
        scenario_id="SCENARIO_ALPHA",
        strategy_name="baseline",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 08:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
    )
    sc_beta = ScenarioDefinition(
        scenario_id="SCENARIO_BETA",
        strategy_name="planned_maintenance",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 08:00:00",
        random_seed=42,
        production_config=cfg,
        jobs=jobs,
        scheduled_maintenances=[
            ScheduledMaintenanceWindow(
                maintenance_id="MW_BETA",
                machine_id="M1",
                scheduled_start_time="2015-11-01 00:00:00",
                duration_hours=2.0,
            )
        ],
    )

    results, _ = ScenarioRunner(
        risk_provider=provider,
        risk_check_interval_hours=6,
    ).run_comparison([sc_alpha, sc_beta])

    obs_alpha = results["SCENARIO_ALPHA"].risk_signals_observed
    obs_beta = results["SCENARIO_BETA"].risk_signals_observed
    assert len(obs_alpha) == 2
    assert len(obs_beta) == 2
    assert all(s.scenario_id == "SCENARIO_ALPHA" for s in obs_alpha)
    assert all(s.scenario_id == "SCENARIO_BETA" for s in obs_beta)
