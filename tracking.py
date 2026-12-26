"""Live tracking: order snapshot, ETA and the SSE stream."""
import asyncio
import json

import config
import store

subscribers = {}  # order id -> set of queues, one per connected client


def eta_seconds(order):
    if order["status"] in ("DELIVERED", "CANCELLED"):
        return 0
    pickup, drop = order["pickup"], order["dropoff"]
    pos = store.rider_pos.get(order["rider_id"])
    if order["status"] == "PICKED_UP" and pos:
        km, extra = store.distance_km(pos[:2], drop), 0
    else:
        km = store.distance_km(pickup, drop)
        if pos:
            km += store.distance_km(pos[:2], pickup)
        extra = {"PLACED": 900, "ACCEPTED": 600}.get(order["status"], 120)  # kitchen time
    return int(km / config.SPEED_KMPH * 3600) + extra


def snapshot(order):
    pos = store.rider_pos.get(order["rider_id"])
    return {"order_id": order["id"], "status": order["status"],
            "rider_id": order["rider_id"],
            "rider_location": {"lat": pos[0], "lng": pos[1]} if pos else None,
            "eta_seconds": eta_seconds(order)}


def publish(order):
    for queue in subscribers.get(order["id"], ()):
        queue.put_nowait(snapshot(order))


async def stream(order):
    """Send an event on every change, and at least every 5 seconds."""
    queue = asyncio.Queue()
    subscribers.setdefault(order["id"], set()).add(queue)
    try:
        data = snapshot(order)
        while True:
            yield f"event: update\ndata: {json.dumps(data)}\n\n"
            if data["status"] in ("DELIVERED", "CANCELLED"):
                return
            try:
                data = await asyncio.wait_for(queue.get(), 5)
            except asyncio.TimeoutError:
                data = snapshot(order)
    finally:
        subscribers[order["id"]].discard(queue)
