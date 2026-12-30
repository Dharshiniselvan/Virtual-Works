from core.schemas import (
    Machine,
    RiskSignal,
    SimulationResult,
    ProductionOrder,
    ImpactResult,
)


def analyze_impact(
    scenario_id: str,
    machines: list[Machine],
    risk_signals: list[RiskSignal],
    simulation_results: list[SimulationResult],
    orders: list[ProductionOrder],
    assumed_recovery_hours: float = 8.0,
) -> ImpactResult:

    if assumed_recovery_hours < 0:
        raise ValueError("Recovery hours cannot be negative.")

    if not scenario_id:
        raise ValueError("Scenario ID cannot be empty.")

    if any(s.scenario_id != scenario_id for s in risk_signals):
        raise ValueError("Risk signal scenario mismatch.")

    if any(s.scenario_id != scenario_id for s in simulation_results):
        raise ValueError("Simulation scenario mismatch.")

    machine_map = {m.machine_id: m for m in machines}

    if len(machine_map) != len(machines):
        raise ValueError("Duplicate machine IDs found.")

    known_machine_ids = set(machine_map.keys())

    for signal in risk_signals:
        if signal.machine_id not in known_machine_ids:
            raise ValueError(
                f"Unknown machine in risk signal: {signal.machine_id}"
            )

    for result in simulation_results:
        if result.machine_id not in known_machine_ids:
            raise ValueError(
                f"Unknown machine in simulation: {result.machine_id}"
            )

    for order in orders:
        for machine_id in order.required_machine_ids:
            if machine_id not in known_machine_ids:
                raise ValueError(
                    f"Unknown machine in production order: {machine_id}"
                )

    risk_map = {}

    for signal in risk_signals:
        risk_map[signal.machine_id] = max(
            risk_map.get(signal.machine_id, 0.0),
            signal.risk_score,
        )

    simulation_map = {}

    for result in simulation_results:
        simulation_map[result.machine_id] = max(
            simulation_map.get(result.machine_id, 0.0),
            result.downtime_hours,
        )

    downtime_map = {}
    production_loss = 0.0
    affected_machine_ids = []

    for machine_id, machine in machine_map.items():
        risk = risk_map.get(machine_id, 0.0)
        simulated_downtime = simulation_map.get(machine_id, 0.0)

        estimated_downtime = max(
            simulated_downtime,
            risk * assumed_recovery_hours,
        )

        downtime_map[machine_id] = estimated_downtime

        if estimated_downtime > 0:
            affected_machine_ids.append(machine_id)
            production_loss += (
                machine.capacity_per_hour * estimated_downtime
            )

    affected_orders = []
    total_delay = 0.0

    for order in orders:
        order_delay = max(
            (
                downtime_map.get(machine_id, 0.0)
                for machine_id in order.required_machine_ids
            ),
            default=0.0,
        )

        if order_delay > 0:
            affected_orders.append(order.order_id)
            total_delay = max(total_delay, order_delay)

    max_risk = max(risk_map.values(), default=0.0)

    severity_score = max(
        max_risk,
        min(total_delay / assumed_recovery_hours, 1.0)
        if assumed_recovery_hours > 0 else 0.0,
    )

    if severity_score >= 0.75:
        severity = "critical"
    elif severity_score >= 0.50:
        severity = "high"
    elif severity_score >= 0.25:
        severity = "medium"
    else:
        severity = "low"

    explanation = (
        f"{len(affected_machine_ids)} machines affected. "
        f"Estimated production loss: {production_loss:.2f} units. "
        f"{len(affected_orders)} production orders affected."
    )

    return ImpactResult(
        scenario_id=scenario_id,
        affected_machine_ids=affected_machine_ids,
        production_loss=round(production_loss, 2),
        delay_hours=round(total_delay, 2),
        affected_orders=affected_orders,
        severity=severity,
        explanation=explanation,
    )
