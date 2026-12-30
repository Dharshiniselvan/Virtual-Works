"""Material and WIP buffer tracking across production stages (Section 8)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from simulation.models.production import BufferConfig, ProductionConfig
from simulation.models.results import MaterialOutput


@dataclass
class BufferRuntime:
    """Mutable runtime state for a configured material / WIP buffer."""

    config: BufferConfig
    quantity: int
    wip_tokens: List[Tuple[str, int]] = field(default_factory=list)
    movement_event_ids: List[str] = field(default_factory=list)
    shortage_event_ids: List[str] = field(default_factory=list)


class MaterialFlowTracker:
    """Tracks raw material, inter-stage WIP quantities, and finite buffer limits."""

    def __init__(self, config: ProductionConfig) -> None:
        self._config = config
        self._buffers: Dict[str, BufferRuntime] = {}
        self._by_to_stage: Dict[str, List[BufferRuntime]] = {}
        self._by_edge: Dict[Tuple[Optional[str], str], BufferRuntime] = {}
        # Track stage-level input material/WIP consumed or held for reporting.
        self._stage_wip_in_process: Dict[str, int] = {
            s.stage_id: 0 for s in config.stages
        }
        self._stage_material_events: Dict[str, List[str]] = {
            s.stage_id: [] for s in config.stages
        }
        self._stage_shortage_events: Dict[str, List[str]] = {
            s.stage_id: [] for s in config.stages
        }
        # Track job-specific WIP tokens deposited by upstream stages: (to_stage_id, job_id) -> units
        self._job_wip_available: Dict[Tuple[str, str], int] = {}

        for buf in config.buffers:
            rt = BufferRuntime(config=buf, quantity=buf.initial_quantity)
            self._buffers[buf.buffer_id] = rt
            self._by_to_stage.setdefault(buf.to_stage_id, []).append(rt)
            self._by_edge[(buf.from_stage_id, buf.to_stage_id)] = rt

    def get_input_buffer(
        self,
        to_stage_id: str,
        from_stage_id: Optional[str] = None,
    ) -> Optional[BufferRuntime]:
        if (from_stage_id, to_stage_id) in self._by_edge:
            return self._by_edge[(from_stage_id, to_stage_id)]
        candidates = self._by_to_stage.get(to_stage_id, [])
        if from_stage_id is None and candidates:
            return candidates[0]
        return None

    def get_output_buffer(self, from_stage_id: str) -> Optional[BufferRuntime]:
        for (src, _dst), rt in self._by_edge.items():
            if src == from_stage_id:
                return rt
        return None

    def can_consume(
        self,
        stage_id: str,
        job_id: str,
        quantity: int,
        *,
        from_stage_id: Optional[str] = None,
    ) -> bool:
        """Check whether required material/WIP is available for an operation start."""
        if quantity <= 0:
            return True
        buf = self.get_input_buffer(stage_id, from_stage_id=from_stage_id)
        if buf is None:
            return True
        if buf.config.from_stage_id is None:
            return buf.quantity >= quantity
        # Inter-stage WIP buffer: check both overall buffer quantity and job-specific WIP
        # (if initial WIP existed without job attribution, allow generic consumption when
        # no specific job tokens block it; otherwise require the job's own WIP token).
        job_qty = self._job_wip_available.get((stage_id, job_id), 0)
        if job_qty >= quantity:
            return True
        attributed_total = sum(
            qty for (st, _jid), qty in self._job_wip_available.items() if st == stage_id
        )
        unattributed_initial = max(0, buf.quantity - attributed_total)
        return unattributed_initial >= quantity

    def consume(
        self,
        stage_id: str,
        job_id: str,
        quantity: int,
        event_id: str,
        *,
        from_stage_id: Optional[str] = None,
    ) -> Optional[BufferRuntime]:
        """Consume input material/WIP at operation start."""
        self._stage_wip_in_process[stage_id] = (
            self._stage_wip_in_process.get(stage_id, 0) + quantity
        )
        self._stage_material_events.setdefault(stage_id, []).append(event_id)

        buf = self.get_input_buffer(stage_id, from_stage_id=from_stage_id)
        if buf is None or quantity <= 0:
            return buf
        if not self.can_consume(stage_id, job_id, quantity, from_stage_id=from_stage_id):
            raise RuntimeError(
                f"Insufficient material in buffer {buf.config.buffer_id!r} "
                f"for job {job_id!r} at stage {stage_id!r}."
            )

        buf.quantity -= quantity
        if buf.config.from_stage_id is not None:
            key = (stage_id, job_id)
            if self._job_wip_available.get(key, 0) >= quantity:
                self._job_wip_available[key] -= quantity
                if self._job_wip_available[key] == 0:
                    del self._job_wip_available[key]
        buf.movement_event_ids.append(event_id)
        return buf

    def can_deposit_downstream(
        self,
        from_stage_id: str,
        to_stage_id: Optional[str],
        quantity: int,
    ) -> bool:
        """Check whether downstream buffer has capacity for completed output."""
        if quantity <= 0 or to_stage_id is None:
            return True
        buf = self.get_input_buffer(to_stage_id, from_stage_id=from_stage_id)
        if buf is None:
            return True
        return buf.quantity + quantity <= buf.config.capacity

    def deposit_downstream(
        self,
        from_stage_id: str,
        to_stage_id: Optional[str],
        job_id: str,
        quantity: int,
        event_id: str,
    ) -> Optional[BufferRuntime]:
        """Release completed operation output from ``from_stage_id`` into downstream buffer."""
        self._stage_wip_in_process[from_stage_id] = max(
            0, self._stage_wip_in_process.get(from_stage_id, 0) - quantity
        )
        self._stage_material_events.setdefault(from_stage_id, []).append(event_id)

        if to_stage_id is None or quantity <= 0:
            return None

        buf = self.get_input_buffer(to_stage_id, from_stage_id=from_stage_id)
        if buf is None:
            return None
        if buf.quantity + quantity > buf.config.capacity:
            raise RuntimeError(
                f"Buffer {buf.config.buffer_id!r} capacity ({buf.config.capacity}) exceeded: "
                f"current={buf.quantity}, deposit={quantity}."
            )
        buf.quantity += quantity
        self._job_wip_available[(to_stage_id, job_id)] = (
            self._job_wip_available.get((to_stage_id, job_id), 0) + quantity
        )
        buf.movement_event_ids.append(event_id)
        return buf

    def record_shortage(self, stage_id: str, event_id: str, from_stage_id: Optional[str] = None) -> None:
        self._stage_shortage_events.setdefault(stage_id, []).append(event_id)
        buf = self.get_input_buffer(stage_id, from_stage_id=from_stage_id)
        if buf is not None:
            buf.shortage_event_ids.append(event_id)

    def build_outputs(self) -> List[MaterialOutput]:
        outputs: List[MaterialOutput] = []
        for stage in sorted(self._config.stages, key=lambda s: s.sequence_order):
            sid = stage.stage_id
            in_bufs = self._by_to_stage.get(sid, [])
            if in_bufs:
                for buf in in_bufs:
                    outputs.append(
                        MaterialOutput(
                            stage_id=sid,
                            buffer_id=buf.config.buffer_id,
                            material_quantity=buf.quantity,
                            wip_quantity=self._stage_wip_in_process.get(sid, 0)
                            + (buf.quantity if buf.config.from_stage_id is not None else 0),
                            buffer_capacity=buf.config.capacity,
                            material_movement_event_ids=list(buf.movement_event_ids),
                            shortage_event_ids=list(buf.shortage_event_ids),
                        )
                    )
            else:
                outputs.append(
                    MaterialOutput(
                        stage_id=sid,
                        buffer_id=None,
                        material_quantity=0,
                        wip_quantity=self._stage_wip_in_process.get(sid, 0),
                        buffer_capacity=None,
                        material_movement_event_ids=list(
                            self._stage_material_events.get(sid, [])
                        ),
                        shortage_event_ids=list(
                            self._stage_shortage_events.get(sid, [])
                        ),
                    )
                )
        return outputs
