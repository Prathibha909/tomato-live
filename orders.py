"""Orders and the state machine."""
import hashlib
import json
import time

import dispatch
import store
import tracking
from errors import ApiError, invalid, number, point

# current status -> {next status: roles allowed to make the move}
MOVES = {
    "PLACED": {"ACCEPTED": {"restaurant", "admin"},
               "CANCELLED": {"customer", "restaurant", "admin"}},
    "ACCEPTED": {"READY": {"restaurant", "admin"},
                 "CANCELLED": {"customer", "restaurant", "admin"}},
    "READY": {"PICKED_UP": {"rider", "admin"},
              "CANCELLED": {"restaurant", "admin"}},
    "PICKED_UP": {"DELIVERED": {"rider", "admin"}},
    "DELIVERED": {},
    "CANCELLED": {},
}


def public(order):
    keys = ("id", "status", "total", "items", "customer_id", "restaurant_id",
            "rider_id", "paid", "created_at")
    return {**{k: order[k] for k in keys}, "eta_seconds": tracking.eta_seconds(order)}


def create(customer, key, body):
    """Returns (order, created). The same key returns the same order."""
    if not key or len(key) > 200:
        raise invalid("Idempotency-Key header is required")
    body_hash = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    slot = (customer["id"], key)
    if slot in store.idempotency:
        old_hash, order_id = store.idempotency[slot]
        if old_hash != body_hash:
            raise ApiError(409, "IDEMPOTENCY_CONFLICT", "Key already used with a different body")
        return store.orders[order_id], False

    restaurant = store.users.get(str(body.get("restaurant_id", body.get("restaurantId"))))
    if not restaurant or restaurant["role"] != "restaurant":
        raise invalid("restaurant_id must be an existing restaurant")
    items = body.get("items", [])
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise invalid("items must be a list of objects")
    total = body.get("total", body.get("amount"))
    if total is None:
        total = sum(number(i.get("price", 100), "price", 0, 100000)
                    * number(i.get("qty", i.get("quantity", 1)), "qty", 1, 100)
                    for i in items) or 100
    number(total, "total", 0, 10_000_000)

    pickup = restaurant["location"] or (12.9716, 77.5946)
    drop = body.get("delivery_location", body.get("dropoff"))
    dropoff = point(drop, "delivery_location") if drop else (customer["location"] or pickup)

    order_id = store.new_id("order")
    store.orders[order_id] = {
        "id": order_id, "status": "PLACED", "total": total, "items": items,
        "customer_id": customer["id"], "restaurant_id": restaurant["id"],
        "rider_id": None, "offer_id": None, "tried": set(), "paid": False,
        "pickup": pickup, "dropoff": dropoff, "created_at": time.time(),
        "ready_at": None,
    }
    store.idempotency[slot] = (body_hash, order_id)
    return store.orders[order_id], True


def get_for(user, order_id):
    """Only people involved in an order (or admin) may see it."""
    order = store.orders.get(order_id)
    if not order:
        raise ApiError(404, "NOT_FOUND", "Order not found")
    mine = {"customer": order["customer_id"], "restaurant": order["restaurant_id"],
            "rider": order["rider_id"]}
    if user["role"] != "admin" and mine.get(user["role"]) != user["id"]:
        raise ApiError(403, "FORBIDDEN", "This is not your order")
    return order


def change_status(user, order_id, new):
    order = get_for(user, order_id)
    allowed = MOVES[order["status"]].get(new)
    if allowed is None:
        raise ApiError(409, "ILLEGAL_TRANSITION", f"Cannot go from {order['status']} to {new}")
    if user["role"] not in allowed:
        raise ApiError(403, "FORBIDDEN", f"A {user['role']} cannot set {new}")
    if new == "ACCEPTED" and not order["paid"]:
        raise ApiError(409, "PAYMENT_REQUIRED", "Payment has not succeeded yet")
    if new == "PICKED_UP" and not order["rider_id"]:
        raise ApiError(409, "NO_RIDER", "No rider has accepted this order")
    order["status"] = new
    if new == "READY":
        order["ready_at"] = time.time()
        dispatch.enqueue(order_id)  # the worker does the rest
    if new in ("DELIVERED", "CANCELLED"):
        dispatch.close_offer(order, "EXPIRED")
    tracking.publish(order)
    return order
