from __future__ import annotations

from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta, timezone

UCP_VERSION = "2026-01-11"

# Minimal fake catalog
CATALOG = {
    "item_123": {"id": "item_123", "title": "Blue Jeans", "price": 5000},  # cents
    "item_456": {"id": "item_456", "title": "White Sneakers", "price": 7500},
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _expires_iso(minutes: int = 30) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _ucp_caps_for_response() -> Dict[str, Any]:
    # Matches the response shape in the MCP binding examples.
    return {
        "ucp": {
            "version": UCP_VERSION,
            "capabilities": [
                {"name": "dev.ucp.shopping.checkout", "version": UCP_VERSION},
                {"name": "dev.ucp.shopping.fulfillment", "version": UCP_VERSION},
            ],
        }
    }


def _normalize_line_items(line_items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for li in line_items:
        item_id = (li.get("item") or {}).get("id")
        qty = int(li.get("quantity", 1))
        item = CATALOG.get(item_id, {"id": item_id, "title": "Unknown Item", "price": 1000})
        subtotal = item["price"] * qty
        out.append({
            "id": item["id"],
            "item": {"id": item["id"], "title": item["title"], "price": item["price"]},
            "quantity": qty,
            "totals": [
                {"type": "subtotal", "amount": subtotal},
                {"type": "total", "amount": subtotal},
            ],
        })
    return out


def _build_default_fulfillment(line_item_ids: List[str], fulfillment_in: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Build a simple fulfillment structure with one shipping method and two options.
    If client already provides fulfillment, we incorporate destinations and selections.
    """
    dest = None
    if fulfillment_in:
        methods = fulfillment_in.get("methods") or []
        if methods:
            destinations = methods[0].get("destinations") or []
            if destinations:
                dest = destinations[0]

    return {
        "methods": [
            {
                "id": "shipping_1",
                "type": "shipping",
                "line_item_ids": line_item_ids,
                "selected_destination_id": "dest_home",
                "destinations": [
                    {
                        "id": "dest_home",
                        "street_address": (dest or {}).get("street_address", "123 Main St"),
                        "address_locality": (dest or {}).get("address_locality", "Springfield"),
                        "address_region": (dest or {}).get("address_region", "IL"),
                        "postal_code": (dest or {}).get("postal_code", "62701"),
                        "address_country": (dest or {}).get("address_country", "US"),
                    }
                ],
                "groups": [
                    {
                        "id": "package_1",
                        "line_item_ids": line_item_ids,
                        "selected_option_id": None,
                        "options": [
                            {
                                "id": "standard",
                                "title": "Standard Shipping",
                                "description": "Arrives in 5-7 business days",
                                "totals": [{"type": "total", "amount": 500}],
                            },
                            {
                                "id": "express",
                                "title": "Express Shipping",
                                "description": "Arrives in 2-3 business days",
                                "totals": [{"type": "total", "amount": 1000}],
                            },
                        ],
                    }
                ],
            }
        ]
    }


def _extract_selected_shipping_fee(fulfillment: Dict[str, Any]) -> int:
    try:
        group = fulfillment["methods"][0]["groups"][0]
        sel = group.get("selected_option_id")
        for opt in group.get("options", []):
            if opt.get("id") == sel:
                # option totals include a "total" amount for shipping fee
                for t in opt.get("totals", []):
                    if t.get("type") == "total":
                        return int(t.get("amount", 0))
    except Exception:
        pass
    return 0


def _needs_escalation(checkout: Dict[str, Any]) -> bool:
    # For PoC: if a flag is set, force escalation to demonstrate continue_url.
    return bool(checkout.get("_demo_force_escalation"))


def _recompute_status_and_messages(checkout: Dict[str, Any]) -> Dict[str, Any]:
    messages: List[Dict[str, Any]] = []

    # Determine if shipping option selected
    shipping_ok = False
    try:
        group = checkout["fulfillment"]["methods"][0]["groups"][0]
        shipping_ok = bool(group.get("selected_option_id"))
    except Exception:
        shipping_ok = False

    # Determine if payment instrument provided
    pay_instruments = ((checkout.get("payment") or {}).get("instruments") or [])
    payment_ok = len(pay_instruments) > 0

    if _needs_escalation(checkout):
        checkout["status"] = "requires_escalation"
        messages.append({
            "type": "error",
            "code": "buyer_review_required",
            "severity": "requires_buyer_review",
            "content": "Buyer review is required for this order (demo escalation)."
        })
        checkout["messages"] = messages
        return checkout

    if not shipping_ok:
        messages.append({
            "type": "error",
            "code": "missing_shipping_selection",
            "severity": "recoverable",
            "content": "Select a shipping option (set fulfillment.methods[0].groups[0].selected_option_id)."
        })
    if not payment_ok:
        messages.append({
            "type": "error",
            "code": "missing_payment_instrument",
            "severity": "recoverable",
            "content": "Provide a payment instrument (set payment.instruments[0])."
        })

    if messages:
        checkout["status"] = "incomplete"
    else:
        checkout["status"] = "ready_for_complete"

    checkout["messages"] = messages
    return checkout


def _recompute_totals(checkout: Dict[str, Any]) -> Dict[str, Any]:
    subtotal = 0
    for li in checkout.get("line_items", []):
        for t in li.get("totals", []):
            if t.get("type") == "subtotal":
                subtotal += int(t.get("amount", 0))
                break

    shipping_fee = _extract_selected_shipping_fee(checkout.get("fulfillment", {}))
    total = subtotal + shipping_fee

    totals = [
        {"type": "subtotal", "amount": subtotal},
    ]
    if shipping_fee:
        totals.append({"type": "fulfillment", "display_text": "Shipping", "amount": shipping_fee})
    totals.append({"type": "total", "amount": total})

    checkout["totals"] = totals
    return checkout


def create_checkout_resource(
    checkout_id: str,
    params: Dict[str, Any],
    base_https: str,
) -> Dict[str, Any]:
    buyer = params.get("buyer") or {}
    currency = params.get("currency", "USD")
    line_items_in = params.get("line_items") or []
    line_items = _normalize_line_items(line_items_in)
    line_item_ids = [li["id"] for li in line_items]

    fulfillment_in = params.get("fulfillment")
    fulfillment = _build_default_fulfillment(line_item_ids, fulfillment_in)

    payment_in = params.get("payment") or {}
    payment = {
        "handlers": [
            {
                "id": "handler_1",
                "name": "com.example.vendor.delegate_payment",
                "version": UCP_VERSION,
                "spec": "https://example.vendor.com/specs/delegate-payment",
                "config_schema": "https://example.vendor.com/schemas/delegate-payment-config.json",
                "instrument_schemas": [
                    "https://example.vendor.com/schemas/delegate-payment-instrument.json"
                ],
                "config": {},
            }
        ],
        "instruments": payment_in.get("instruments") or [],
    }

    checkout: Dict[str, Any] = {
        **_ucp_caps_for_response(),
        "id": checkout_id,
        "status": "incomplete",
        "buyer": buyer,
        "line_items": line_items,
        "currency": currency,
        "fulfillment": fulfillment,
        "payment": payment,
        "links": [
            {"type": "privacy_policy", "url": f"{base_https}/privacy"},
            {"type": "terms_of_service", "url": f"{base_https}/terms"},
        ],
        "continue_url": f"{base_https}/checkout-ui/{checkout_id}",
        "expires_at": _expires_iso(),
        "created_at": _now_iso(),
        "updated_at": _now_iso(),
    }

    checkout = _recompute_totals(checkout)
    checkout = _recompute_status_and_messages(checkout)
    return checkout


def apply_update(
    checkout: Dict[str, Any],
    update_payload: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Applies update_checkout payload per MCP binding identifier pattern:
    - top-level 'id' identifies checkout
    - payload MUST NOT contain checkout.id (we ignore if present)
    """
    update_payload = dict(update_payload)
    update_payload.pop("id", None)

    # Shallow merge: update buyer, fulfillment, payment, line_items if provided
    for k in ["buyer", "fulfillment", "payment", "line_items", "currency"]:
        if k in update_payload and update_payload[k] is not None:
            checkout[k] = update_payload[k]

    checkout["updated_at"] = _now_iso()

    # Ensure payment.instruments exists if payment updated
    if "payment" in checkout:
        checkout["payment"].setdefault("instruments", [])

    checkout = _recompute_totals(checkout)
    checkout = _recompute_status_and_messages(checkout)
    return checkout


def complete_checkout(checkout: Dict[str, Any]) -> Dict[str, Any]:
    if checkout.get("status") != "ready_for_complete":
        # Keep it simple: refuse completion until ready.
        checkout["status"] = checkout.get("status", "incomplete")
        msgs = checkout.get("messages") or []
        msgs.append({
            "type": "error",
            "code": "not_ready_for_complete",
            "severity": "recoverable",
            "content": "Checkout not ready. Resolve messages then retry complete_checkout."
        })
        checkout["messages"] = msgs
        return checkout

    checkout["status"] = "completed"
    checkout["messages"] = []
    checkout["order_confirmation"] = {
        "order_id": f"order_{checkout['id']}",
        "placed_at": _now_iso(),
        "total": next((t["amount"] for t in checkout.get("totals", []) if t.get("type") == "total"), 0),
        "currency": checkout.get("currency", "USD"),
    }
    # terminal: omit continue_url per spec guidance, but leaving it doesn’t break demos.
    checkout.pop("continue_url", None)
    checkout["updated_at"] = _now_iso()
    return checkout


def cancel_checkout(checkout: Dict[str, Any]) -> Dict[str, Any]:
    checkout["status"] = "canceled"
    checkout["messages"] = []
    checkout.pop("continue_url", None)
    checkout["updated_at"] = _now_iso()
    return checkout
