"""Small shared helpers used by routes and services."""
from datetime import datetime

from flask import jsonify

from .config import WIB


def now_iso() -> str:
    return datetime.now(WIB).isoformat()

def err(message: str, status: int = 400):
    return jsonify({"message": message}), status
