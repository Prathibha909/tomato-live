# Tomato Live: order dispatch and live tracking backend

Python (Starlette + Uvicorn). One deployable, split into modules. API docs: `/docs`.

## Run

    pip install -r requirements.txt
    ENABLE_EVAL=true uvicorn main:app --workers 1

On Windows cmd: `set ENABLE_EVAL=true`, then `uvicorn main:app`.

## Environment variables

| Name | Meaning |
|---|---|
| ENABLE_EVAL | `true` enables `POST /api/eval/actors` |
| WEBHOOK_SECRET | payment webhook secret (default `whsec_aiopen_r2_test`) |
| JWT_SECRET | signs login tokens |
| ADMIN_PASSWORD | creates the user `admin` |

## Modules

| File | Job |
|---|---|
| main.py | routes, input checks |
| auth.py | password hashing, JWT, roles |
| orders.py | state machine, idempotent creation |
| store.py | data, rider grid index |
| dispatch.py | queue, worker, offers, timeouts |
| tracking.py | SSE stream and ETA |
| payments.py | webhook signature and replay protection |
| support.py | support agent with tool calls (rule based, no LLM) |

## Tracking channel

`GET /api/orders/{id}/track` (SSE). Send the Bearer header, or `?token=` from a browser.
Each `update` event has status, rider_location and eta_seconds.

## Design answers

**No double assignment.** One process, one event loop. Checking the order and writing the
rider happen with no `await` between them, so no other request can run in between.
An order holds at most one pending offer. Pending offers count toward rider capacity.

**Late accept.** `accept` checks the expiry time itself and returns 409 `OFFER_EXPIRED`.
The order is queued again and offered to the next rider.

**Location scaling.** A ping is an O(1) move between grid cells, and a search reads only
nearby cells. 100 riders pinging every 5 seconds is 20 writes per second.

## Limits

- Data is kept in memory, so a restart erases it.
- Only one server process can run. To scale out, move locations to Redis GEO, data to
  Postgres, the queue to Redis, and assign riders with an atomic database operation.

## Tests

    pip install pytest requests
    pytest
    python simulate.py http://127.0.0.1:8000
