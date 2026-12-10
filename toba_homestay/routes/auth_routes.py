"""Login and session endpoints."""
from flask import Blueprint, jsonify, request
from werkzeug.security import check_password_hash

from ..auth import create_token, decode_current_user
from ..database import get_db
from ..utils import err

bp = Blueprint("auth", __name__)

@bp.post("/api/auth/login")
def login():
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return err("Username and password are required", 400)

    db = get_db()

    # Check Manager / Owner first
    user = db.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    if user and check_password_hash(user["password_hash"], password):
        token = create_token({"role": user["role"], "user_id": user["id"]})
        return jsonify(
            {
                "token": token,
                "role": user["role"],
                "name": user["name"],
            }
        )

    # Check active Paid Guest Room Account
    stay = db.execute(
        "SELECT * FROM stays WHERE username = ? AND password_plain = ? AND status = 'active'",
        (username, password),
    ).fetchone()
    if stay:
        room = db.execute(
            "SELECT name FROM rooms WHERE id = ?", (stay["room_id"],)
        ).fetchone()
        token = create_token({"role": "guest", "stay_id": stay["id"]})
        return jsonify(
            {
                "token": token,
                "role": "guest",
                "name": stay["guest_name"],
                "room_name": room["name"] if room else None,
            }
        )

    return err("Invalid credentials or room already checked out", 401)


@bp.get("/api/auth/me")
def me():
    user = decode_current_user()
    if not user:
        return err("Session expired or guest checked out", 401)
    res = {"id": user["id"], "name": user["name"], "role": user["role"]}
    if user.get("room_name"):
        res["room_name"] = user["room_name"]
    return jsonify(res)
