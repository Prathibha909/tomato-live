"""AI support. A small agent picks tools and answers ONLY from their results.

It is rule based: it matches the question, calls tools and fills a template,
so it cannot invent a status.
"""
import time

import orders
import store
import tracking
from errors import invalid

TEXT = {
    "PLACED": "has been placed and is waiting for the restaurant to accept it",
    "ACCEPTED": "is being prepared by the restaurant",
    "READY": "is ready at the restaurant",
    "PICKED_UP": "has been picked up and is on the way",
    "DELIVERED": "has been delivered",
    "CANCELLED": "was cancelled",
}
REASONS = {
    "AWAITING_PAYMENT": "payment has not been confirmed",
    "RESTAURANT_DELAY": "the restaurant is taking longer than usual",
    "NO_RIDER_AVAILABLE": "no rider has accepted it yet",
    "RIDER_OFFLINE": "we have not heard from the rider recently",
    "IN_TRANSIT": "the rider is still travelling",
    "NO_DELAY": "no delay has been detected",
}


def classify_delay(order):
    age = time.time() - order["created_at"]
    if order["status"] in ("DELIVERED", "CANCELLED"):
        return "NO_DELAY"
    if order["status"] == "PLACED" and not order["paid"]:
        return "AWAITING_PAYMENT"
    if order["rider_id"] and not store.is_online(order["rider_id"]):
        return "RIDER_OFFLINE"
    if order["status"] in ("PLACED", "ACCEPTED"):
        return "RESTAURANT_DELAY" if age > 900 else "NO_DELAY"
    if order["status"] == "READY" and not order["rider_id"]:
        return "NO_RIDER_AVAILABLE"
    return "IN_TRANSIT" if age > 1800 else "NO_DELAY"


TOOLS = {"get_order": orders.public, "get_tracking": tracking.snapshot,
         "classify_delay": classify_delay}


def ask(user, body):
    question = body.get("question", body.get("message"))
    if not isinstance(question, str) or not question.strip() or len(question) > 500:
        raise invalid("question is required (up to 500 characters)")
    order_id = body.get("order_id", body.get("orderId"))
    if not order_id:  # default to the customer's latest order
        mine = [o for o in store.orders.values() if o["customer_id"] == user["id"]]
        if not mine:
            return {"answer": "I could not find any order for you.", "order_id": None,
                    "delay_reason": None, "tool_calls": []}
        order_id = mine[-1]["id"]
    order = orders.get_for(user, str(order_id))  # same access check as the API

    calls = []

    def call(name):
        result = TOOLS[name](order)
        calls.append({"tool": name, "result": result})
        return result

    info = call("get_order")
    answer = f"Your order {order['id']} {TEXT[info['status']]}."
    reason = None
    words = question.lower()
    if any(w in words for w in ("late", "delay", "long", "why")):
        reason = call("classify_delay")
        answer += f" Delay check: {REASONS[reason]}."
    if info["status"] not in ("DELIVERED", "CANCELLED"):
        live = call("get_tracking")
        answer += f" Estimated time remaining: about {max(1, round(live['eta_seconds'] / 60))} minutes."
    return {"answer": answer, "order_id": order["id"], "delay_reason": reason, "tool_calls": calls}
