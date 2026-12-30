"""Seeded mock RiskSignal generator for parallel module development.

NOTE: Outputs from this module are synthetic mock values (source="mock"),
NOT trained ML model predictions.
"""

from __future__ import annotations

import random
from typing import Optional, Sequence

import pandas as pd

from .schema import RiskSignal, signals_to_dataframe

DEFAULT_MOCK_VERSION = "mock-v0"


def generate_mock_signals(
    machine_ids: Sequence[str],
    scenario_id: str,
    time_steps: int,
    seed: int = 42,
    horizon: Optional[int] = None,
    model_version: str = DEFAULT_MOCK_VERSION,
) -> list[RiskSignal]:
    """Generate reproducible mock RiskSignal objects for testing and handoffs.

    Every generated signal is explicitly labelled with ``source="mock"``.

    Args:
        machine_ids: Non-empty sequence of machine IDs (e.g. ["M1", "M2"]).
        scenario_id: Scenario identifier (e.g. "SCENARIO_01").
        time_steps: Number of discrete time steps to generate (0 .. time_steps - 1).
        seed: Random seed for reproducible mock values.
        horizon: Optional non-negative prediction horizon in time steps.
        model_version: Label identifying the mock generator version.

    Returns:
        List of validated RiskSignal objects labelled as mock.
    """
    if not machine_ids:
        raise ValueError("machine_ids must not be empty.")
    if isinstance(time_steps, bool) or not isinstance(time_steps, int) or time_steps <= 0:
        raise ValueError(f"time_steps must be a positive integer, got {time_steps!r}.")

    rng = random.Random(seed)
    signals: list[RiskSignal] = []

    for step in range(time_steps):
        for machine_id in machine_ids:
            score = round(rng.random(), 4)
            signals.append(
                RiskSignal(
                    machine_id=machine_id,
                    risk_score=score,
                    time_step=step,
                    scenario_id=scenario_id,
                    horizon=horizon,
                    source="mock",
                    model_version=model_version,
                )
            )

    return signals


def generate_mock_dataframe(
    machine_ids: Sequence[str],
    scenario_id: str,
    time_steps: int,
    seed: int = 42,
    horizon: Optional[int] = None,
    model_version: str = DEFAULT_MOCK_VERSION,
) -> pd.DataFrame:
    """Convenience wrapper returning seeded mock signals as a pandas DataFrame."""
    signals = generate_mock_signals(
        machine_ids=machine_ids,
        scenario_id=scenario_id,
        time_steps=time_steps,
        seed=seed,
        horizon=horizon,
        model_version=model_version,
    )
    return signals_to_dataframe(signals)
