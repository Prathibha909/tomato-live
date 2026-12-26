# Architecture

One deployable (Starlette + Uvicorn, one process), split into modules.

    Customer / Restaurant / Rider
              |  HTTP + JWT
           main.py  (routes, validation)
       /       |          |          \
  orders.py  payments.py  support.py  tracking.py (SSE)
       |
   asyncio queue --> dispatch.py (worker + 1 second sweeper)
       |
    store.py (in-memory data, rider grid index)

## Order flow
1. Customer creates an order (Idempotency-Key stops duplicates): PLACED.
2. Signed payment webhook marks it paid.
3. Restaurant moves it to ACCEPTED, then READY.
4. READY puts it on the queue. The worker offers it to the nearest online rider with free capacity.
5. The rider has 30 seconds to accept, otherwise the next rider is offered.
6. Rider moves it to PICKED_UP, then DELIVERED. The customer follows over SSE.

## Choices and trade-offs
- In-memory data: simple and fast, but a restart erases it.
- Single process: check-then-write with no `await` is atomic, but it cannot scale out.
- Grid index for locations: cheap writes and local searches.
- Rule-based support agent: cannot invent a status, but understands few questions.

## Next steps
Postgres for data, Redis GEO for locations, a Redis queue, and an LLM for support.
