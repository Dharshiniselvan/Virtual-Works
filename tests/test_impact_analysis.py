
from core.schemas import (
    Machine,
    RiskSignal,
    SimulationResult,
    ProductionOrder,
)
from modules.impact_analysis.engine import analyze_impact


def test_hybrid_impact_analysis():

    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
        ),
        Machine(
            machine_id="M2",
            machine_name="Drill",
            production_line="L1",
            status="running",
            capacity_per_hour=50,
        ),
        Machine(
            machine_id="M3",
            machine_name="Assembler",
            production_line="L2",
            status="running",
            capacity_per_hour=80,
        ),
    ]

    risk_signals = [
        RiskSignal(
            machine_id="M1",
            risk_score=0.8,
            time_step=0,
            scenario_id="SC001",
            source="model",
            model_version="test-v1",
        ),
        RiskSignal(
            machine_id="M2",
            risk_score=0.2,
            time_step=0,
            scenario_id="SC001",
            source="model",
            model_version="test-v1",
        ),
    ]

    simulations = [
        SimulationResult(
            scenario_id="SC001",
            machine_id="M1",
            production_rate=100,
            output_quantity=500,
            defect_count=5,
            downtime_hours=6,
            simulation_status="completed",
        ),
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1", "M2"],
            remaining_quantity=500,
            due_in_hours=12,
            priority="urgent",
        ),
        ProductionOrder(
            order_id="ORD002",
            required_machine_ids=["M3"],
            remaining_quantity=300,
            due_in_hours=24,
            priority="medium",
        ),
    ]

    result = analyze_impact(
        scenario_id="SC001",
        machines=machines,
        risk_signals=risk_signals,
        simulation_results=simulations,
        orders=orders,
    )

    assert result.production_loss == 720.0
    assert result.affected_machine_ids == ["M1", "M2"]
    assert result.affected_orders == ["ORD001"]
    assert result.severity == "critical"

    print(result.model_dump())
def test_invalid_machine_id():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
        )
    ]

    invalid_signal = [
        RiskSignal(
            machine_id="M99",
            risk_score=0.8,
            time_step=0,
            scenario_id="SC001",
            source="model",
            model_version="test-v1",
        )
    ]

    try:
        analyze_impact(
            scenario_id="SC001",
            machines=machines,
            risk_signals=invalid_signal,
            simulation_results=[],
            orders=[],
        )
    except ValueError as error:
        assert "Unknown machine" in str(error)
        print("INVALID MACHINE TEST PASSED!")
    else:
        raise AssertionError("Invalid machine ID was accepted!")
def test_duplicate_risk_signals():

    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
        )
    ]

    signals = [
        RiskSignal(
            machine_id="M1",
            risk_score=0.4,
            time_step=0,
            scenario_id="SC001",
            source="model",
            model_version="test-v1",
        ),
        RiskSignal(
            machine_id="M1",
            risk_score=0.9,
            time_step=1,
            scenario_id="SC001",
            source="model",
            model_version="test-v1",
        ),
    ]

    result = analyze_impact(
        scenario_id="SC001",
        machines=machines,
        risk_signals=signals,
        simulation_results=[],
        orders=[],
    )

    assert result.production_loss == 720.0
    assert result.affected_machine_ids == ["M1"]
    assert result.severity == "critical"

    print("DUPLICATE RISK SIGNAL TEST PASSED!")
def test_scenario_mismatch():

    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
        )
    ]

    signals = [
        RiskSignal(
            machine_id="M1",
            risk_score=0.8,
            time_step=0,
            scenario_id="SC002",
            source="model",
            model_version="test-v1",
        )
    ]

    try:
        analyze_impact(
            scenario_id="SC001",
            machines=machines,
            risk_signals=signals,
            simulation_results=[],
            orders=[],
        )
    except ValueError as error:
        assert "scenario mismatch" in str(error)
        print("SCENARIO MISMATCH TEST PASSED!")
    else:
        raise AssertionError("Scenario mismatch was accepted!")
if __name__ == "__main__":
    test_invalid_machine_id()
    test_hybrid_impact_analysis()
    test_duplicate_risk_signals()
    test_scenario_mismatch()
    print("ALL IMPACT ANALYSIS TESTS PASSED!")
