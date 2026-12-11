"""Unauthenticated catalog and public booking endpoints."""

import json
import uuid
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request, url_for

from ..config import SETTLEMENT_ACCOUNT, WIB
from ..database import get_db
from ..services import generate_dynamic_qris
from ..utils import err

bp = Blueprint("public", __name__)


@bp.get("/api/public/ads")
def public_ads():
    rows = (
        get_db()
        .execute("SELECT id, title, description, image_url FROM ads")
        .fetchall()
    )
    return jsonify(
        [
            {
                "id": r["id"],
                "title": r["title"],
                "description": r["description"],
                "image_url": url_for("static", filename=r["image_url"], _external=True)
                if r["image_url"]
                else None,
            }
            for r in rows
        ]
    )


@bp.get("/api/public/rooms")
def public_rooms():
    rows = (
        get_db()
        .execute(
            "SELECT id, name, type, capacity, price_per_night, status, image_url, description FROM rooms ORDER BY id ASC"
        )
        .fetchall()
    )
    result = []
    for r in rows:
        item = dict(r)
        path = item.get("image_url")
        if path and not path.startswith(("http://", "https://")):
            item["image_url"] = url_for("static", filename=path, _external=True)
        result.append(item)
    return jsonify(result)


def _create_booking_flow(
    room_id: int, guest_name: str, phone: str, nights: int, check_in: str
):
    db = get_db()
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if not room:
        return err("Room not found", 404)

    # if room["status"] != "available":
    #    return err("Room is not available", 409)

    if nights < 1:
        return err("Nights must be at least 1", 400)

    amount = room["price_per_night"] * nights
    expires_at = (datetime.now(WIB) + timedelta(minutes=15)).isoformat()
    order_ref = f"BOOK-{uuid.uuid4().hex[:10].upper()}"
    qris_payload = generate_dynamic_qris(order_ref, amount)

    cur = db.execute(
        """INSERT INTO bookings (room_id, guest_name, phone, nights, check_in, amount, qris_payload, status, expires_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
        (
            room["id"],
            guest_name,
            phone,
            nights,
            check_in,
            amount,
            qris_payload,
            expires_at,
        ),
    )
    booking_id = cur.lastrowid

    db.execute(
        """INSERT INTO payments (order_ref, booking_id, room_name, category, amount, qris_payload, status, expires_at, settlement_account)
           VALUES (?, ?, ?, 'room', ?, ?, 'pending', ?, ?)""",
        (
            order_ref,
            booking_id,
            room["name"],
            amount,
            qris_payload,
            expires_at,
            SETTLEMENT_ACCOUNT,
        ),
    )
    db.commit()

    return jsonify(
        {
            "booking_id": booking_id,
            "amount": amount,
            "qris_payload": qris_payload,
            "expires_at": expires_at,
        }
    ), 201


@bp.post("/api/bookings")
def create_booking():
    data = request.get_json(silent=True) or {}
    room_id = data.get("room_id")
    guest_name = (data.get("guest_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    nights = int(data.get("nights") or 1)
    check_in = (data.get("check_in") or datetime.now(WIB).strftime("%Y-%m-%d")).strip()

    if not room_id or not guest_name or not phone:
        return err("room_id, guest_name, and phone are required", 400)

    return _create_booking_flow(int(room_id), guest_name, phone, nights, check_in)


@bp.get("/api/bookings/<int:booking_id>/status")
def booking_status(booking_id: int):
    db = get_db()
    booking = db.execute(
        "SELECT * FROM bookings WHERE id = ?", (booking_id,)
    ).fetchone()
    if not booking:
        return err("Booking not found", 404)

    status = booking["status"]
    if status == "pending" and datetime.fromisoformat(
        booking["expires_at"]
    ) < datetime.now(WIB):
        status = "expired"
        db.execute("UPDATE bookings SET status = 'expired' WHERE id = ?", (booking_id,))
        db.commit()

    res = {"status": status}
    if status == "paid" and booking["account_json"]:
        res["account"] = json.loads(booking["account_json"])
    return jsonify(res)


def _has_booking_conflict(room_id, check_in, check_out):
    """Check if the request_booking_range is possible against booked_range"""
    now = datetime.now(WIB).isoformat()
    db = get_db()

    conflict = db.execute(
        """
            SELECT EXISTS (
              SELECT 1
              FROM bookings
              WHERE room_id = ?
                AND (
                  status = 'paid'
                  OR (status = 'pending' AND expires_at > ?)
                )
                AND check_in < ?
                AND date(check_in, '+' || nights || ' days') > ?
            )
        """,
        (room_id, now, check_out, check_in),
    ).fetchone()[0]

    return bool(conflict)


@bp.get("/api/public/check_available/<int:room_id>")
def check_available(room_id):
    """Check room availability on certain range"""
    db = get_db()

    check_in = request.args.get("check_in", "").strip()
    check_out = request.args.get("check_out", "").strip()

    if not check_in or not check_out:
        return err("check_in and check_out are required", 400)

    try:
        start = date.fromisoformat(check_in)
        end = date.fromisoformat(check_out)
    except ValueError:
        return err("Dates must use YYYY-MM-DD format", 400)

    if end <= start:
        return err("check_out must be after check_in", 400)

    room = db.execute(
        "SELECT id, status FROM rooms WHERE id = ?",
        (room_id,),
    ).fetchone()

    if not room:
        return err("Room not found", 404)

    # Maintenance blocks all dates.
    # Occupied does NOT automatically mean unavailable.
    if room["status"] == "maintenance":
        return jsonify(
            {
                "room_id": room_id,
                "available": False,
                "reason": "maintenance",
            }
        )

    conflict = _has_booking_conflict(
        room_id,
        check_in,
        check_out,
    )

    return jsonify(
        {
            "room_id": room_id,
            "check_in": check_in,
            "check_out": check_out,
            "available": not conflict,
        }
    )
