"""Tests for the read-only FastAPI visualization backend."""

from __future__ import annotations

from fastapi.testclient import TestClient

from backend.app import app

client = TestClient(app)


def test_health_and_scenarios_listing() -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert "NOV2015_PLANNED_MAINT_HANDOFF" in health.json()["scenarios_loaded"]

    scenarios = client.get("/api/scenarios")
    assert scenarios.status_code == 200
    rows = scenarios.json()
    assert len(rows) == 1
    row = rows[0]
    assert row["scenario_id"] == "NOV2015_PLANNED_MAINT_HANDOFF"
    assert row["machine_count"] == 6
    assert row["job_count"] == 4
    assert row["event_count"] == 131
    assert row["has_simulation"] is True
    assert row["has_oeg"] is True
    assert row["oeg_summary"]["node_count"] == 190


def test_simulation_oeg_and_impact_endpoints() -> None:
    sid = "NOV2015_PLANNED_MAINT_HANDOFF"

    sim_resp = client.get(f"/api/scenarios/{sid}/simulation")
    assert sim_resp.status_code == 200
    sim = sim_resp.json()
    assert sim["scenario_metadata"]["scenario_id"] == sid
    assert len(sim["machines"]) == 6
    assert len(sim["events"]) == 131

    oeg_resp = client.get(f"/api/scenarios/{sid}/oeg")
    assert oeg_resp.status_code == 200
    oeg = oeg_resp.json()
    assert oeg["scenario_id"] == sid
    assert len(oeg["nodes"]) == 190
    assert len(oeg["edges"]) == 293
    assert len(oeg["evidence_items"]) == 483

    imp_resp = client.get(f"/api/scenarios/{sid}/impact")
    assert imp_resp.status_code == 200
    imp = imp_resp.json()
    assert "JOB_002" in imp["affected_jobs"]
    assert "JOB_004" in imp["affected_jobs"]
    assert len(imp["propagation_paths"]) > 0


def test_unknown_scenario_returns_404() -> None:
    resp = client.get("/api/scenarios/DOES_NOT_EXIST/simulation")
    assert resp.status_code == 404
