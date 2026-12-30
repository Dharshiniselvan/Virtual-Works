from typing import Any, Dict, List, Optional

from simulation.adapters.schedule_adapter import (
    PlannedOperationAssignment,
    SimulatorScheduleInput,
    ScheduleAdapter,
)


class KairosSimulatorAdapter(ScheduleAdapter):
    """Adapts KAIROS optimized assignments for the production simulator."""

    def __init__(self, assignments: List[Dict[str, Any]]):
        self.assignments = assignments

    def adapt(
        self,
        schedule_payload: Any,
        production_config: Any,
        *,
        start_time: Optional[str] = None,
    ) -> SimulatorScheduleInput:

        jobs = schedule_payload.jobs
        schedule_id = schedule_payload.schedule_id

        simulator_assignments = [
            PlannedOperationAssignment(
                job_id=item["job_id"],
                operation_id=item["operation_id"],
                assigned_machine_id=item["assigned_machine_id"],
                planned_start_time=item["planned_start_time"],
                planned_end_time=item["planned_end_time"],
            )
            for item in self.assignments
        ]

        schedule = SimulatorScheduleInput(
            schedule_id=schedule_id,
            jobs=jobs,
            assignments=simulator_assignments,
            scheduled_maintenances=schedule_payload.scheduled_maintenances,
            source_adapter="kairos",
            constraints_validated=True,
            metadata={
                "mode": "kairos_optimized",
                "assignment_count": len(simulator_assignments),
            },
        )

        schedule.validate_against_production(production_config)
        return schedule