"""In-memory data and the rider location index.

The app runs as ONE process on ONE event loop. Code with no `await` in it
cannot be interrupted by another request, so check-then-write is atomic.
"""
import math
import time
import uuid

import config

users = {}        # id -> {id, role, username, password, location, capacity}
usernames = {}    # username -> user id
orders = {}       # id -> order
offers = {}       # offer id -> offer
idempotency = {}  # (customer id, key) -> (body hash, order id)
payments = set()  # webhook event ids already processed

CELL = 0.01       # grid cell size in degrees, about 1.1 km
grid = {}         # (x, y) -> set of rider ids
rider_pos = {}    # rider id -> (lat, lng, last seen)


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def add_user(role, username=None, password=None, location=None, capacity=2):
    uid = new_id(role)
    users[uid] = {"id": uid, "role": role, "username": username or uid,
                  "password": password, "location": location, "capacity": capacity}
    usernames[users[uid]["username"]] = uid
    return users[uid]


def distance_km(a, b):
    """Haversine distance between two (lat, lng) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = (math.sin((la2 - la1) / 2) ** 2
         + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2)
    return 12742 * math.asin(math.sqrt(h))


def cell_of(lat, lng):
    return (math.floor(lat / CELL), math.floor(lng / CELL))


def save_location(rider_id, lat, lng):
    """O(1) write: move the rider from the old grid cell to the new one."""
    old = rider_pos.get(rider_id)
    if old:
        grid.get(cell_of(old[0], old[1]), set()).discard(rider_id)
    rider_pos[rider_id] = (lat, lng, time.time())
    grid.setdefault(cell_of(lat, lng), set()).add(rider_id)


def is_online(rider_id):
    pos = rider_pos.get(rider_id)
    return bool(pos) and time.time() - pos[2] <= config.OFFLINE_AFTER


def nearby_riders(point, radius_km):
    """Online riders within the radius, nearest first. Only nearby cells are read."""
    cx, cy = cell_of(*point)
    dx = int(radius_km / 111 / CELL) + 1
    dy = int(radius_km / (111 * max(math.cos(math.radians(point[0])), 0.1)) / CELL) + 1
    found = []
    for x in range(cx - dx, cx + dx + 1):
        for y in range(cy - dy, cy + dy + 1):
            for rider_id in grid.get((x, y), ()):
                if is_online(rider_id):
                    d = distance_km(point, rider_pos[rider_id][:2])
                    if d <= radius_km:
                        found.append((d, rider_id))
    return [rider_id for _, rider_id in sorted(found)]


def rider_load(rider_id):
    """Orders being carried PLUS offers still waiting. Both use up capacity."""
    active = sum(1 for o in orders.values()
                 if o["rider_id"] == rider_id and o["status"] in ("READY", "PICKED_UP"))
    waiting = sum(1 for f in offers.values()
                  if f["rider_id"] == rider_id and f["state"] == "PENDING")
    return active + waiting
