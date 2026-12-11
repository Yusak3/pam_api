"""Manager operations and manager-readable room/complaint views."""
from datetime import date, datetime, timedelta

from flask import Blueprint, g, jsonify, request

from ..auth import require_roles
from ..config import WIB
from ..database import get_db
from ..services import log_activity, queue_iot_event
from ..utils import err
from .public_routes import _create_booking_flow

bp = Blueprint("manager", __name__)

def build_timeline(db, start: date, days: int):
    """Stays overlapping [start, start + days), grouped per room. Every room is listed."""
    end = start + timedelta(days=days)
    rooms = db.execute("SELECT id, name FROM rooms ORDER BY id").fetchall()
    stays = db.execute(
        """
        SELECT room_id, guest_name, check_in, check_out_deadline
        FROM stays
        WHERE status IN ('active', 'completed')   -- adjust to your stay statuses
          AND date(check_in) < ? AND date(check_out_deadline) > ?
        ORDER BY check_in
        """,
        (end.isoformat(), start.isoformat()),
    ).fetchall()

    by_room = {}
    for s in stays:
        by_room.setdefault(s["room_id"], []).append(
            {
                "guest_name": s["guest_name"],
                "check_in": s["check_in"],
                "check_out_deadline": s["check_out_deadline"],
            }
        )
    return {
        "start": start.isoformat(),
        "days": days,
        "rooms": [
            {"room_id": r["id"], "room_name": r["name"], "stays": by_room.get(r["id"], [])}
            for r in rooms
        ],
    }


@bp.get("/api/manager/dashboard")
@require_roles("manager", "owner")
def manager_dashboard():
    db = get_db()
    rooms = db.execute("SELECT status FROM rooms").fetchall()
    rooms_total = len(rooms)

    CURRENT_STAY = """
        status = 'active'
        AND datetime(check_in) <= datetime('now', 'localtime')
        AND datetime('now', 'localtime') < datetime(check_out_deadline)
    """
    rooms_occupied = db.execute(
        f"SELECT COUNT(DISTINCT room_id) FROM stays WHERE {CURRENT_STAY}"
    ).fetchone()[0]

    rooms_available = rooms_total - rooms_occupied

    open_complaints = db.execute(
        "SELECT COUNT(*) FROM complaints WHERE status != 'resolved'"
    ).fetchone()[0]

    today_prefix = datetime.now(WIB).strftime("%Y-%m-%d")
    payments_today = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM payments WHERE status = 'paid' AND paid_at LIKE ?",
        (f"{today_prefix}%",),
    ).fetchone()[0]

    active_stays = db.execute(
        """SELECT r.name AS room_name, s.guest_name, s.check_out_deadline
           FROM stays s JOIN rooms r ON s.room_id = r.id
           WHERE s.status = 'active' AND s.check_out_deadline LIKE ?""",
        (f"{today_prefix}%",),
    ).fetchall()

    return jsonify(
        {
            "rooms_total": rooms_total,
            "rooms_occupied": rooms_occupied,
            "rooms_available": rooms_available,
            "open_complaints": open_complaints,
            "payments_today": payments_today,
            "checkouts_today": [dict(r) for r in active_stays],
            "timeline": build_timeline(db, datetime.now(WIB).date(), 7)
        }
    )


@bp.get("/api/manager/rooms")
@require_roles("manager", "owner")
def manager_rooms():
    """the stay that is happening right now: check_in <= now < check_out_deadline"""
    db = get_db()
    rooms = db.execute(
        "SELECT id, name, type, price_per_night, status FROM rooms ORDER BY id"
    ).fetchall()
    result = []
    for r in rooms:
        item = dict(r)
        stay = db.execute(
            """
            SELECT * FROM stays
            WHERE room_id = ? AND status = 'active'
              AND datetime(check_in) <= datetime('now', 'localtime')
              AND datetime('now', 'localtime') < datetime(check_out_deadline)
            ORDER BY id DESC LIMIT 1
            """,
            (r["id"],),
        ).fetchone()
        if stay:
            unpaid = db.execute(
                "SELECT COALESCE(SUM(amount), 0) FROM bills WHERE stay_id = ? AND status = 'unpaid'",
                (stay["id"],),
            ).fetchone()[0]
            item.update(
                {
                    "status": "occupied",
                    "guest_name": stay["guest_name"],
                    "phone": stay["phone"],
                    "check_in": stay["check_in"],
                    "check_out_deadline": stay["check_out_deadline"],
                    "unpaid_total": unpaid,
                }
            )
        elif r["status"] != "maintenance":
            item["status"] = "available"
        result.append(item)
    return jsonify(result)

@bp.post("/api/manager/rooms/<int:room_id>/check-in")
@require_roles("manager")
def manager_checkin(room_id: int):
    data = request.get_json(silent=True) or {}
    guest_name = (data.get("guest_name") or "").strip()
    phone = (data.get("phone") or "").strip()
    nights = int(data.get("nights") or 1)
    if not guest_name or not phone:
        return err("guest_name and phone are required", 400)

    db = get_db()
    room = db.execute("SELECT name FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if room:
        log_activity(
            g.user["name"],
            f"Initiated QRIS check-in for {guest_name} ({nights} nights)",
            room["name"],
        )

    today_str = datetime.now(WIB).strftime("%Y-%m-%d")
    return _create_booking_flow(room_id, guest_name, phone, nights, today_str)


@bp.post("/api/manager/rooms/<int:room_id>/check-out")
@require_roles("manager")
def manager_checkout(room_id: int):
    db = get_db()
    room = db.execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()
    if not room:
        return err("Room not found", 404)

    stay = db.execute(
        "SELECT * FROM stays WHERE room_id = ? AND status = 'active' ORDER BY id DESC LIMIT 1",
        (room_id,),
    ).fetchone()
    if not stay:
        db.execute("UPDATE rooms SET status = 'available' WHERE id = ?", (room_id,))
        db.commit()
        return jsonify({"message": "Room marked available"})

    unpaid = db.execute(
        "SELECT COALESCE(SUM(amount), 0) FROM bills WHERE stay_id = ? AND status = 'unpaid'",
        (stay["id"],),
    ).fetchone()[0]
    if unpaid > 0:
        return err(
            f"Cannot check out: guest still has unpaid QRIS bills totaling Rp {unpaid:,}",
            409,
        )

    db.execute("UPDATE stays SET status = 'checked_out' WHERE id = ?", (stay["id"],))
    db.execute("UPDATE rooms SET status = 'available' WHERE id = ?", (room_id,))
    queue_iot_event(room_id, "REVOKE_PIN", {"stay_id": stay["id"]})
    log_activity(
        g.user["name"], f"Checked out guest {stay['guest_name']}", room["name"]
    )
    db.commit()
    return jsonify({"message": "Guest checked out and room token revoked"})


@bp.get("/api/manager/complaints")
@require_roles("manager", "owner")
def manager_complaints():
    rows = (
        get_db()
        .execute(
            "SELECT id, room_name, title, description, status, response, created_at FROM complaints ORDER BY id DESC"
        )
        .fetchall()
    )
    return jsonify([dict(r) for r in rows])


@bp.put("/api/manager/complaints/<int:complaint_id>")
@require_roles("manager")
def update_complaint(complaint_id: int):
    data = request.get_json(silent=True) or {}
    status = data.get("status")
    response_text = data.get("response")
    if status not in ("open", "in_progress", "resolved"):
        return err("Status must be open, in_progress, or resolved", 400)

    db = get_db()
    comp = db.execute(
        "SELECT * FROM complaints WHERE id = ?", (complaint_id,)
    ).fetchone()
    if not comp:
        return err("Complaint not found", 404)

    db.execute(
        "UPDATE complaints SET status = ?, response = ? WHERE id = ?",
        (status, response_text, complaint_id),
    )
    log_activity(
        g.user["name"],
        f"Updated complaint #{complaint_id} to {status}",
        comp["room_name"],
    )
    db.commit()
    return jsonify({"message": "Complaint updated"})
