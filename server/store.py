from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional
import time
import uuid


@dataclass
class CheckoutRecord:
    checkout: Dict[str, Any]
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)


class InMemoryStore:
    """
    Simple in-memory store:
      - checkouts_by_id: checkout_id -> CheckoutRecord
      - idempotency: idempotency_key -> checkout_id
    """
    def __init__(self) -> None:
        self.checkouts_by_id: Dict[str, CheckoutRecord] = {}
        self.idempotency: Dict[str, str] = {}

    def new_checkout_id(self) -> str:
        return f"checkout_{uuid.uuid4().hex[:12]}"

    def get_by_idempotency(self, key: str) -> Optional[Dict[str, Any]]:
        cid = self.idempotency.get(key)
        if not cid:
            return None
        rec = self.checkouts_by_id.get(cid)
        return rec.checkout if rec else None

    def save(self, checkout: Dict[str, Any], idempotency_key: Optional[str] = None) -> Dict[str, Any]:
        cid = checkout["id"]
        rec = self.checkouts_by_id.get(cid)
        if rec:
            rec.checkout = checkout
            rec.updated_at = time.time()
        else:
            self.checkouts_by_id[cid] = CheckoutRecord(checkout=checkout)
        if idempotency_key:
            self.idempotency[idempotency_key] = cid
        return checkout

    def get(self, checkout_id: str) -> Optional[Dict[str, Any]]:
        rec = self.checkouts_by_id.get(checkout_id)
        return rec.checkout if rec else None
