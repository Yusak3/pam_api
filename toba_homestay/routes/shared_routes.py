"""Endpoints shared by guests, managers, and owners."""
from datetime import datetime

from flask import Blueprint, g, jsonify, request

from toba_homestay.config import WIB

from ..auth import require_roles
from ..database import get_db
from ..services import log_activity
from ..utils import err, now_iso

bp = Blueprint("shared", __name__)

@bp.get("/api/announcements")
@require_roles("guest", "manager", "owner")
def list_announcements():
    rows = (
        get_db()
        .execute(
            "SELECT id, title, body, created_at FROM announcements ORDER BY id DESC"
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.post("/api/announcements")
@require_roles("manager")
def create_announcement():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    if not title or not body:
        return err("Title and body are required", 400)

    db = get_db()
    cur = db.execute(
        "INSERT INTO announcements (title, body, created_at) VALUES (?, ?, ?)",
        (title, body, now_iso()),
    )
    log_activity(g.user["name"], f"Posted announcement: {title}")
    db.commit()
    return jsonify({"id": cur.lastrowid, "message": "Announcement created"}), 201


@bp.delete("/api/announcements/<int:ann_id>")
@require_roles("manager")
def delete_announcement(ann_id: int):
    db = get_db()
    ann = db.execute(
        "SELECT title FROM announcements WHERE id = ?", (ann_id,)
    ).fetchone()
    if not ann:
        return err("Announcement not found", 404)
    db.execute("DELETE FROM announcements WHERE id = ?", (ann_id,))
    log_activity(g.user["name"], f"Deleted announcement: {ann['title']}")
    db.commit()
    return jsonify({"message": "Announcement deleted"})


@bp.get("/api/payments/<int:payment_id>/status")
@require_roles("guest", "manager", "owner")
def payment_status(payment_id: int):
    db = get_db()
    payment = db.execute(
        "SELECT * FROM payments WHERE id = ?", (payment_id,)
    ).fetchone()
    if not payment:
        return err("Payment not found", 404)

    status = payment["status"]
    if status == "pending" and datetime.fromisoformat(
        payment["expires_at"]
    ) < datetime.now(WIB):
        status = "expired"
        db.execute("UPDATE payments SET status = 'expired' WHERE id = ?", (payment_id,))
        db.commit()

    return jsonify({"status": status})
