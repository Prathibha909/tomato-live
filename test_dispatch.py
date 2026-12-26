"""Dispatch race tests.  Run:  pip install pytest   then   pytest"""
import asyncio
import time

import pytest

import dispatch
import store
from errors import ApiError


def setup_function():
    for table in (store.users, store.usernames, store.orders, store.offers,
                  store.grid, store.rider_pos):
        table.clear()


def make_rider(capacity=2):
    rider = store.add_user("rider", capacity=capacity)
    store.save_location(rider["id"], 12.97, 77.59)
    return rider["id"]


def make_order(n):
    store.orders[n] = {"id": n, "status": "READY", "rider_id": None, "offer_id": None,
                       "tried": set(), "pickup": (12.97, 77.59), "dropoff": (12.98, 77.60)}
    return store.orders[n]


def test_never_more_than_capacity():
    rider = make_rider(capacity=2)
    for n in range(10):
        dispatch.dispatch(make_order(str(n)))
        dispatch.dispatch(store.orders[str(n)])
    assert store.rider_load(rider) == 2
    assert len(store.offers) == 2


def test_late_accept_is_rejected_and_order_moves_on():
    async def run():
        dispatch.queue = asyncio.Queue()
        dispatch.queued.clear()
        first = make_rider()
        order = make_order("a")
        dispatch.dispatch(order)
        second = make_rider()
        offer = store.offers[order["offer_id"]]
        offer["expires"] = time.time() - 1
        with pytest.raises(ApiError) as error:
            dispatch.accept(first, offer["id"])
        assert error.value.code == "OFFER_EXPIRED"
        dispatch.dispatch(order)
        assert store.offers[order["offer_id"]]["rider_id"] == second
    asyncio.run(run())
