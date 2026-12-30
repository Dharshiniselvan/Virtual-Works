from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MaintenanceDecision(BaseModel):
    """Records an operator's decision on a maintenance recommendation."""

    model_config = ConfigDict(extra="forbid")

    recommendation_id: str = Field(min_length=1)
    machine_id: str = Field(min_length=1)

    decision: Literal["approve", "reject", "defer"]

    decided_at: datetime

    deferred_start_time: Optional[datetime] = None

    operator_note: Optional[str] = None

    @model_validator(mode="after")
    def validate_deferred_start_time(self):
        if self.decision == "defer" and self.deferred_start_time is None:
            raise ValueError(
                "deferred_start_time is required when decision is 'defer'."
            )

        if self.decision != "defer" and self.deferred_start_time is not None:
            raise ValueError(
                "deferred_start_time is only allowed when decision is 'defer'."
            )

        return self
