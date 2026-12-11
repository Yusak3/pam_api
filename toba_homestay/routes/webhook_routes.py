"""Midtrans webhook and local payment simulation endpoints."""

import hashlib

from flask import Blueprint, jsonify, request

from ..config import MIDTRANS_SERVER_KEY
from ..database import get_db
from ..services import settle_payment
from ..utils import err

bp = Blueprint("webhooks", __name__)


@bp.post("/api/webhooks/midtrans")
def midtrans_webhook():
    data = request.get_json(silent=True) or {}
    order_id = data.get("order_id", "")
    status_code = data.get("status_code", "")
    gross_amount = data.get("gross_amount", "")
    signature_key = data.get("signature_key", "")

    if MIDTRANS_SERVER_KEY:
        expected = hashlib.sha512(
            f"{order_id}{status_code}{gross_amount}{MIDTRANS_SERVER_KEY}".encode()
        ).hexdigest()
        if signature_key != expected:
            return err("Invalid Midtrans signature", 403)

    if data.get("transaction_status") in ("settlement", "capture"):
        settle_payment(order_id, qris_ref=data.get("transaction_id"))

    return jsonify({"message": "OK"})


@bp.post("/api/dev/simulate-pay")
def dev_simulate_pay():
    """Helper endpoint to simulate a QRIS payment scan during local testing."""
    data = request.get_json(silent=True) or {}
    db = get_db()
    payment = None
    if data.get("booking_id"):
        payment = db.execute(
            "SELECT order_ref FROM payments WHERE booking_id = ?", (data["booking_id"],)
        ).fetchone()
    elif data.get("payment_id"):
        payment = db.execute(
            "SELECT order_ref FROM payments WHERE id = ?", (data["payment_id"],)
        ).fetchone()

    if not payment:
        return err("Provide valid booking_id or payment_id", 404)

    settle_payment(payment["order_ref"])
    return jsonify({"message": f"Simulated QRIS settlement for {payment['order_ref']}"})


def fake_settle_payments():
    """DEV ONLY: settle every pending payment as if its QRIS had been scanned."""
    db = get_db()
    refs = [
        r["order_ref"]
        for r in db.execute(
            "SELECT order_ref FROM payments WHERE status = 'pending' ORDER BY id"
        ).fetchall()
    ]
    for ref in refs:
        settle_payment(ref)  # idempotent, commits per payment
    return refs


@bp.post("/api/dev/simulate-pay-all")
def dev_simulate_pay_all():
    """Dev helper: settle all pending payments (bookings and bills) at once."""
    # if not current_app.debug:
    #     return err("Not available outside debug mode", 404)
    refs = fake_settle_payments()
    return jsonify(
        {"message": f"Settled {len(refs)} pending payment(s)", "settled": refs}
    )
