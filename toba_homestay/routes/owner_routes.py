"""Owner-only financial analytics and audit views."""
from datetime import datetime, timedelta

from flask import Blueprint, jsonify, request

from ..auth import require_roles
from ..config import WIB
from ..database import get_db

bp = Blueprint("owner", __name__)

@bp.get("/api/owner/analytics")
@require_roles("owner")
def owner_analytics():
    range_param = request.args.get("range", "30d")
    days = {"7d": 7, "30d": 30, "90d": 90}.get(range_param, 30)
    cutoff = (datetime.now(WIB) - timedelta(days=days)).isoformat()

    db = get_db()
    paid_rows = db.execute(
        "SELECT category, amount, paid_at FROM payments WHERE status = 'paid' AND paid_at >= ?",
        (cutoff,),
    ).fetchall()

    total_revenue = sum(r["amount"] for r in paid_rows)

    rooms = db.execute("SELECT status FROM rooms").fetchall()
    occupancy_rate = (
        round(
            (sum(1 for r in rooms if r["status"] == "occupied") / len(rooms)) * 100, 1
        )
        if rooms
        else 0
    )

    bookings_count = db.execute(
        "SELECT COUNT(*) FROM bookings WHERE status = 'paid' AND check_in >= ?",
        ((datetime.now(WIB) - timedelta(days=days)).strftime("%Y-%m-%d"),),
    ).fetchone()[0]

    pending_bills = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM bills WHERE status = 'unpaid'"
    ).fetchone()[0]
    pending_bookings = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM bookings WHERE status = 'pending'"
    ).fetchone()[0]

    by_day_map = {}
    by_cat_map = {}
    for r in paid_rows:
        day_str = (r["paid_at"] or "")[:10]
        if day_str:
            by_day_map[day_str] = by_day_map.get(day_str, 0) + r["amount"]
        by_cat_map[r["category"]] = by_cat_map.get(r["category"], 0) + r["amount"]

    return jsonify(
        {
            "total_revenue": total_revenue,
            "occupancy_rate": occupancy_rate,
            "bookings_count": bookings_count,
            "pending_amount": pending_bills + pending_bookings,
            "revenue_by_day": [
                {"date": d, "amount": a} for d, a in sorted(by_day_map.items())
            ],
            "by_category": [
                {"category": c, "amount": a} for c, a in by_cat_map.items()
            ],
        }
    )


@bp.get("/api/owner/transactions")
@require_roles("owner")
def owner_transactions():
    limit = min(int(request.args.get("limit", 100)), 500)
    rows = (
        get_db()
        .execute(
            """SELECT id, category, room_name, amount, status, paid_at, qris_ref, settlement_account
           FROM payments ORDER BY id DESC LIMIT ?""",
            (limit,),
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.get("/api/owner/activity")
@require_roles("owner")
def owner_activity():
    rows = (
        get_db()
        .execute(
            "SELECT id, actor, action, room_name, at FROM activity_logs ORDER BY id DESC LIMIT 200"
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])
