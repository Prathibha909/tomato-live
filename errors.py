"""One error format for the whole API, plus input validation helpers."""
import json

from starlette.responses import JSONResponse


class ApiError(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def error_response(status, code, message):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def invalid(message):
    return ApiError(422, "VALIDATION_ERROR", message)


async def read_json(request):
    try:
        body = json.loads(await request.body() or b"{}")
    except ValueError:
        raise ApiError(400, "BAD_JSON", "Body is not valid JSON")
    if not isinstance(body, dict):
        raise invalid("Body must be a JSON object")
    return body


def number(value, name, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise invalid(f"{name} must be a number from {low} to {high}")
    return value


def point(value, name="location"):
    if not isinstance(value, dict):
        raise invalid(f"{name} must be an object with lat and lng")
    lat = number(value.get("lat", value.get("latitude")), f"{name}.lat", -90, 90)
    lng = number(value.get("lng", value.get("longitude")), f"{name}.lng", -180, 180)
    return (float(lat), float(lng))
