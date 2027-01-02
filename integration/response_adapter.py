from typing import Any

from core.schemas import KAIROSComparisonResponse


class KairosResponseAdapter:

    @staticmethod
    def adapt(pipeline_output: dict[str, Any]) -> KAIROSComparisonResponse:

        baseline = dict(pipeline_output["baseline_results"])
        optimized = dict(pipeline_output["optimized_results"])

        # Remove simulator objects; dashboard needs serializable data.
        baseline.pop("raw_simulation_result", None)
        optimized.pop("raw_simulation_result", None)

        return KAIROSComparisonResponse(
            scenario_id=pipeline_output["scenario_id"],
            pipeline_status=pipeline_output["pipeline_status"].lower(),
            risk_signals=pipeline_output["risk_signals"],
            maintenance_recommendations=pipeline_output[
                "maintenance_recommendations"
            ],
            maintenance_decisions=pipeline_output[
                "maintenance_decisions"
            ],
            approved_maintenance_windows=[
                window.model_dump(mode="json")
                if hasattr(window, "model_dump")
                else window
                for window in pipeline_output[
                    "approved_maintenance_windows"
                ]
            ],
            optimized_assignments=pipeline_output[
                "optimized_assignments"
            ],
            baseline_results=baseline,
            optimized_results=optimized,
             baseline_oeg=pipeline_output["baseline_oeg"],
            optimized_oeg=pipeline_output["optimized_oeg"],
            baseline_impact=pipeline_output["baseline_impact"],
            optimized_impact=pipeline_output["optimized_impact"],
           
        )