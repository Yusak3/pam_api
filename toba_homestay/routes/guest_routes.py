"""Authenticated guest dashboard, ordering, billing, and complaint endpoints."""

import uuid
from datetime import datetime, timedelta

from flask import Blueprint, g, jsonify, request

from ..auth import require_roles
from ..config import SETTLEMENT_ACCOUNT, WIB
from ..database import get_db
from ..services import generate_dynamic_qris
from ..utils import err, now_iso

bp = Blueprint("guest", __name__)



@bp.get("/api/guest/dashboard")
@require_roles("guest")
def guest_dashboard():
    db = get_db()
    stay = db.execute(
        "SELECT * FROM stays WHERE id = ?", (g.user["stay_id"],)
    ).fetchone()
    bills = db.execute(
        "SELECT category, amount, status FROM bills WHERE stay_id = ?", (stay["id"],)
    ).fetchall()

    paid_total = sum(b["amount"] for b in bills if b["status"] == "paid")
    unpaid_total = sum(b["amount"] for b in bills if b["status"] == "unpaid")
    total_spent = paid_total + unpaid_total

    cat_map = {}
    for b in bills:
        cat_map[b["category"]] = cat_map.get(b["category"], 0) + b["amount"]

    return jsonify(
        {
            "guest_name": stay["guest_name"],
            "room_name": g.user["room_name"],
            "check_in": stay["check_in"],
            "check_out_deadline": stay["check_out_deadline"],
            "total_spent": total_spent,
            "paid_total": paid_total,
            "unpaid_total": unpaid_total,
            "breakdown": [{"category": k, "amount": v} for k, v in cat_map.items()],
        }
    )


@bp.get("/api/guest/bills")
@require_roles("guest")
def guest_bills():
    rows = (
        get_db()
        .execute(
            "SELECT id, description, category, amount, status, created_at FROM bills WHERE stay_id = ? ORDER BY id DESC",
            (g.user["stay_id"],),
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.get("/api/guest/menu")
@require_roles("guest")
def guest_menu():
    rows = (
        get_db()
        .execute(
            "SELECT id, name, category, price FROM menu_items ORDER BY category, id"
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.post("/api/guest/orders")
@require_roles("guest")
def guest_order():
    data = request.get_json(silent=True) or {}
    item_id = data.get("item_id")
    quantity = int(data.get("quantity") or 1)
    if not item_id or quantity < 1:
        return err("Valid item_id and quantity >= 1 required", 400)

    db = get_db()
    item = db.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone()
    if not item:
        return err("Menu item not found", 404)

    total = item["price"] * quantity
    cur = db.execute(
        "INSERT INTO bills (stay_id, description, category, amount, status, created_at) VALUES (?, ?, ?, ?, 'unpaid', ?)",
        (
            g.user["stay_id"],
            f"{item['name']} x{quantity}",
            item["category"],
            total,
            now_iso(),
        ),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Order added to unpaid bills"}), 201


@bp.post("/api/guest/bills/<int:bill_id>/pay")
@require_roles("guest")
def pay_guest_bill(bill_id: int):
    db = get_db()
    bill = db.execute(
        "SELECT * FROM bills WHERE id = ? AND stay_id = ?",
        (bill_id, g.user["stay_id"]),
    ).fetchone()
    if not bill:
        return err("Bill not found", 404)
    if bill["status"] == "paid":
        return err("Bill is already paid", 409)

    expires_at = (datetime.now(WIB) + timedelta(minutes=15)).isoformat()
    order_ref = f"BILL-{uuid.uuid4().hex[:10].upper()}"
    qris_payload = generate_dynamic_qris(order_ref, bill["amount"])

    cur = db.execute(
        """INSERT INTO payments (order_ref, bill_id, room_name, category, amount, qris_payload, status, expires_at, settlement_account)
           VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
        (
            order_ref,
            bill["id"],
            g.user["room_name"],
            bill["category"],
            bill["amount"],
            qris_payload,
            expires_at,
            SETTLEMENT_ACCOUNT,
        ),
    )
    db.commit()

    return jsonify(
        {
            "payment_id": cur.lastrowid,
            "amount": bill["amount"],
            "qris_payload": qris_payload,
            "expires_at": expires_at,
        }
    ), 201


@bp.get("/api/guest/complaints")
@require_roles("guest")
def guest_complaints():
    rows = (
        get_db()
        .execute(
            "SELECT id, title, description, status, response, created_at FROM complaints WHERE stay_id = ? ORDER BY id DESC",
            (g.user["stay_id"],),
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.post("/api/guest/complaints")
@require_roles("guest")
def create_guest_complaint():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    if not title or not description:
        return err("Title and description are required", 400)

    db = get_db()
    cur = db.execute(
        "INSERT INTO complaints (stay_id, room_name, title, description, status, created_at) VALUES (?, ?, ?, ?, 'open', ?)",
        (g.user["stay_id"], g.user["room_name"], title, description, now_iso()),
    )
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Complaint submitted"}), 201
