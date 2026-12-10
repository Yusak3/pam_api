"""Payment gateway integration and payment settlement side effects."""
import base64
import hashlib
import json
import random
import string
import uuid
from datetime import datetime, timedelta

import requests
from flask import g

from .auth import create_token
from .config import MIDTRANS_IS_PROD, MIDTRANS_SERVER_KEY, SETTLEMENT_ACCOUNT, WIB
from .database import get_db
from .utils import now_iso


def log_activity(actor: str, action: str, room_name: str | None = None):
    db = get_db()
    db.execute(
        "INSERT INTO activity_logs (actor, action, room_name, at) VALUES (?, ?, ?, ?)",
        (actor, action, room_name, now_iso()),
    )


def queue_iot_event(room_id: int, event_type: str, payload: dict):
    db = get_db()
    db.execute(
        "INSERT INTO iot_events (room_id, event_type, payload_json, created_at) VALUES (?, ?, ?, ?)",
        (room_id, event_type, json.dumps(payload), now_iso()),
    )


def generate_dynamic_qris(order_ref: str, amount: int) -> str:
    """
    Calls Midtrans Core API QRIS if MIDTRANS_SERVER_KEY is configured;
    otherwise generates a dynamic EMVCo QRIS string for local sandbox testing.
    """
    if MIDTRANS_SERVER_KEY:
        base_url = (
            "https://api.midtrans.com/v2/charge"
            if MIDTRANS_IS_PROD
            else "https://api.sandbox.midtrans.com/v2/charge"
        )
        auth_b64 = base64.b64encode(f"{MIDTRANS_SERVER_KEY}:".encode()).decode()
        resp = requests.post(
            base_url,
            headers={
                "Authorization": f"Basic {auth_b64}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "payment_type": "qris",
                "transaction_details": {"order_id": order_ref, "gross_amount": amount},
            },
            timeout=10,
        )
        data = resp.json()
        if data.get("qr_string"):
            return data["qr_string"]
        for action in data.get("actions", []):
            if action.get("name") == "generate-qr-code" and action.get("url"):
                return action["url"]

    # MIDTRANS_SERVER_KEY == ""
    # Local dynamic EMVCo QRIS payload (encodes exact amount & order_ref)
    amt_str = str(amount)
    merchant = "TOBA HOMESTAY FAMILY"
    return (
        f"00020101021226580014ID.CO.QRIS.WWW01189360091400000000010215{order_ref[:15]:<15}"
        f"52047011530336054{len(amt_str):02d}{amt_str}5802ID59{len(merchant):02d}{merchant}"
        f"6009SAMOSIR6304ABCD"
    )


def settle_payment(order_ref: str, qris_ref: str | None = None):
    """Idempotently settles a QRIS payment and provisions Room Account if it's a booking."""
    db = get_db()
    payment = db.execute(
        "SELECT * FROM payments WHERE order_ref = ?", (order_ref,)
    ).fetchone()
    if not payment or payment["status"] == "paid":
        return

    paid_at = now_iso()
    ref_code = qris_ref or f"QRIS-{uuid.uuid4().hex[:10].upper()}"
    db.execute(
        "UPDATE payments SET status = 'paid', paid_at = ?, qris_ref = ? WHERE id = ?",
        (paid_at, ref_code, payment["id"]),
    )

    if payment["booking_id"]:
        booking = db.execute(
            "SELECT * FROM bookings WHERE id = ?", (payment["booking_id"],)
        ).fetchone()
        room = db.execute(
            "SELECT * FROM rooms WHERE id = ?", (booking["room_id"],)
        ).fetchone()

        # Generate temporary Room Account credentials
        rand_num = "".join(random.choices(string.digits, k=4))
        guest_username = f"room{room['id']}_{rand_num}"
        guest_password = "".join(
            random.choices(string.ascii_uppercase + string.digits, k=6)
        )

        check_in_dt = datetime.fromisoformat(f"{booking['check_in']}T14:00:00+07:00")
        checkout_dt = check_in_dt + timedelta(
            days=booking["nights"], hours=-2
        )  # 12:00 WIB checkout

        cur = db.execute(
            """INSERT INTO stays (room_id, guest_name, phone, check_in, check_out_deadline, username, password_plain, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, 'active')""",
            (
                room["id"],
                booking["guest_name"],
                booking["phone"],
                check_in_dt.isoformat(),
                checkout_dt.isoformat(),
                guest_username,
                guest_password,
            ),
        )
        stay_id = cur.lastrowid

        # Record initial paid room bill so Guest Dashboard breakdown is accurate
        db.execute(
            "INSERT INTO bills (stay_id, description, category, amount, status, created_at) VALUES (?, ?, 'room', ?, 'paid', ?)",
            (
                stay_id,
                f"{room['name']} ({booking['nights']} night(s))",
                booking["amount"],
                paid_at,
            ),
        )

        guest_token = create_token(
            {"role": "guest", "stay_id": stay_id}, hours=24 * (booking["nights"] + 1)
        )
        account_obj = {
            "username": guest_username,
            "password": guest_password,
            "token": guest_token,
            "name": booking["guest_name"],
            "room_name": room["name"],
        }

        db.execute(
            "UPDATE bookings SET status = 'paid', account_json = ? WHERE id = ?",
            (json.dumps(account_obj), booking["id"]),
        )
        db.execute("UPDATE rooms SET status = 'occupied' WHERE id = ?", (room["id"],))
        queue_iot_event(
            room["id"],
            "PROVISION_PIN",
            {
                "stay_id": stay_id,
                "pin": guest_password,
                "until": checkout_dt.isoformat(),
            },
        )

    elif payment["bill_id"]:
        db.execute(
            "UPDATE bills SET status = 'paid' WHERE id = ?", (payment["bill_id"],)
        )

    db.commit()
