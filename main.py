
from datetime import datetime
from typing import Literal

import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, model_validator

from core.schemas import (
    Machine,
    RiskSignal,
    ProductionOrder,
    KAIROSComparisonResponse,
)

from simulation.scenario.config import ScenarioDefinition
from simulation.scenario.runner import ScenarioRunner

from integration.pipeline import run_kairos_pipeline


# --------------------------------------------------
# LOGGING
# --------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("KAIROS")


# --------------------------------------------------
# API REQUEST MODELS
# --------------------------------------------------

class MaintenanceDecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "defer"]
    decided_at: datetime

    deferred_start_time: datetime | None = None
    scheduled_start_time: datetime | None = None
    operator_note: str | None = None

    @model_validator(mode="after")
    def validate_decision(self):
        if self.decision == "defer":
            if self.deferred_start_time is None:
                raise ValueError(
                    "deferred_start_time is required for defer."
                )
            if self.scheduled_start_time is not None:
                raise ValueError(
                    "Deferred decisions cannot have scheduled_start_time."
                )

        elif self.decision == "approve":
            if self.scheduled_start_time is None:
                raise ValueError(
                    "scheduled_start_time is required for approval."
                )
            if self.deferred_start_time is not None:
                raise ValueError(
                    "Approval cannot include deferred_start_time."
                )

        else:
            if (
                self.scheduled_start_time is not None
                or self.deferred_start_time is not None
            ):
                raise ValueError(
                    "Rejected decisions cannot contain scheduling times."
                )

        return self


class KAIROSRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scenario: ScenarioDefinition

    machines: list[Machine] = Field(min_length=1)
    risk_signals: list[RiskSignal] = Field(default_factory=list)
    orders: list[ProductionOrder] = Field(default_factory=list)

    maintenance_decisions: dict[str, MaintenanceDecisionInput] = (
        Field(default_factory=dict)
    )

    priorities: dict[str, float] | None = None

    assumed_recovery_hours: float = Field(
        default=8.0,
        ge=0,
    )

    @model_validator(mode="after")
    def validate_scenario_data(self):
        scenario_id = self.scenario.scenario_id

        machine_ids = {machine.machine_id for machine in self.machines}

        if len(machine_ids) != len(self.machines):
            raise ValueError("Duplicate machine IDs.")

        for signal in self.risk_signals:
            if signal.scenario_id != scenario_id:
                raise ValueError(
                    "Risk signal scenario_id does not match scenario."
                )

            if signal.machine_id not in machine_ids:
                raise ValueError(
                    f"Unknown risk signal machine: {signal.machine_id}"
                )

        for order in self.orders:
            for machine_id in order.required_machine_ids:
                if machine_id not in machine_ids:
                    raise ValueError(
                        f"Unknown machine in order: {machine_id}"
                    )

        for machine_id in self.maintenance_decisions:
            if machine_id not in machine_ids:
                raise ValueError(
                    f"Unknown maintenance decision machine: {machine_id}"
                )

        return self


# --------------------------------------------------
# FASTAPI APPLICATION
# --------------------------------------------------

app = FastAPI(
    title="KAIROS API",
    description=(
        "Hybrid Industrial Digital Twin, "
        "Maintenance Intelligence and Production Optimization API."
    ),
    version="1.0.0",
)


# --------------------------------------------------
# CORS - FRONTEND CONNECTION
# --------------------------------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --------------------------------------------------
# ROOT ENDPOINT
# --------------------------------------------------

@app.get("/")
def root():
    return {
        "application": "KAIROS",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
    }


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "application": "KAIROS",
        "timestamp": datetime.now().isoformat(),
    }


# --------------------------------------------------
# COMPLETE KAIROS PIPELINE
# --------------------------------------------------

@app.post(
    "/api/v1/scenarios/run",
    response_model=KAIROSComparisonResponse,
)
def run_scenario(request: KAIROSRunRequest):

    try:
        logger.info(
            "Starting KAIROS scenario: %s",
            request.scenario.scenario_id,
        )

        # 1. Validate production topology and jobs
        for job in request.scenario.jobs:
            request.scenario.production_config.validate_job(job)

        # 2. Run baseline simulation
        logger.info("Running baseline simulation")

        baseline_runner = ScenarioRunner()

        baseline_result = baseline_runner.run_scenario(
            request.scenario
        )

        logger.info("Baseline simulation completed")

        # 3. Convert maintenance decisions into pipeline format
        decisions = {
            machine_id: decision.model_dump(
                mode="python",
                exclude_none=True,
            )
            for machine_id, decision
            in request.maintenance_decisions.items()
        }

        # 4. Run complete KAIROS pipeline
        logger.info("Running KAIROS optimization pipeline")

        result = run_kairos_pipeline(
            scenario=request.scenario,
            machines=request.machines,
            risk_signals=request.risk_signals,
            orders=request.orders,
            maintenance_decisions=decisions,
            baseline_simulation_result=baseline_result,
            priorities=request.priorities,
            assumed_recovery_hours=request.assumed_recovery_hours,
        )

        logger.info(
            "KAIROS scenario completed: %s",
            request.scenario.scenario_id,
        )

        # 5. Return structured response
        return result

    except ValueError as exc:
        logger.warning("Invalid scenario request: %s", exc)
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except Exception as exc:
        logger.exception("KAIROS pipeline execution failed")

        raise HTTPException(
            status_code=500,
            detail=f"KAIROS pipeline execution failed: {str(exc)}",
        ) from exc


# --------------------------------------------------
# APPLICATION ENTRY POINT
# --------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=True,
    )
