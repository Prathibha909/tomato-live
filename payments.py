"""Signed payment webhook: verify, then process only once."""
import hashlib
import hmac
import json
import time

import config
import store
import tracking
from errors import ApiError, invalid


def verify(header, raw):
    try:
        parts = dict(p.strip().split("=", 1) for p in header.split(","))
        stamp = int(parts["t"])
        expected = hmac.new(config.WEBHOOK_SECRET.encode(), f"{stamp}.".encode() + raw,
                            hashlib.sha256).hexdigest()
        ok = hmac.compare_digest(expected.encode(), parts["v1"].encode())
    except (ValueError, KeyError):
        ok = False
    if not ok:
        raise ApiError(401, "BAD_SIGNATURE", "Signature is missing or wrong")
    if abs(time.time() - stamp) > config.WEBHOOK_TOLERANCE:
        raise ApiError(400, "STALE_WEBHOOK", "Timestamp is too old")


def handle(header, raw):
    verify(header, raw)  # check the signature BEFORE reading the data
    try:
        event = json.loads(raw)
        event_id, kind, data = str(event["id"]), event["type"], event["data"]
        order_id, amount = str(data["order_id"]), data["amount"]
    except (ValueError, KeyError, TypeError):
        raise invalid("Webhook body is malformed")
    if event_id in store.payments:
        return {"received": True, "duplicate": True}
    if kind == "payment.succeeded":
        order = store.orders.get(order_id)
        if not order:
            raise ApiError(404, "NOT_FOUND", "Order not found")
        if amount != order["total"]:
            raise ApiError(400, "AMOUNT_MISMATCH", "Amount does not match the order total")
        order["paid"] = True
        tracking.publish(order)
    store.payments.add(event_id)
    return {"received": True, "duplicate": False}
