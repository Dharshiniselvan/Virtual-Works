"""Tests for the NetworkX Operational Evidence Graph (OEG) module (Section 12 & 15)."""

import json

from oeg import (
    EvidenceTier,
    OEGEdgeType,
    OEGNodeType,
    build_oeg_from_simulation,
    calculate_affected_jobs_and_stages,
    export_oeg_to_dict,
    export_oeg_to_json,
    get_job_evidence,
    get_machine_evidence,
    get_propagation_paths,
    get_supporting_events_for_edge,
    node_id_for_event,
    node_id_for_machine,
    trace_disruption_impact,
)
from simulation.adapters import (
    RiskSignalProvider,
    TemporaryScheduleAdapter,
    TemporarySchedulePayload,
)
from simulation.engine import ProductionSimulator
from simulation.failure import FailureRecord, HistoricalFailureRepository
from simulation.models import EventType
from simulation.scenario import build_sequential_jobs, build_three_stage_azure_config


def _run_disrupted_scenario():
    cfg = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3"),
        stage_names=("Forming", "Machining", "Inspection"),
        repair_duration_hours=4.0,
    )
    jobs = build_sequential_jobs(cfg, job_count=2, stage_durations_hours=(5.0, 3.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="FAIL_M1",
                machine_id="M1",
                timestamp="2015-11-01 02:00:00",
                failed_components=["comp1"],
            )
        ]
    )
    risk_provider = RiskSignalProvider(
        preloaded_signals=[
            {
                "machine_id": "M1",
                "risk_score": 0.92,
                "time_step": 0,
                "scenario_id": "OEG_SCENARIO",
                "horizon": 24,
                "source": "mock",
                "model_version": "mock-v0",
            }
        ]
    )
    sim = ProductionSimulator(
        cfg,
        failure_repository=fail_repo,
        risk_provider=risk_provider,
        risk_check_interval_hours=1,
    )
    return sim.run(
        sched,
        scenario_id="OEG_SCENARIO",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 22:00:00",
    )


def test_oeg_construction_provenance_and_evaluated_by_rule() -> None:
    result = _run_disrupted_scenario()
    graph = build_oeg_from_simulation(result)

    # Uses EVALUATED_BY, never VALIDATED_BY
    relationships = {
        data["relationship"] for _, _, data in graph.edges(data=True)
    }
    assert OEGEdgeType.EVALUATED_BY.value in relationships
    assert "VALIDATED_BY" not in relationships

    # RiskSignal is UNCERTAIN_EXPLANATION and ASSOCIATED_WITH, never causal
    risk_edges = [
        data
        for src, _dst, data in graph.edges(data=True)
        if graph.nodes[src]["node_type"] == OEGNodeType.RISK_SIGNAL.value
    ]
    assert len(risk_edges) >= 1
    for edge in risk_edges:
        assert edge["relationship"] == OEGEdgeType.ASSOCIATED_WITH.value
        assert edge["tier"] == EvidenceTier.UNCERTAIN_EXPLANATION.value

    # Evidence provenance preserved on export
    exported = export_oeg_to_dict(graph)
    assert exported["summary"]["node_count"] == graph.number_of_nodes()
    assert exported["summary"]["edge_count"] == graph.number_of_edges()
    assert len(exported["evidence_items"]) > 0
    for item in exported["evidence_items"]:
        assert item["evidence_id"]
        assert item["source"]
        assert item["timestamp"]
        assert item["related_entity"]
        assert item["evidence_type"]
        assert item["supporting_event"]

    parsed_json = json.loads(export_oeg_to_json(graph))
    assert parsed_json["scenario_id"] == "OEG_SCENARIO"


def test_oeg_disruption_propagation_and_entity_queries() -> None:
    result = _run_disrupted_scenario()
    graph = build_oeg_from_simulation(result)

    fail_event = next(
        e for e in result.events if e.event_type == EventType.MACHINE_FAILURE
    )
    impact = trace_disruption_impact(graph, fail_event.event_id)
    assert "M1" in impact.affected_machines
    assert "JOB_001" in impact.affected_jobs
    assert "JOB_001_OP_1" in impact.affected_operations
    assert "STAGE_1" in impact.affected_stages
    assert "STAGE_2" in impact.affected_stages  # Propagated downstream!
    assert len(impact.material_shortages) >= 1
    assert len(impact.production_delays) >= 1

    paths = get_propagation_paths(graph, fail_event.event_id)
    assert len(paths) > 0
    assert any(
        OEGEdgeType.PROPAGATED_TO.value in p.edge_relationships for p in paths
    )

    m1_ev = get_machine_evidence(graph, "M1")
    assert m1_ev["machine_id"] == "M1"
    assert len(m1_ev["evidence_items"]) > 0

    j1_ev = get_job_evidence(graph, "JOB_001")
    assert j1_ev["job_id"] == "JOB_001"
    assert len(j1_ev["evidence_items"]) > 0

    supporting = get_supporting_events_for_edge(
        graph,
        node_id_for_event(fail_event.event_id),
        node_id_for_machine("M1"),
    )
    assert fail_event.event_id in supporting

    summary = calculate_affected_jobs_and_stages(graph)
    assert "JOB_001" in summary.affected_jobs
    assert "STAGE_2" in summary.affected_stages


def test_oeg_does_not_create_unsupported_causal_edges_for_coincident_events() -> None:
    # Two independent jobs on independent machines M1 and M2 at the same time;
    # M1 fails at t=1h while M2 is running unrelated JOB_002.
    cfg = build_three_stage_azure_config(
        machine_ids=("M1", "M2", "M3", "M4", "M5", "M6"),
        repair_duration_hours=3.0,
    )
    # Build two jobs where JOB_001 uses M1 (stage 1) and JOB_002 uses M4 (stage 1)
    jobs = build_sequential_jobs(cfg, job_count=2, stage_durations_hours=(4.0, 2.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(
            jobs=jobs,
            preferred_machines={
                "JOB_001_OP_1": "M1",
                "JOB_002_OP_1": "M4",
            },
        ),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    fail_repo = HistoricalFailureRepository.from_records(
        [
            FailureRecord(
                failure_id="FAIL_M1_ONLY",
                machine_id="M1",
                timestamp="2015-11-01 01:00:00",
                failed_components=["comp1"],
            )
        ]
    )
    result = ProductionSimulator(cfg, failure_repository=fail_repo).run(
        sched,
        scenario_id="NO_SPURIOUS_CAUSALITY",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 16:00:00",
    )
    graph = build_oeg_from_simulation(result)
    fail_event = next(
        e for e in result.events if e.event_type == EventType.MACHINE_FAILURE
    )
    impact = trace_disruption_impact(graph, fail_event.event_id)

    assert "JOB_001" in impact.affected_jobs
    # JOB_002 ran concurrently on M4 -> must NOT be falsely linked as affected by M1's failure!
    assert "JOB_002" not in impact.affected_jobs
    assert "M4" not in impact.affected_machines


def test_oeg_no_propagation_edges_in_undisrupted_run() -> None:
    cfg = build_three_stage_azure_config(machine_ids=("M1", "M2", "M3"))
    jobs = build_sequential_jobs(cfg, job_count=2, stage_durations_hours=(2.0, 2.0, 2.0))
    sched = TemporaryScheduleAdapter().adapt(
        TemporarySchedulePayload(jobs=jobs),
        cfg,
        start_time="2015-11-01 00:00:00",
    )
    result = ProductionSimulator(cfg).run(
        sched,
        scenario_id="CLEAN_RUN",
        start_time="2015-11-01 00:00:00",
        end_time="2015-11-01 10:00:00",
    )
    graph = build_oeg_from_simulation(result)
    rels = [data["relationship"] for _, _, data in graph.edges(data=True)]
    assert OEGEdgeType.PROPAGATED_TO.value not in rels
    assert OEGEdgeType.CAUSED_BY.value not in rels
    assert OEGEdgeType.INTERRUPTED.value not in rels
    assert OEGEdgeType.DELAYED.value not in rels
