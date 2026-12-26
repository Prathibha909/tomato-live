"""Async dispatch worker, driven by a queue. Never runs inside an HTTP request."""
import asyncio
import time

import config
import store
import tracking
from errors import ApiError

queue = None  # created when the app starts
queued = set()


def start():
    global queue
    queue = asyncio.Queue()
    queued.clear()
    return [asyncio.create_task(worker()), asyncio.create_task(sweeper())]


def enqueue(order_id):
    if order_id not in queued:
        queued.add(order_id)
        queue.put_nowait(order_id)


def needs_rider(order):
    return order["status"] == "READY" and order["rider_id"] is None and order["offer_id"] is None


def dispatch(order):
    """Offer the order to the nearest rider with free capacity. No await = atomic."""
    if not needs_rider(order):
        return
    candidates = [r for r in store.nearby_riders(order["pickup"], config.RADIUS_KM)
                  if store.rider_load(r) < store.users[r]["capacity"]]
    fresh = [r for r in candidates if r not in order["tried"]]
    if not fresh:
        order["tried"].clear()  # everyone was tried: start another round later
        return
    offer_id = store.new_id("offer")
    store.offers[offer_id] = {"id": offer_id, "order_id": order["id"], "rider_id": fresh[0],
                              "expires": time.time() + config.OFFER_TIMEOUT, "state": "PENDING"}
    order["offer_id"] = offer_id
    order["tried"].add(fresh[0])


def close_offer(order, state):
    offer = store.offers.get(order["offer_id"])
    if offer:
        offer["state"] = state
    order["offer_id"] = None


def expire_offers():
    now = time.time()
    for offer in list(store.offers.values()):
        if offer["state"] == "PENDING" and now >= offer["expires"]:
            close_offer(store.orders[offer["order_id"]], "EXPIRED")
            enqueue(offer["order_id"])


def accept(rider_id, offer_id):
    offer = store.offers.get(offer_id)
    if not offer or offer["rider_id"] != rider_id:
        raise ApiError(404, "NOT_FOUND", "No such offer for this rider")
    order = store.orders[offer["order_id"]]
    if offer["state"] == "ACCEPTED":
        return order  # accepting twice is harmless
    if offer["state"] != "PENDING" or time.time() >= offer["expires"]:
        expire_offers()
        raise ApiError(409, "OFFER_EXPIRED", "This offer is no longer valid")
    if order["status"] != "READY" or order["rider_id"] is not None:
        raise ApiError(409, "OFFER_EXPIRED", "Order is no longer available")
    offer["state"] = "ACCEPTED"
    order["rider_id"] = rider_id
    order["offer_id"] = None
    tracking.publish(order)
    return order


async def worker():
    while True:
        order_id = await queue.get()
        queued.discard(order_id)
        try:
            dispatch(store.orders[order_id])
        except Exception as exc:  # one bad order must not stop the worker
            print("dispatch error", order_id, exc)


async def sweeper():
    """Every second: expire old offers and retry orders still waiting."""
    while True:
        await asyncio.sleep(1)
        expire_offers()
        for order in list(store.orders.values()):  # oldest first
            if needs_rider(order):
                enqueue(order["id"])
