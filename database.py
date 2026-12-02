"""Database setup, SQLite/PostgreSQL dual backend wrapper, and seed data."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from typing import Any, Iterator, Sequence
from zoneinfo import ZoneInfo

DB_PATH = os.environ.get(
    "BARBER_DB_PATH",
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "barber.db"),
)
APP_TIMEZONE = os.environ.get("APP_TIMEZONE", "Asia/Baghdad")


def get_database_url() -> str:
    """Return normalized PostgreSQL URL if configured, else empty string."""
    url = os.environ.get("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://") :]
    return url


def now_local() -> datetime:
    """Return current naive datetime in the configured barbershop timezone."""
    try:
        return datetime.now(ZoneInfo(APP_TIMEZONE)).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def today_local() -> date:
    """Return current date in the configured barbershop timezone."""
    return now_local().date()


class DBConnection:
    """Thin unified wrapper around sqlite3.Connection and psycopg2 connection."""

    def __init__(self, raw_conn: Any, is_postgres: bool) -> None:
        self._conn = raw_conn
        self.is_postgres = is_postgres

    def _adapt_sql(self, sql: str) -> str:
        if self.is_postgres:
            return sql.replace("?", "%s")
        return sql

    def execute(self, sql: str, params: Sequence[Any] = ()) -> Any:
        adapted = self._adapt_sql(sql)
        if self.is_postgres:
            cur = self._conn.cursor()
            cur.execute(adapted, tuple(params))
            return cur
        return self._conn.execute(adapted, tuple(params))

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> Any:
        adapted = self._adapt_sql(sql)
        if self.is_postgres:
            cur = self._conn.cursor()
            cur.executemany(adapted, seq_of_params)
            return cur
        return self._conn.executemany(adapted, seq_of_params)

    def executescript(self, script: str) -> None:
        if self.is_postgres:
            cur = self._conn.cursor()
            cur.execute(script)
            return
        self._conn.executescript(script)

    def insert_and_get_id(self, sql: str, params: Sequence[Any] = ()) -> int:
        """Execute an INSERT statement and return the generated row id."""
        if self.is_postgres:
            cur = self.execute(f"{sql.rstrip().rstrip(';')} RETURNING id", params)
            row = cur.fetchone()
            return int(row["id"])
        cur = self.execute(sql, params)
        return int(cur.lastrowid)


@contextmanager
def get_db() -> Iterator[DBConnection]:
    """Yield a unified database connection (PostgreSQL if DATABASE_URL is set, else SQLite)."""
    db_url = get_database_url()
    if db_url:
        import psycopg2
        from psycopg2.extras import RealDictCursor

        raw = psycopg2.connect(db_url, cursor_factory=RealDictCursor)
        conn = DBConnection(raw, is_postgres=True)
    else:
        raw = sqlite3.connect(DB_PATH, check_same_thread=False)
        raw.row_factory = sqlite3.Row
        raw.execute("PRAGMA foreign_keys = ON")
        conn = DBConnection(raw, is_postgres=False)

    try:
        yield conn
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()


def init_db() -> None:
    """Create tables if needed and seed initial barber data."""
    with get_db() as conn:
        id_col = "SERIAL PRIMARY KEY" if conn.is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
        price_col = "DOUBLE PRECISION" if conn.is_postgres else "REAL"

        conn.executescript(
            f"""
            CREATE TABLE IF NOT EXISTS settings (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                shop_name_ar TEXT NOT NULL,
                shop_name_en TEXT NOT NULL,
                barber_name_ar TEXT NOT NULL,
                barber_name_en TEXT NOT NULL,
                barber_phone TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'د.ع',
                slot_step_minutes INTEGER NOT NULL DEFAULT 15,
                max_advance_days INTEGER NOT NULL DEFAULT 14,
                admin_pin TEXT NOT NULL DEFAULT '1234'
            );

            CREATE TABLE IF NOT EXISTS services (
                id {id_col},
                name_ar TEXT NOT NULL,
                name_en TEXT NOT NULL,
                description_ar TEXT NOT NULL DEFAULT '',
                description_en TEXT NOT NULL DEFAULT '',
                duration_minutes INTEGER NOT NULL,
                price {price_col} NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                sort_order INTEGER NOT NULL DEFAULT 0
            );

            CREATE TABLE IF NOT EXISTS working_hours (
                weekday INTEGER PRIMARY KEY CHECK (weekday BETWEEN 0 AND 6),
                is_open INTEGER NOT NULL DEFAULT 1,
                open_time TEXT NOT NULL DEFAULT '10:00',
                close_time TEXT NOT NULL DEFAULT '22:00',
                break_start TEXT DEFAULT '14:00',
                break_end TEXT DEFAULT '15:00'
            );

            CREATE TABLE IF NOT EXISTS blocked_slots (
                id {id_col},
                block_date TEXT NOT NULL,
                start_time TEXT,
                end_time TEXT,
                all_day INTEGER NOT NULL DEFAULT 0,
                reason TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS bookings (
                id {id_col},
                booking_code TEXT NOT NULL UNIQUE,
                service_id INTEGER NOT NULL,
                customer_name TEXT NOT NULL,
                customer_phone TEXT NOT NULL,
                booking_date TEXT NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'confirmed'
                    CHECK (status IN ('confirmed', 'completed', 'cancelled', 'no_show')),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (service_id) REFERENCES services(id)
            );

            CREATE INDEX IF NOT EXISTS idx_bookings_date_status
                ON bookings(booking_date, status);
            CREATE INDEX IF NOT EXISTS idx_blocked_date
                ON blocked_slots(block_date);
            """
        )

        # Seed default settings
        existing_settings = conn.execute("SELECT id FROM settings WHERE id = 1").fetchone()
        if not existing_settings:
            conn.execute(
                """
                INSERT INTO settings (
                    id, shop_name_ar, shop_name_en, barber_name_ar, barber_name_en,
                    barber_phone, currency, slot_step_minutes, max_advance_days, admin_pin
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    1,
                    "صالون النخبة للحلاقة",
                    "Elite Barber Studio",
                    "أبو علي",
                    "Abu Ali",
                    "9647700000000",
                    "د.ع",
                    15,
                    14,
                    "1234",
                ),
            )

        # Seed default services if empty
        row = conn.execute("SELECT COUNT(*) AS cnt FROM services").fetchone()
        service_count = int(row["cnt"])
        if service_count == 0:
            default_services = [
                ("حلاقة شعر", "Classic Haircut", "قص وتصفيف احترافي حسب الطلب", "Precision cut & styling", 30, 10000, 1),
                ("شعر + لحية", "Haircut & Beard", "حلاقة شعر كاملة مع تحديد وتهذيب اللحية", "Full haircut with beard trim & lineup", 45, 15000, 2),
                ("تهذيب وتحديد اللحية", "Beard Trim & Lineup", "تحديد دقيق بالشفرة مع مرطب", "Sharp beard shaping & balm", 20, 7000, 3),
                ("حلاقة أطفال", "Kids Haircut", "قصة لطيفة ومرتبة للأطفال", "Gentle & neat kids cut", 25, 8000, 4),
                ("تنظيف بشرة وعناية", "Facial & Grooming", "تنظيف بالبخار وقناع عناية للوجه", "Steam cleanse & revitalizing mask", 40, 15000, 5),
            ]
            conn.executemany(
                """
                INSERT INTO services (
                    name_ar, name_en, description_ar, description_en,
                    duration_minutes, price, sort_order
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                default_services,
            )

        # Seed working hours for all 7 days (0=Mon .. 6=Sun)
        hours_row = conn.execute("SELECT COUNT(*) AS cnt FROM working_hours").fetchone()
        hours_count = int(hours_row["cnt"])
        if hours_count == 0:
            for weekday in range(7):
                if weekday == 4:  # Friday
                    conn.execute(
                        """
                        INSERT INTO working_hours (
                            weekday, is_open, open_time, close_time, break_start, break_end
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (weekday, 1, "14:00", "22:00", "", ""),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO working_hours (
                            weekday, is_open, open_time, close_time, break_start, break_end
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (weekday, 1, "10:00", "22:00", "14:00", "15:00"),
                    )
