"""Application configuration loaded from environment variables."""
import os
from datetime import timedelta, timezone

SECRET_KEY = os.environ.get("JWT_SECRET", "toba-homestay-family-secret-2026")
DB_PATH = os.environ.get("DB_PATH", "homestay.db")
MIDTRANS_SERVER_KEY = os.environ.get("MIDTRANS_SERVER_KEY", "")
MIDTRANS_IS_PROD = os.environ.get("MIDTRANS_IS_PROD", "false").lower() == "true"
SETTLEMENT_ACCOUNT = "Bank Mandiri - QRIS"
WIB = timezone(timedelta(hours=7))
