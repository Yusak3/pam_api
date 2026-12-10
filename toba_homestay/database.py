"""SQLite connection management, schema creation, and initial seed data."""
import sqlite3

from flask import g
from werkzeug.security import generate_password_hash

from .config import DB_PATH
from .utils import now_iso


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON;")
    return g.db


def init_db():
    db = sqlite3.connect(DB_PATH)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT UNIQUE NOT NULL,
        password_hash TEXT NOT NULL,
        name TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('owner', 'manager'))
    );

    CREATE TABLE IF NOT EXISTS ads (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        image_url TEXT
    );

    CREATE TABLE IF NOT EXISTS rooms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        type TEXT NOT NULL,
        capacity INTEGER NOT NULL,
        price_per_night INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'available' CHECK(status IN ('available', 'occupied', 'maintenance')),
        description TEXT
    );

    CREATE TABLE IF NOT EXISTS stays (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_id INTEGER NOT NULL REFERENCES rooms(id),
        guest_name TEXT NOT NULL,
        phone TEXT NOT NULL,
        check_in TEXT NOT NULL,
        check_out_deadline TEXT NOT NULL,
        username TEXT NOT NULL,
        password_plain TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active', 'checked_out'))
    );

    CREATE TABLE IF NOT EXISTS bookings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_id INTEGER NOT NULL REFERENCES rooms(id),
        guest_name TEXT NOT NULL,
        phone TEXT NOT NULL,
        nights INTEGER NOT NULL,
        check_in TEXT NOT NULL,
        amount INTEGER NOT NULL,
        qris_payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'paid', 'expired', 'failed')),
        expires_at TEXT NOT NULL,
        account_json TEXT
    );

    CREATE TABLE IF NOT EXISTS menu_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        category TEXT NOT NULL,
        price INTEGER NOT NULL
    );

    CREATE TABLE IF NOT EXISTS bills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stay_id INTEGER NOT NULL REFERENCES stays(id),
        description TEXT NOT NULL,
        category TEXT NOT NULL,
        amount INTEGER NOT NULL,
        status TEXT NOT NULL DEFAULT 'unpaid' CHECK(status IN ('paid', 'unpaid')),
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        order_ref TEXT UNIQUE NOT NULL,
        booking_id INTEGER REFERENCES bookings(id),
        bill_id INTEGER REFERENCES bills(id),
        room_name TEXT NOT NULL,
        category TEXT NOT NULL,
        amount INTEGER NOT NULL,
        qris_payload TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'paid', 'expired', 'failed')),
        expires_at TEXT NOT NULL,
        paid_at TEXT,
        qris_ref TEXT,
        settlement_account TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS announcements (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        body TEXT NOT NULL,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS complaints (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        stay_id INTEGER NOT NULL REFERENCES stays(id),
        room_name TEXT NOT NULL,
        title TEXT NOT NULL,
        description TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'in_progress', 'resolved')),
        response TEXT,
        created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS activity_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        room_name TEXT,
        at TEXT NOT NULL
    );

    -- Future IoT Smart Lock / Power Relay Queue (no hardware contract required yet)
    CREATE TABLE IF NOT EXISTS iot_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        room_id INTEGER NOT NULL,
        event_type TEXT NOT NULL,
        payload_json TEXT,
        created_at TEXT NOT NULL
    );
    """)

    # Seed default owner & manager if empty
    if db.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        db.execute(
            "INSERT INTO users (username, password_hash, name, role) VALUES (?, ?, ?, ?)",
            (
                "owner",
                generate_password_hash("owner123"),
                "Keluarga Toba (Owner)",
                "owner",
            ),
        )
        db.execute(
            "INSERT INTO users (username, password_hash, name, role) VALUES (?, ?, ?, ?)",
            (
                "manager",
                generate_password_hash("manager123"),
                "Bapak Sitorus (Manager)",
                "manager",
            ),
        )

    # Seed rooms
    if db.execute("SELECT COUNT(*) FROM rooms").fetchone()[0] == 0:
        rooms = [
            (
                "Lakeview Deluxe 101",
                "Deluxe",
                2,
                450000,
                "available",
                "Direct panoramic view of Lake Toba & Samosir Island.",
            ),
            (
                "Samosir Family Suite 102",
                "Suite",
                4,
                650000,
                "available",
                "Spacious family suite with private balcony and hot shower.",
            ),
            (
                "Garden Standard 103",
                "Standard",
                2,
                300000,
                "available",
                "Cozy garden-facing room near the coffee terrace.",
            ),
            (
                "Panorama Twin 104",
                "Twin",
                2,
                350000,
                "maintenance",
                "Two single beds, currently undergoing AC servicing.",
            ),
        ]
        db.executemany(
            "INSERT INTO rooms (name, type, capacity, price_per_night, status, description) VALUES (?, ?, ?, ?, ?, ?)",
            rooms,
        )

    # Seed ads
    if db.execute("SELECT COUNT(*) FROM ads").fetchone()[0] == 0:
        ads = [
            (
                "Wake Up to Lake Toba",
                "100% cashless QRIS booking. Instant room login upon payment.",
                None,
            ),
            (
                "Free Morning Lintong Coffee",
                "Complimentary locally roasted Arabica every morning at 07:00 WIB.",
                None,
            ),
        ]
        db.executemany(
            "INSERT INTO ads (title, description, image_url) VALUES (?, ?, ?)", ads
        )

    # Seed menu items (water, food, add-ons)
    if db.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0] == 0:
        menu = [
            ("Mineral Water 1.5L", "water", 10000),
            ("Galon Refill (19L)", "water", 20000),
            ("Nasi Goreng Andaliman", "food", 35000),
            ("Mie Gomak Kuah", "food", 30000),
            ("Kopi Hitam Lintong", "food", 15000),
            ("Extra Towel & Blanket", "service", 20000),
            ("Late Check-Out (+2 Hours)", "service", 100000),
        ]
        db.executemany(
            "INSERT INTO menu_items (name, category, price) VALUES (?, ?, ?)", menu
        )

    # Seed initial announcement
    if db.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0:
        db.execute(
            "INSERT INTO announcements (title, body, created_at) VALUES (?, ?, ?)",
            (
                "Welcome to Toba Homestay",
                "Wi-Fi: TobaStay_5G (Pass: danautoba2026). All payments are 100% QRIS.",
                now_iso(),
            ),
        )

    db.commit()
    db.close()
