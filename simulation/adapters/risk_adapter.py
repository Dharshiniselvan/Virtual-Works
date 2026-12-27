"""Clean boundary adapter for Janani's Risk Signal module (``handoff/risk_signal``).

Design invariants:
- Never duplicates Janani's model training or schema validation.
- Never exposes ground-truth failure labels (``PdM_failures.csv``).
- Never interprets a missing risk prediction row as a machine failure.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, List, Optional, Sequence

import pandas as pd

from simulation.models.results import RiskSignalSnapshot
from simulation.time_utils import add_hours, compute_time_step, format_timestamp


def _ensure_handoff_on_path() -> None:
    handoff_dir = Path(__file__).resolve().parents[2] / "handoff"
    if handoff_dir.exists() and str(handoff_dir) not in sys.path:
        sys.path.insert(0, str(handoff_dir))


class RiskSignalProvider:
    """Fetches or converts RiskSignals for the simulator without data leakage."""

    def __init__(
        self,
        *,
        preloaded_signals: Optional[Sequence[Any]] = None,
        model_path: Optional[str | Path] = None,
        features_path: Optional[str | Path] = None,
    ) -> None:
        if (model_path is None) != (features_path is None):
            raise ValueError(
                "Pass both 'model_path' and 'features_path', or neither."
            )
        self._use_preloaded = preloaded_signals is not None
        self._preloaded_by_step_machine: dict[tuple[int, str], RiskSignalSnapshot] = {}
        self._preloaded_by_scenario_step_machine: dict[
            tuple[str, int, str], RiskSignalSnapshot
        ] = {}
        self._model = None
        self._feature_columns: Optional[list[str]] = None
        self._features_df = None
        self._model_path = Path(model_path) if model_path else None
        self._features_path = Path(features_path) if features_path else None

        if preloaded_signals is not None:
            for sig in preloaded_signals:
                snap = self._to_snapshot(sig, timestamp=None, start_time=None)
                self._preloaded_by_step_machine[(snap.time_step, snap.machine_id)] = snap
                self._preloaded_by_scenario_step_machine[
                    (snap.scenario_id, snap.time_step, snap.machine_id)
                ] = snap

    @staticmethod
    def _to_snapshot(
        signal: Any,
        *,
        timestamp: Optional[str],
        start_time: Optional[str],
    ) -> RiskSignalSnapshot:
        data = signal.to_dict() if hasattr(signal, "to_dict") else dict(signal)
        ts = timestamp
        if ts is None:
            if "timestamp" in data and data["timestamp"] is not None:
                ts = format_timestamp(data["timestamp"])
            elif start_time is not None:
                ts = format_timestamp(add_hours(start_time, int(data["time_step"])))
            else:
                ts = f"time_step:{int(data['time_step'])}"
        raw_horizon = data.get("horizon")
        if raw_horizon is not None and pd.isna(raw_horizon):
            raw_horizon = None
        elif raw_horizon is not None:
            raw_horizon = int(raw_horizon)
        return RiskSignalSnapshot(
            machine_id=str(data["machine_id"]),
            risk_score=float(data["risk_score"]),
            timestamp=ts,
            time_step=int(data["time_step"]),
            scenario_id=str(data["scenario_id"]),
            horizon=raw_horizon,
            source=str(data["source"]),
            model_version=str(data["model_version"]),
        )

    def _ensure_model_loaded(self) -> None:
        if self._model is not None:
            return
        if self._model_path is None or self._features_path is None:
            return
        _ensure_handoff_on_path()
        from risk_signal.predict import load_features, load_model_artifact

        self._model, self._feature_columns = load_model_artifact(self._model_path)
        self._features_df = load_features(self._features_path)

    def query_at_time(
        self,
        machine_ids: Sequence[str],
        at_time: str,
        start_time: str,
        scenario_id: str,
    ) -> List[RiskSignalSnapshot]:
        """Return available risk signals at ``at_time``.

        Missing rows are cleanly omitted (``skip_missing=True``) and NEVER treated
        as machine failures.
        """
        ts = format_timestamp(at_time)
        step = compute_time_step(ts, start_time=start_time, require_whole_hours=True)

        if self._use_preloaded:
            results: List[RiskSignalSnapshot] = []
            for mid in machine_ids:
                snap = self._preloaded_by_scenario_step_machine.get(
                    (scenario_id, step, mid)
                ) or self._preloaded_by_step_machine.get((step, mid))
                if snap is not None:
                    results.append(
                        snap.model_copy(
                            update={"timestamp": ts, "scenario_id": scenario_id}
                        )
                    )
            return results

        if self._model_path is None or self._features_path is None:
            return []

        self._ensure_model_loaded()
        _ensure_handoff_on_path()
        from risk_signal.predict import predict_risk_signals

        signals = predict_risk_signals(
            machine_ids=list(machine_ids),
            at_time=ts,
            start_time=format_timestamp(start_time),
            scenario_id=scenario_id,
            model=self._model,
            feature_columns=self._feature_columns,
            features_df=self._features_df,
            skip_missing=True,
        )
        return [
            self._to_snapshot(sig, timestamp=ts, start_time=start_time)
            for sig in signals
        ]
