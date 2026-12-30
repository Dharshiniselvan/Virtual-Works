from core.schemas import Machine, ProductionOrder, ImpactResult
from modules.scheduling.optimizer import optimize_schedule


def create_impact(affected=None, delay=0):
    return ImpactResult(
        scenario_id="SC001",
        affected_machine_ids=affected or [],
        production_loss=0,
        delay_hours=delay,
        affected_orders=[],
        severity="low",
        explanation="Test scenario",
    )


def test_flexible_machine_allocation():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter 1",
            production_line="L1",
            status="failed",
            capacity_per_hour=100,
            supported_operations=["CUTTING"],
        ),
        Machine(
            machine_id="M2",
            machine_name="Cutter 2",
            production_line="L1",
            status="running",
            capacity_per_hour=80,
            supported_operations=["CUTTING"],
        ),
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1"],
            remaining_quantity=160,
            due_in_hours=5,
            priority="urgent",
            operation_id="CUTTING",
        )
    ]

    result = optimize_schedule(machines, orders, create_impact(["M1"]))

    assert len(result.tasks) == 1
    assert result.tasks[0].machine_id == "M2"
    assert result.production_achieved == 160

    print("FLEXIBLE MACHINE ALLOCATION TEST PASSED!")


def test_priority_scheduling():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
            supported_operations=["CUTTING"],
        )
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1"],
            remaining_quantity=100,
            due_in_hours=10,
            priority="low",
            operation_id="CUTTING",
        ),
        ProductionOrder(
            order_id="ORD002",
            required_machine_ids=["M1"],
            remaining_quantity=100,
            due_in_hours=10,
            priority="urgent",
            operation_id="CUTTING",
        ),
    ]

    result = optimize_schedule(machines, orders, create_impact())

    assert result.tasks[0].order_id == "ORD002"
    assert result.tasks[0].start_time == 0
    assert result.tasks[1].order_id == "ORD001"
    assert result.tasks[1].start_time == 1

    print("PRIORITY SCHEDULING TEST PASSED!")


def test_incompatible_machine():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Drill",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
            supported_operations=["DRILLING"],
        )
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1"],
            remaining_quantity=100,
            due_in_hours=5,
            priority="high",
            operation_id="CUTTING",
        )
    ]

    result = optimize_schedule(machines, orders, create_impact())

    assert len(result.tasks) == 0
    assert result.status == "failed"

    print("MACHINE COMPATIBILITY TEST PASSED!")


def test_maintenance_machine_exclusion():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="maintenance",
            capacity_per_hour=100,
            supported_operations=["CUTTING"],
        )
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1"],
            remaining_quantity=100,
            due_in_hours=5,
            priority="urgent",
            operation_id="CUTTING",
        )
    ]

    result = optimize_schedule(machines, orders, create_impact())

    assert len(result.tasks) == 0
    assert result.status == "failed"

    print("MAINTENANCE EXCLUSION TEST PASSED!")


def test_affected_machine_recovery():
    machines = [
        Machine(
            machine_id="M1",
            machine_name="Cutter",
            production_line="L1",
            status="running",
            capacity_per_hour=100,
            supported_operations=["CUTTING"],
        )
    ]

    orders = [
        ProductionOrder(
            order_id="ORD001",
            required_machine_ids=["M1"],
            remaining_quantity=100,
            due_in_hours=10,
            priority="high",
            operation_id="CUTTING",
        )
    ]

    result = optimize_schedule(
        machines,
        orders,
        create_impact(["M1"], delay=3),
    )

    assert result.tasks[0].start_time == 3
    assert result.tasks[0].end_time == 4

    print("AFFECTED MACHINE RECOVERY TEST PASSED!")


if __name__ == "__main__":
    test_flexible_machine_allocation()
    test_priority_scheduling()
    test_incompatible_machine()
    test_maintenance_machine_exclusion()
    test_affected_machine_recovery()

    print("\nALL SCHEDULING TESTS PASSED!")