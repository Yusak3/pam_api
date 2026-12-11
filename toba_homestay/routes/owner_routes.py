"""Owner-only financial analytics and audit views."""
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request

from toba_homestay.routes.manager_routes import build_timeline

from ..auth import require_roles
from ..config import WIB
from ..database import get_db

bp = Blueprint("owner", __name__)

def occupied_room_nights(timeline) -> int:
    """Count (room, night) pairs that are occupied: check_in <= night < check_out."""
    start = date.fromisoformat(timeline["start"])
    total = 0
    for i in range(timeline["days"]):
        night = start + timedelta(days=i)
        for r in timeline["rooms"]:
            if any(
                date.fromisoformat(s["check_in"][:10]) <= night < date.fromisoformat(s["check_out_deadline"][:10])
                for s in r["stays"]
            ):
                total += 1
    return total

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

    today = datetime.now(WIB).date()
    timeline = build_timeline(db, today - timedelta(days=days - 1), days)
    room_nights = len(timeline["rooms"]) * days
    occupancy_rate = round(occupied_room_nights(timeline) / room_nights * 100, 1) if room_nights else 0

    total_revenue = sum(r["amount"] for r in paid_rows)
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
            "timeline": timeline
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
