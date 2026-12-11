"""SQLite connection management, schema creation, and initial seed data."""

import random
import sqlite3
from datetime import date, datetime, timedelta

from flask import g
from werkzeug.security import generate_password_hash

from .config import DB_PATH
from .utils import now_iso

BASE_URL = "http://127.0.0.1:5000"


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON;")
    return g.db


rng = random.Random(20261211)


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
        image_url TEXT,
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
                f"Kamar {i}",
                random.choice(["Standard", "Deluxe", "Twin"]),
                random.choice([2, 2, 2, 4]),
                random.randrange(150000, 250001, 5000),
                "maintenance" if i in (4, 8) else "available",
                f"{BASE_URL}/static/room/room{i}.jpg",
                random.choice(
                    [
                        "Kamar nyaman dengan pemandangan indah Danau Toba.",
                        "Kamar bernuansa tenang, cocok untuk beristirahat bersama keluarga.",
                        "Kamar luas dengan tempat tidur nyaman dan fasilitas lengkap.",
                        "Nikmati suasana menginap yang santai dengan pemandangan alam sekitar.",
                        "Kamar bersih dan nyaman untuk menemani liburan Anda.",
                        "Kamar dengan suasana asri dan pemandangan lingkungan yang menenangkan.",
                        "Pilihan tepat untuk menikmati liburan di kawasan Danau Toba.",
                        "Kamar nyaman dengan suasana sejuk dan lingkungan yang tenang.",
                        "Dilengkapi fasilitas untuk memberikan pengalaman menginap yang menyenangkan.",
                        "Tempat istirahat ideal setelah menjelajahi keindahan Danau Toba.",
                    ]
                ),
            )
            for i in range(1, 11)
        ]

        db.executemany(
            """
            INSERT INTO rooms
            (name, type, capacity, price_per_night, status, image_url, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            rooms,
        )
    # Seed ads
    if db.execute("SELECT COUNT(*) FROM ads").fetchone()[0] == 0:
        ads = [
            (
                "Penginapan Nyaman dengan Pemandangan Indah",
                "Nikmati suasana penginapan yang asri dengan pemandangan Danau Toba yang memukau. Tempat yang tepat untuk beristirahat dan menikmati keindahan alam.",
                "ads/ad1.jpg",
            ),
            (
                "Suasana Tenang dan Nyaman",
                "Rasakan pengalaman menginap di lingkungan yang tenang dengan bangunan yang nyaman dan fasilitas yang mendukung kebutuhan istirahat Anda.",
                "ads/ad2.jpg",
            ),
            (
                "Liburan Nyaman Bersama Keluarga",
                "Nikmati suasana penginapan yang asri, kamar nyaman, dan pemandangan alam yang memukau. Pilihan tepat untuk liburan bersama keluarga.",
                "ads/ad3.jpg",
            ),
            (
                "Promo Menginap Akhir Pekan",
                "Dapatkan harga spesial untuk akhir pekan dengan fasilitas lengkap dan akses mudah ke berbagai tempat menarik.",
                "ads/ad4.jpg",
            ),
        ]

        db.executemany(
            """
            INSERT INTO ads (title, description, image_url)
            VALUES (?, ?, ?)
            """,
            ads,
        )

    guest_names = [
        "Andi Pratama",
        "Budi Santoso",
        "Rizky Ramadhan",
        "Dimas Saputra",
        "Fajar Nugraha",
        "Rina Amelia",
        "Siti Rahmawati",
        "Dewi Anggraini",
        "Putri Maharani",
        "Agus Setiawan",
        "Hendra Gunawan",
        "Maya Sari",
        "Rudi Hartono",
        "Nadia Putri",
        "Reza Firmansyah",
        "Indra Wijaya",
        "Citra Lestari",
        "Doni Kurniawan",
        "Ayu Wulandari",
        "Arif Hidayat",
        "Vina Oktaviani",
        "Taufik Ismail",
        "Bella Permata",
        "Yoga Pratama",
        "Lina Marlina",
        "Kevin Alexander",
        "Dian Puspita",
        "Rangga Saputra",
        "Melati Siregar",
        "David Simanjuntak",
    ]

    # --------------------------------------------------
    # STAYS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM stays").fetchone()[0] == 0:
        rooms = db.execute("SELECT id FROM rooms ORDER BY id").fetchall()

        stay_number = 0

        periods = [
            date(2026, 10, 1),
            date(2026, 11, 1),
            date(2026, 12, 1),
        ]

        for room_index, room in enumerate(rooms):
            for period_index, start in enumerate(periods):
                stay_number += 1
                guest = guest_names[stay_number - 1]

                check_in = start + timedelta(
                    days=(room_index * 2 if period_index != 2 else room_index % 5)
                )

                nights = 2 + ((room_index + period_index) % 2)
                check_out = check_in + timedelta(days=nights)

                db.execute(
                    """
                    INSERT INTO stays (
                        room_id,
                        guest_name,
                        phone,
                        check_in,
                        check_out_deadline,
                        username,
                        password_plain,
                        status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        room[0],
                        guest,
                        f"0812{rng.randint(10000000, 99999999)}",
                        check_in.isoformat(),
                        check_out.isoformat(),
                        f"guest{stay_number:03}",
                        f"demo{stay_number:03}",
                        "checked_out",
                    ),
                )

    # Fetch stays for dependent seed data
    stay_rows = db.execute(
        """
        SELECT
            s.id,
            s.room_id,
            s.guest_name,
            s.phone,
            s.check_in,
            s.check_out_deadline,
            r.name,
            r.price_per_night
        FROM stays s
        JOIN rooms r ON r.id = s.room_id
        ORDER BY s.id
        """
    ).fetchall()

    # --------------------------------------------------
    # BOOKINGS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0:
        for stay in stay_rows:
            check_in = date.fromisoformat(stay[4])
            check_out = date.fromisoformat(stay[5])
            nights = (check_out - check_in).days

            amount = stay[7] * nights

            db.execute(
                """
                INSERT INTO bookings (
                    room_id,
                    guest_name,
                    phone,
                    nights,
                    check_in,
                    amount,
                    qris_payload,
                    status,
                    expires_at,
                    account_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stay[1],
                    stay[2],
                    stay[3],
                    nights,
                    stay[4],
                    amount,
                    "SEED-DEMO-NOT-A-REAL-QRIS",
                    "paid",
                    f"{(check_in - timedelta(days=1)).isoformat()}T23:59:59",
                    None,
                ),
            )

    # --------------------------------------------------
    # BILLS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM bills").fetchone()[0] == 0:
        additional_services = [
            ("Pesanan makanan", "food", 25000),
            ("Pesanan minuman", "drink", 12000),
            ("Tambahan tempat tidur", "service", 75000),
            ("Laundry pakaian", "service", 35000),
            ("Pesanan makanan", "food", 30000),
            ("Tambahan perlengkapan kamar", "service", 20000),
        ]

        for i, stay in enumerate(stay_rows):
            # Every stay gets at least one additional charge.
            service = additional_services[i % len(additional_services)]

            created = datetime.fromisoformat(stay[4]) + timedelta(days=1, hours=10)

            db.execute(
                """
                INSERT INTO bills (
                    stay_id,
                    description,
                    category,
                    amount,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    stay[0],
                    service[0],
                    service[1],
                    service[2],
                    "paid",
                    created.isoformat(),
                ),
            )

            # Some guests order a second service.
            if i % 3 == 0:
                db.execute(
                    """
                    INSERT INTO bills (
                        stay_id,
                        description,
                        category,
                        amount,
                        status,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        stay[0],
                        "Pesanan minuman",
                        "drink",
                        12000,
                        "paid",
                        (created + timedelta(hours=3)).isoformat(),
                    ),
                )

    # --------------------------------------------------
    # PAYMENTS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM payments").fetchone()[0] == 0:
        # Booking payments
        bookings = db.execute(
            """
            SELECT
                b.id,
                r.name,
                b.amount,
                b.check_in,
                b.guest_name
            FROM bookings b
            JOIN rooms r ON r.id = b.room_id
            WHERE b.status = 'paid'
            ORDER BY b.id
            """
        ).fetchall()

        for booking in bookings:
            check_in = date.fromisoformat(booking[3])
            paid_at = datetime.combine(
                check_in - timedelta(days=2), datetime.min.time()
            ) + timedelta(hours=12)

            expires_at = datetime.combine(
                check_in - timedelta(days=1), datetime.min.time()
            ) + timedelta(hours=23, minutes=59)

            db.execute(
                """
                INSERT INTO payments (
                    order_ref,
                    booking_id,
                    bill_id,
                    room_name,
                    category,
                    amount,
                    qris_payload,
                    status,
                    expires_at,
                    paid_at,
                    qris_ref,
                    settlement_account
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"SEED-BOOKING-{booking[0]:04}",
                    booking[0],
                    None,
                    booking[1],
                    "room",
                    booking[2],
                    "SEED-DEMO-NOT-A-REAL-QRIS",
                    "paid",
                    expires_at.isoformat(),
                    paid_at.isoformat(),
                    f"DEMO-QRIS-{booking[0]:04}",
                    "DEMO-SETTLEMENT",
                ),
            )

        # Additional bill payments
        bills = db.execute(
            """
            SELECT
                b.id,
                b.description,
                b.amount,
                b.created_at,
                r.name
            FROM bills b
            JOIN stays s ON s.id = b.stay_id
            JOIN rooms r ON r.id = s.room_id
            WHERE b.status = 'paid'
            ORDER BY b.id
            """
        ).fetchall()

        for bill in bills:
            created = datetime.fromisoformat(bill[3])
            paid_at = created + timedelta(minutes=15)

            db.execute(
                """
                INSERT INTO payments (
                    order_ref,
                    booking_id,
                    bill_id,
                    room_name,
                    category,
                    amount,
                    qris_payload,
                    status,
                    expires_at,
                    paid_at,
                    qris_ref,
                    settlement_account
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"SEED-BILL-{bill[0]:04}",
                    None,
                    bill[0],
                    bill[4],
                    "additional",
                    bill[2],
                    "SEED-DEMO-NOT-A-REAL-QRIS",
                    "paid",
                    (created + timedelta(hours=1)).isoformat(),
                    paid_at.isoformat(),
                    f"DEMO-BILL-{bill[0]:04}",
                    "DEMO-SETTLEMENT",
                ),
            )

    # --------------------------------------------------
    # ANNOUNCEMENTS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM announcements").fetchone()[0] == 0:
        announcements = [
            (
                "Selamat Datang di Penginapan Kami",
                "Terima kasih telah memilih penginapan kami sebagai tempat beristirahat. Semoga Anda menikmati suasana nyaman dan pemandangan indah Danau Toba.",
                "2026-10-01T08:00:00",
            ),
            (
                "Informasi Jam Check-out",
                "Kami menginformasikan bahwa waktu check-out adalah pukul 12.00 WIB. Mohon memastikan seluruh barang bawaan tidak tertinggal.",
                "2026-10-20T09:00:00",
            ),
            (
                "Pemeliharaan Fasilitas Penginapan",
                "Kami secara berkala melakukan pemeriksaan dan pemeliharaan fasilitas kamar untuk menjaga kenyamanan seluruh tamu.",
                "2026-11-15T10:00:00",
            ),
            (
                "Terima Kasih Telah Berkunjung",
                "Terima kasih atas kepercayaan Anda menginap bersama kami. Kami berharap dapat menyambut Anda kembali di kesempatan berikutnya.",
                "2026-12-05T08:00:00",
            ),
        ]

        db.executemany(
            """
            INSERT INTO announcements (title, body, created_at)
            VALUES (?, ?, ?)
            """,
            announcements,
        )

    # --------------------------------------------------
    # COMPLAINTS
    # --------------------------------------------------

    if db.execute("SELECT COUNT(*) FROM complaints").fetchone()[0] == 0:
        complaints = [
            (
                "AC kurang dingin",
                "Pendingin ruangan terasa kurang dingin saat malam hari.",
                "resolved",
                "AC sudah diperiksa dan dibersihkan oleh teknisi. Terima kasih atas laporannya.",
            ),
            (
                "Air panas tidak berfungsi",
                "Air panas di kamar mandi tidak keluar dengan normal.",
                "resolved",
                "Pemanas air telah diperiksa dan sekarang berfungsi dengan baik.",
            ),
            (
                "Wi-Fi kurang stabil",
                "Koneksi internet beberapa kali terputus saat digunakan.",
                "resolved",
                "Perangkat jaringan telah diperiksa dan dilakukan pengaturan ulang.",
            ),
            (
                "Handuk tambahan",
                "Memerlukan tambahan handuk untuk tamu yang menginap.",
                "resolved",
                "Handuk tambahan telah dikirimkan ke kamar.",
            ),
            (
                "Lampu kamar mandi",
                "Lampu kamar mandi tidak menyala dengan baik.",
                "resolved",
                "Lampu telah diganti dengan yang baru.",
            ),
            (
                "Kebersihan kamar",
                "Meminta pemeriksaan ulang kebersihan kamar.",
                "resolved",
                "Kamar telah dibersihkan dan diperiksa kembali oleh petugas.",
            ),
        ]

        for i, complaint in enumerate(complaints):
            stay = stay_rows[i]

            created = datetime.fromisoformat(stay[4]) + timedelta(days=1, hours=9)

            db.execute(
                """
                INSERT INTO complaints (
                    stay_id,
                    room_name,
                    title,
                    description,
                    status,
                    response,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    stay[0],
                    stay[6],
                    complaint[0],
                    complaint[1],
                    complaint[2],
                    complaint[3],
                    created.isoformat(),
                ),
            )

    db.commit()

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
