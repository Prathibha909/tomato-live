"""HTTP routes. Each one checks the user, validates input and calls a module."""
import contextlib
import random

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse, StreamingResponse
from starlette.routing import Route

import auth
import config
import dispatch
import docs
import orders
import payments
import store
import support
import tracking
from errors import ApiError, error_response, invalid, number, point, read_json


def health(request):
    return JSONResponse({"status": "ok"})


async def register(request):
    body = await read_json(request)
    name, password, role = body.get("username"), body.get("password"), body.get("role")
    if not isinstance(name, str) or not 3 <= len(name) <= 50:
        raise invalid("username must be 3 to 50 characters")
    if not isinstance(password, str) or not 6 <= len(password) <= 100:
        raise invalid("password must be 6 to 100 characters")
    if role not in ("customer", "restaurant", "rider"):
        raise invalid("role must be customer, restaurant or rider")
    location = point(body["location"]) if body.get("location") else None
    if name in store.usernames:
        raise ApiError(409, "USERNAME_TAKEN", "Username already exists")
    user = store.add_user(role, name, auth.hash_password(password), location)
    return JSONResponse({"id": user["id"], "role": role, "token": auth.make_token(user)}, 201)


async def login(request):
    body = await read_json(request)
    user = store.users.get(store.usernames.get(str(body.get("username"))))
    if not user or not auth.check_password(str(body.get("password")), user["password"]):
        raise ApiError(401, "BAD_CREDENTIALS", "Wrong username or password")
    return JSONResponse({"id": user["id"], "role": user["role"], "token": auth.make_token(user)})


async def create_order(request):
    user = auth.current_user(request, "customer")
    body = await read_json(request)
    order, created = orders.create(user, request.headers.get("idempotency-key"), body)
    return JSONResponse(orders.public(order), 201 if created else 200)


async def get_order(request):
    user = auth.current_user(request)
    return JSONResponse(orders.public(orders.get_for(user, request.path_params["id"])))


async def set_status(request):
    user = auth.current_user(request)
    body = await read_json(request)
    new = str(body.get("status", "")).upper()
    if new not in orders.MOVES:
        raise invalid("status is not a known value")
    return JSONResponse(orders.public(orders.change_status(user, request.path_params["id"], new)))


async def track(request):
    user = auth.current_user(request, "customer", "admin")
    order = orders.get_for(user, request.path_params["id"])
    return StreamingResponse(tracking.stream(order), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def own_rider(request):
    user = auth.current_user(request, "rider")
    if user["id"] != request.path_params["id"]:
        raise ApiError(403, "FORBIDDEN", "You can only act as yourself")
    return user


async def location(request):
    rider = own_rider(request)
    lat, lng = point(await read_json(request))
    store.save_location(rider["id"], lat, lng)
    for order in store.orders.values():
        if order["rider_id"] == rider["id"] and order["status"] in ("READY", "PICKED_UP"):
            tracking.publish(order)
    return JSONResponse({"ok": True})


async def list_offers(request):
    rider = own_rider(request)
    dispatch.expire_offers()
    return JSONResponse({"offers": [
        {"offer_id": f["id"], "order_id": f["order_id"]} for f in store.offers.values()
        if f["rider_id"] == rider["id"] and f["state"] == "PENDING"]})


async def accept_offer(request):
    rider = own_rider(request)
    order = dispatch.accept(rider["id"], request.path_params["offerId"])
    return JSONResponse(orders.public(order))


async def webhook(request):
    raw = await request.body()
    return JSONResponse(payments.handle(request.headers.get("x-signature", ""), raw))


async def ask(request):
    user = auth.current_user(request, "customer", "admin")
    return JSONResponse(support.ask(user, await read_json(request)))


async def delays(request):
    auth.current_user(request, "admin")
    result = {}
    for order in store.orders.values():
        reason = support.classify_delay(order)
        if reason != "NO_DELAY":
            result.setdefault(reason, []).append(order["id"])
    return JSONResponse({"delays": result})


async def eval_actors(request):
    if not config.ENABLE_EVAL:
        raise ApiError(404, "NOT_FOUND", "Not found")
    body = await read_json(request)
    lat, lng = point(body.get("near", {"lat": 12.9716, "lng": 77.5946}), "near")
    capacity = int(number(body.get("rider_capacity", 2), "rider_capacity", 1, 20))
    result = {}
    for plural, role in (("riders", "rider"), ("restaurants", "restaurant"), ("customers", "customer")):
        result[plural] = []
        for _ in range(int(number(body.get(plural, 0), plural, 0, 1000))):
            near = (lat + random.uniform(-0.01, 0.01), lng + random.uniform(-0.01, 0.01))
            user = store.add_user(role, location=near, capacity=capacity)
            item = {"id": user["id"], "token": auth.make_token(user)}
            if role == "rider":
                item["capacity"] = capacity
            result[plural].append(item)
    return JSONResponse(result)


async def api_error(request, exc):
    return error_response(exc.status, exc.code, exc.message)


async def http_error(request, exc):
    return error_response(exc.status_code, "HTTP_ERROR", exc.detail)


async def server_error(request, exc):
    return error_response(500, "SERVER_ERROR", "Something went wrong")


@contextlib.asynccontextmanager
async def lifespan(app):
    if config.ADMIN_PASSWORD and "admin" not in store.usernames:
        store.add_user("admin", "admin", auth.hash_password(config.ADMIN_PASSWORD))
    tasks = dispatch.start()
    yield
    for task in tasks:
        task.cancel()


app = Starlette(
    lifespan=lifespan,
    exception_handlers={ApiError: api_error, HTTPException: http_error, Exception: server_error},
    routes=[
        Route("/", health), Route("/health", health),
        Route("/docs", docs.page), Route("/openapi.json", docs.openapi),
        Route("/api/auth/register", register, methods=["POST"]),
        Route("/api/auth/login", login, methods=["POST"]),
        Route("/api/orders", create_order, methods=["POST"]),
        Route("/api/orders/{id}", get_order),
        Route("/api/orders/{id}/status", set_status, methods=["POST"]),
        Route("/api/orders/{id}/track", track),
        Route("/api/riders/{id}/location", location, methods=["POST"]),
        Route("/api/riders/{id}/offers", list_offers),
        Route("/api/riders/{id}/offers/{offerId}/accept", accept_offer, methods=["POST"]),
        Route("/api/payments/webhook", webhook, methods=["POST"]),
        Route("/api/support/ask", ask, methods=["POST"]),
        Route("/api/ops/delays", delays),
        Route("/api/eval/actors", eval_actors, methods=["POST"]),
    ],
)
