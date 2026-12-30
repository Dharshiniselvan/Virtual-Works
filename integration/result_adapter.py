from typing import Any, Dict

from core.schemas import ImpactResult


class KairosResultAdapter:
    """Maps actual simulator outputs into KAIROS impact and metrics data."""

    @staticmethod
    def adapt(simulation_result: Any) -> Dict[str, Any]:
        scenario_metadata = simulation_result.scenario_metadata
        scenario_id = (
            scenario_metadata.scenario_id
            if hasattr(scenario_metadata, "scenario_id")
            else scenario_metadata.get("scenario_id")
        )

        metrics = simulation_result.metrics

        machine_results = []
        for machine in simulation_result.machines:
            machine_results.append({
                "scenario_id": scenario_id,
                "machine_id": machine.machine_id,
                "production_rate": None,
                "output_quantity": None,
                "defect_count": None,
                "downtime_hours": float(machine.downtime_hours),
                "planned_maintenance_downtime_hours": float(
                    machine.planned_maintenance_downtime_hours
                ),
                "unexpected_failure_downtime_hours": float(
                    machine.unexpected_failure_downtime_hours
                ),
                "utilization": float(machine.utilization),
            })

        job_results = []
        for job in simulation_result.jobs:
            job_results.append({
                "job_id": job.job_id,
                "completed": bool(job.completed),
                "delay_hours": float(job.delay_hours),
                "job_status": job.job_status,
                "completed_operations": job.completed_operations,
                "total_operations": job.total_operations,
            })

        production_metrics = {
            "throughput_jobs_per_hour": float(
                metrics.throughput_jobs_per_hour
            ),
            "completed_jobs_count": metrics.completed_jobs_count,
            "total_jobs_count": metrics.total_jobs_count,
            "makespan_hours": float(metrics.makespan_hours),
            "total_job_delay_hours": float(metrics.total_job_delay_hours),
            "planned_maintenance_downtime_hours": float(
                metrics.planned_maintenance_downtime_hours
            ),
            "unexpected_failure_downtime_hours": float(
                metrics.unexpected_failure_downtime_hours
            ),
            "total_downtime_hours": float(metrics.total_downtime_hours),
            "average_machine_utilization": float(
                metrics.average_machine_utilization
            ),
            "machine_utilization": metrics.machine_utilization,
            "planned_maintenance_executions": (
                metrics.planned_maintenance_executions
            ),
            "unexpected_failure_count": metrics.unexpected_failure_count,
            "suppressed_failure_count": metrics.suppressed_failure_count,
        }

        return {
            "scenario_id": scenario_id,
            "machines": machine_results,
            "jobs": job_results,
            "metrics": production_metrics,
            "raw_simulation_result": simulation_result,
        }