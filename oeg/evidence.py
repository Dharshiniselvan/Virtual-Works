"""Evidence store and provenance helpers for the Operational Evidence Graph."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from oeg.models import EvidenceItem, EvidenceTier, ProvenanceCategory


class EvidenceStore:
    """Maintains indexed, provenance-preserving EvidenceItem objects."""

    def __init__(self) -> None:
        self._items: Dict[str, EvidenceItem] = {}
        self._counter = 0

    def add(
        self,
        *,
        source: str,
        timestamp: str,
        related_entity: str,
        evidence_type: str,
        supporting_event: str,
        tier: EvidenceTier,
        provenance: ProvenanceCategory,
        confidence: Optional[float] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> EvidenceItem:
        self._counter += 1
        ev_id = f"EVID_{self._counter:06d}"
        item = EvidenceItem(
            evidence_id=ev_id,
            source=source,
            timestamp=timestamp,
            related_entity=related_entity,
            evidence_type=evidence_type,
            supporting_event=supporting_event,
            confidence=confidence,
            tier=tier,
            provenance=provenance,
            details=details or {},
        )
        self._items[ev_id] = item
        return item

    def get(self, evidence_id: str) -> EvidenceItem:
        return self._items[evidence_id]

    def all_items(self) -> List[EvidenceItem]:
        return list(self._items.values())

    def by_entity(self, entity_id: str) -> List[EvidenceItem]:
        return [
            item for item in self._items.values() if item.related_entity == entity_id
        ]
