"""Isolated ground-truth failure loader for the Production Simulator.

SECURITY / ANTI-LEAKAGE BOUNDARY:
This module is the ONLY component permitted to read ``simulator_only/PdM_failures.csv``
or any ground-truth future failure labels. Risk Prediction, Maintenance Decision,
and Scheduling Optimization modules must NEVER import or query this module.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from simulation.time_utils import format_timestamp, parse_timestamp

DEFAULT_FAILURES_CSV_PATH = Path("handoff/simulator_only/PdM_failures.csv")


def format_machine_id(raw_id: int | str) -> str:
    """Normalize machine identifier (e.g. ``1`` or ``'m1'`` -> ``'M1'``)."""
    if isinstance(raw_id, bool):
        raise ValueError(f"Invalid machine ID: {raw_id!r}")
    if isinstance(raw_id, int):
        if raw_id <= 0:
            raise ValueError(f"Machine ID must be positive, got {raw_id}.")
        return f"M{raw_id}"
    cleaned = str(raw_id).strip()
    if cleaned.upper().startswith("M") and cleaned[1:].isdigit():
        return f"M{int(cleaned[1:])}"
    if cleaned.isdigit():
        return f"M{int(cleaned)}"
    raise ValueError(f"Unsupported machine ID format: {raw_id!r}")


class FailureRecord(BaseModel):
    """Ground-truth machine failure event consumed exclusively by the simulator."""

    model_config = ConfigDict(extra="forbid")

    failure_id: str = Field(..., min_length=1)
    machine_id: str = Field(..., min_length=1)
    timestamp: str = Field(..., min_length=1)
    failed_components: List[str] = Field(default_factory=list)
    source: str = Field(default="historical_dataset")


class HistoricalFailureRepository:
    """Loads and filters ground-truth failure records for simulation execution."""

    def __init__(self, records: Sequence[FailureRecord]) -> None:
        self._records = sorted(
            records,
            key=lambda r: (parse_timestamp(r.timestamp), r.machine_id, r.failure_id),
        )

    @property
    def records(self) -> List[FailureRecord]:
        return list(self._records)

    @classmethod
    def from_records(cls, records: Sequence[FailureRecord]) -> "HistoricalFailureRepository":
        return cls(records)

    @classmethod
    def from_csv(
        cls,
        csv_path: str | Path = DEFAULT_FAILURES_CSV_PATH,
        *,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        machine_ids: Optional[Iterable[str]] = None,
    ) -> "HistoricalFailureRepository":
        """Load historical failures from ``PdM_failures.csv`` within the window.

        Simultaneous component failures at the exact same ``(machineID, datetime)``
        are grouped into one machine failure event preserving all component names.
        """
        path = Path(csv_path)
        if not path.exists():
            raise FileNotFoundError(
                f"Ground-truth failure dataset not found at {path.resolve()}."
            )

        df = pd.read_csv(path, parse_dates=["datetime"])
        required = {"datetime", "machineID", "failure"}
        missing = required - set(df.columns)
        if missing:
            raise ValueError(f"Failure CSV is missing columns: {sorted(missing)}")

        df["machine_id"] = df["machineID"].apply(lambda mid: format_machine_id(int(mid)))

        if start_time is not None:
            start_dt = parse_timestamp(start_time)
            df = df[df["datetime"] >= start_dt]
        if end_time is not None:
            end_dt = parse_timestamp(end_time)
            df = df[df["datetime"] <= end_dt]
        if machine_ids is not None:
            allowed = {format_machine_id(mid) for mid in machine_ids}
            df = df[df["machine_id"].isin(allowed)]

        grouped: Dict[Tuple[str, str], List[str]] = {}
        for row in df.itertuples(index=False):
            ts_str = format_timestamp(row.datetime.to_pydatetime())
            key = (row.machine_id, ts_str)
            grouped.setdefault(key, []).append(str(row.failure))

        records: List[FailureRecord] = []
        for idx, ((mid, ts_str), comps) in enumerate(
            sorted(grouped.items(), key=lambda kv: (parse_timestamp(kv[0][1]), kv[0][0])),
            start=1,
        ):
            unique_comps = sorted(set(comps))
            records.append(
                FailureRecord(
                    failure_id=f"FAIL_{mid}_{idx:04d}",
                    machine_id=mid,
                    timestamp=ts_str,
                    failed_components=unique_comps,
                    source="historical_dataset",
                )
            )
        return cls(records)

    def get_failures_for_window(
        self,
        start_time: str,
        end_time: str,
        machine_ids: Optional[Iterable[str]] = None,
    ) -> List[FailureRecord]:
        start_dt = parse_timestamp(start_time)
        end_dt = parse_timestamp(end_time)
        allowed = set(machine_ids) if machine_ids is not None else None
        return [
            rec
            for rec in self._records
            if start_dt <= parse_timestamp(rec.timestamp) <= end_dt
            and (allowed is None or rec.machine_id in allowed)
        ]
