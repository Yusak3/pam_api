"""JWT creation, current-user resolution, and role-protected route decorator."""
from datetime import UTC, datetime, timedelta
from functools import wraps

import jwt
from flask import g, request

from .config import SECRET_KEY
from .database import get_db
from .utils import err


def create_token(payload: dict, hours: int = 72) -> str:
    data = {**payload, "exp": datetime.now(UTC) + timedelta(hours=hours)}
    return jwt.encode(data, SECRET_KEY, algorithm="HS256")


def decode_current_user():
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        return None
    token = auth.split(" ", 1)[1].strip()
    try:
        claims = jwt.decode(token, SECRET_KEY, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None

    db = get_db()
    role = claims.get("role")
    if role == "guest":
        stay = db.execute(
            "SELECT * FROM stays WHERE id = ?", (claims.get("stay_id"),)
        ).fetchone()
        # If guest checked out, return None so endpoints respond with 401
        if not stay or stay["status"] != "active":
            return None
        room = db.execute(
            "SELECT name FROM rooms WHERE id = ?", (stay["room_id"],)
        ).fetchone()
        return {
            "id": stay["id"],
            "stay_id": stay["id"],
            "room_id": stay["room_id"],
            "name": stay["guest_name"],
            "role": "guest",
            "room_name": room["name"] if room else None,
        }
    elif role in ("manager", "owner"):
        user = db.execute(
            "SELECT * FROM users WHERE id = ?", (claims.get("user_id"),)
        ).fetchone()
        if not user:
            return None
        return {
            "id": user["id"],
            "name": user["name"],
            "role": user["role"],
            "room_name": None,
        }
    return None


def require_roles(*allowed_roles):
    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = decode_current_user()
            if not user:
                return err("Unauthorized or guest already checked out", 401)
            if allowed_roles and user["role"] not in allowed_roles:
                return err("Forbidden for your role", 403)
            g.user = user
            return fn(*args, **kwargs)

        return wrapper

    return decorator
