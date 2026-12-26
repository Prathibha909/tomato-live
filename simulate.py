"""Load test: 100 moving riders, 200 orders. Checks double assignment and capacity.

Run:  pip install requests
      python simulate.py http://127.0.0.1:8000      (server needs ENABLE_EVAL=true)
"""
import collections
import hashlib
import hmac
import json
import random
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import requests

BASE = sys.argv[1].rstrip("/")
ORDERS = int(sys.argv[2]) if len(sys.argv) > 2 else 200
SECRET = b"whsec_aiopen_r2_test"
CITY = {"lat": 12.9716, "lng": 77.5946}


def bearer(actor):
    return {"Authorization": "Bearer " + actor["token"]}


def call(method, path, **kw):
    reply = requests.request(method, BASE + path, timeout=30, **kw)
    reply.raise_for_status()
    return reply.json()


actors = call("POST", "/api/eval/actors", json={"riders": 100, "restaurants": 10,
              "customers": 50, "near": CITY, "rider_capacity": 2})


def ping(rider):
    spot = {k: v + random.uniform(-0.01, 0.01) for k, v in CITY.items()}
    call("POST", f"/api/riders/{rider['id']}/location", json=spot, headers=bearer(rider))


def place(_):
    customer, shop = random.choice(actors["customers"]), random.choice(actors["restaurants"])
    order = call("POST", "/api/orders", json={"restaurant_id": shop["id"], "total": 200},
                 headers={**bearer(customer), "Idempotency-Key": str(uuid.uuid4())})
    raw = json.dumps({"id": "evt_" + order["id"], "type": "payment.succeeded",
                      "data": {"order_id": order["id"], "amount": order["total"]}}).encode()
    stamp = int(time.time())
    signature = hmac.new(SECRET, f"{stamp}.".encode() + raw, hashlib.sha256).hexdigest()
    call("POST", "/api/payments/webhook", data=raw,
         headers={"X-Signature": f"t={stamp},v1={signature}"})
    for status in ("ACCEPTED", "READY"):
        call("POST", f"/api/orders/{order['id']}/status", json={"status": status}, headers=bearer(shop))
    return order["id"]


winners = collections.defaultdict(set)  # order id -> riders who got it
carrying = collections.defaultdict(list)
worst_load = 0

with ThreadPoolExecutor(20) as pool:
    list(pool.map(ping, actors["riders"]))
    ids = list(pool.map(place, range(ORDERS)))
    print("placed", len(ids))
    done, start = 0, time.time()

    def work(rider):
        global worst_load, done
        ping(rider)
        for order_id in carrying.pop(rider["id"], []):  # deliver last round's orders
            for status in ("PICKED_UP", "DELIVERED"):
                call("POST", f"/api/orders/{order_id}/status", json={"status": status}, headers=bearer(rider))
            done += 1
        for offer in call("GET", f"/api/riders/{rider['id']}/offers", headers=bearer(rider))["offers"]:
            reply = requests.post(f"{BASE}/api/riders/{rider['id']}/offers/{offer['offer_id']}/accept",
                                  headers=bearer(rider), timeout=30)
            if reply.ok:
                winners[offer["order_id"]].add(rider["id"])
                carrying[rider["id"]].append(offer["order_id"])
        worst_load = max(worst_load, len(carrying.get(rider["id"], [])))

    while (len(winners) < ORDERS or carrying) and time.time() - start < 120:
        list(pool.map(work, actors["riders"]))
        time.sleep(1)

double = sum(1 for riders in winners.values() if len(riders) > 1)
print(f"assigned={len(winners)} delivered={done} double_assigned={double} "
      f"max_load={worst_load} seconds={time.time() - start:.0f}")
