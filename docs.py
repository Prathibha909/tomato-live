"""OpenAPI description and the /docs page."""
from starlette.responses import HTMLResponse, JSONResponse

PAGE = """<!DOCTYPE html><html><head><title>Tomato Live API</title>
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css"></head>
<body><div id="ui"></div>
<script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
<script>SwaggerUIBundle({url:"/openapi.json",dom_id:"#ui"})</script></body></html>"""

LOC = {"lat": 12.9716, "lng": 77.5946}
ROUTES = [
    ("post", "/api/auth/register", "Register", {"username": "asha", "password": "secret123", "role": "customer"}),
    ("post", "/api/auth/login", "Login", {"username": "asha", "password": "secret123"}),
    ("post", "/api/orders", "Create order", {"restaurant_id": "restaurant_x", "items": [{"name": "Dosa", "price": 80, "qty": 2}], "delivery_location": LOC}),
    ("get", "/api/orders/{id}", "Get order", None),
    ("post", "/api/orders/{id}/status", "Change status", {"status": "ACCEPTED"}),
    ("get", "/api/orders/{id}/track", "Live tracking (SSE)", None),
    ("post", "/api/riders/{id}/location", "Rider location ping", LOC),
    ("get", "/api/riders/{id}/offers", "Pending offers", None),
    ("post", "/api/riders/{id}/offers/{offerId}/accept", "Accept offer", None),
    ("post", "/api/payments/webhook", "Signed payment webhook", {"id": "evt_1", "type": "payment.succeeded", "data": {"order_id": "order_x", "amount": 160}}),
    ("post", "/api/support/ask", "AI support", {"question": "Why is my order late?"}),
    ("get", "/api/ops/delays", "Delay reasons (admin)", None),
    ("post", "/api/eval/actors", "Test actors", {"riders": 2, "restaurants": 1, "customers": 1, "near": LOC, "rider_capacity": 2}),
]


def openapi(request):
    paths = {}
    for method, path, summary, example in ROUTES:
        params = [{"name": p[1:-1], "in": "path", "required": True, "schema": {"type": "string"}}
                  for p in path.split("/") if p.startswith("{")]
        if path == "/api/orders" and method == "post":
            params.append({"name": "Idempotency-Key", "in": "header", "required": True, "schema": {"type": "string"}})
        if path.endswith("webhook"):
            params.append({"name": "X-Signature", "in": "header", "required": True, "schema": {"type": "string"}})
        op = {"summary": summary, "parameters": params, "responses": {"200": {"description": "OK"}}}
        if example:
            op["requestBody"] = {"content": {"application/json": {"schema": {"type": "object"}, "example": example}}}
        paths.setdefault(path, {})[method] = op
    return JSONResponse({"openapi": "3.0.3", "info": {"title": "Tomato Live", "version": "1.0"},
                         "paths": paths, "security": [{"bearer": []}],
                         "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}}})


def page(request):
    return HTMLResponse(PAGE)
