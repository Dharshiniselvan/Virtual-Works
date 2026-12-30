from math import ceil

from core.schemas import (
    Machine,
    ProductionOrder,
    ImpactResult,
    ScheduleTask,
    ScheduleResult,
)


PRIORITY_RANK = {
    "urgent": 0,
    "high": 1,
    "medium": 2,
    "low": 3,
}


def optimize_schedule(
    machines: list[Machine],
    orders: list[ProductionOrder],
    impact: ImpactResult,
) -> ScheduleResult:

    if len({m.machine_id for m in machines}) != len(machines):
        raise ValueError("Duplicate machine IDs found")

    if len({o.order_id for o in orders}) != len(orders):
        raise ValueError("Duplicate production order IDs found")

    machine_map = {m.machine_id: m for m in machines}

    # Validate machine references from production orders
    for order in orders:
        for machine_id in order.required_machine_ids:
            if machine_id not in machine_map:
                raise ValueError(
                    f"Unknown machine ID in order {order.order_id}: {machine_id}"
                )

        if not order.operation_id or not order.operation_id.strip():
            raise ValueError(
                f"Missing operation_id for order {order.order_id}"
            )

    # Validate affected machines
    for machine_id in impact.affected_machine_ids:
        if machine_id not in machine_map:
            raise ValueError(f"Unknown affected machine: {machine_id}")

    # Machines unavailable due to failure or maintenance are excluded.
    eligible_machines = [
        machine
        for machine in machines
        if machine.status in ("running", "warning")
    ]

    # An affected machine is conservatively delayed until recovery.
    machine_available = {
        machine.machine_id: (
            ceil(impact.delay_hours)
            if machine.machine_id in impact.affected_machine_ids
            else 0
        )
        for machine in eligible_machines
    }

    sorted_orders = sorted(
        orders,
        key=lambda order: (
            PRIORITY_RANK[order.priority],
            order.due_in_hours,
        ),
    )

    tasks = []
    total_production = 0
    total_delay = 0.0

    for order in sorted_orders:

        if order.remaining_quantity == 0:
            continue

        operation = order.operation_id.strip().upper()

        candidates = [
            machine
            for machine in eligible_machines
            if operation in {
                op.strip().upper()
                for op in machine.supported_operations
            }
        ]

        if not candidates:
            continue

        # Select the compatible machine with the earliest completion.
        machine_options = []

        for machine in candidates:
            start = machine_available[machine.machine_id]
            duration = max(
                1,
                ceil(order.remaining_quantity / machine.capacity_per_hour),
            )
            end = start + duration

            machine_options.append(
                (
                    end,
                    start,
                    0 if machine.status == "running" else 1,
                    machine.machine_id,
                    machine,
                    duration,
                )
            )

        machine_options.sort(key=lambda option: option[:4])

        end, start, _, _, selected_machine, duration = machine_options[0]

        tasks.append(
            ScheduleTask(
                order_id=order.order_id,
                operation_id=order.operation_id,
                machine_id=selected_machine.machine_id,
                start_time=start,
                end_time=end,
                assigned_quantity=order.remaining_quantity,
            )
        )

        machine_available[selected_machine.machine_id] = end

        total_production += order.remaining_quantity
        total_delay += max(0, end - order.due_in_hours)

    if not tasks:
        status = "failed"
    elif (
        total_production == sum(
            order.remaining_quantity for order in orders
        )
        and total_delay == 0
    ):
        status = "success"
    else:
        status = "partial"

    return ScheduleResult(
        scenario_id=impact.scenario_id,
        strategy="priority_and_earliest_completion",
        tasks=tasks,
        total_delay_hours=round(total_delay, 2),
        production_achieved=total_production,
        status=status,
    )