"""Login, JWT (HS256) and role checks."""
import base64
import hashlib
import hmac
import json
import os
import time

import config
import store
from errors import ApiError


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(text):
    return _b64(hmac.new(config.JWT_SECRET.encode(), text.encode(), hashlib.sha256).digest())


def make_token(user):
    head = _b64(b'{"alg":"HS256","typ":"JWT"}')
    body = _b64(json.dumps({"sub": user["id"], "role": user["role"],
                            "exp": int(time.time()) + 86400}).encode())
    return f"{head}.{body}.{_sign(head + '.' + body)}"


def hash_password(password, salt=None):
    salt = salt or os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 100_000)
    return salt.hex() + ":" + digest.hex()


def check_password(password, stored):
    return bool(stored) and hmac.compare_digest(
        hash_password(password, bytes.fromhex(stored.split(":")[0])), stored)


def current_user(request, *roles):
    """Return the logged-in user, or raise 401 / 403."""
    header = request.headers.get("authorization", "")
    token = header[7:] if header.lower().startswith("bearer ") else request.query_params.get("token", "")
    try:
        head, body, signature = token.split(".")
        if not hmac.compare_digest(signature.encode(), _sign(head + "." + body).encode()):
            raise ValueError
        claims = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
        if claims["exp"] < time.time():
            raise ValueError
        user = store.users[claims["sub"]]
    except (ValueError, KeyError):
        raise ApiError(401, "UNAUTHORIZED", "Missing, invalid or expired token")
    if roles and user["role"] not in roles:
        raise ApiError(403, "FORBIDDEN", "Your role cannot do this")
    return user
