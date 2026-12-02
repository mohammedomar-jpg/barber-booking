"""Starlette backend for the Barber Appointment & Availability web application."""

from __future__ import annotations

import os
import secrets
from datetime import date, datetime, timedelta
from typing import Any

from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from availability import format_hhmm, get_day_availability, is_slot_available, parse_hhmm
from database import DBConnection, get_db, init_db, today_local

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


def row_to_dict(row: Any) -> dict[str, Any] | None:
    """Convert database row to a JSON-safe plain dictionary."""
    if row is None:
        return None
    result: dict[str, Any] = {}
    for k, v in dict(row).items():
        if isinstance(v, (datetime, date)):
            result[k] = v.isoformat()
        else:
            result[k] = v
    return result


def generate_booking_code(conn: DBConnection) -> str:
    """Generate a unique short booking code like BRB-4829."""
    alphabet = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
    for _ in range(20):
        suffix = "".join(secrets.choice(alphabet) for _ in range(5))
        code = f"BRB-{suffix}"
        exists = conn.execute(
            "SELECT 1 FROM bookings WHERE booking_code = ?", (code,)
        ).fetchone()
        if not exists:
            return code
    return f"BRB-{secrets.token_hex(3).upper()}"


def normalize_phone(phone: str) -> str:
    """Keep digits and leading + for consistent phone comparison and WhatsApp links."""
    cleaned = "".join(ch for ch in phone.strip() if ch.isdigit() or ch == "+")
    return cleaned


def require_admin(request: Request, conn: DBConnection) -> JSONResponse | None:
    """Return a 401 JSONResponse if X-Admin-Pin does not match settings.admin_pin."""
    pin = request.headers.get("X-Admin-Pin", "").strip()
    row = conn.execute("SELECT admin_pin FROM settings WHERE id = 1").fetchone()
    expected = row["admin_pin"] if row else "1234"
    if not pin or not secrets.compare_digest(pin, expected):
        return JSONResponse({"error": "unauthorized", "message": "Invalid admin PIN"}, status_code=401)
    return None


async def home_page(_: Request) -> Response:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


async def admin_page(_: Request) -> Response:
    return FileResponse(os.path.join(STATIC_DIR, "admin.html"))


async def get_shop_info(_: Request) -> JSONResponse:
    """Return public shop details, active services, and working hours."""
    with get_db() as conn:
        settings = row_to_dict(
            conn.execute(
                """
                SELECT shop_name_ar, shop_name_en, barber_name_ar, barber_name_en,
                       barber_phone, currency, slot_step_minutes, max_advance_days
                FROM settings WHERE id = 1
                """
            ).fetchone()
        )
        services = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM services WHERE active = 1 ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        ]
        hours = [
            dict(r)
            for r in conn.execute("SELECT * FROM working_hours ORDER BY weekday ASC").fetchall()
        ]
    return JSONResponse({"settings": settings, "services": services, "working_hours": hours})


async def get_availability(request: Request) -> JSONResponse:
    """Return available and busy slots for a given date and service_id."""
    target_date = request.query_params.get("date", "").strip()
    service_id_raw = request.query_params.get("service_id", "").strip()
    exclude_code = request.query_params.get("exclude_code", "").strip()

    if not target_date or not service_id_raw:
        return JSONResponse(
            {"error": "missing_params", "message": "date and service_id are required"},
            status_code=400,
        )

    try:
        date.fromisoformat(target_date)
        service_id = int(service_id_raw)
    except ValueError:
        return JSONResponse(
            {"error": "invalid_params", "message": "Invalid date or service_id"},
            status_code=400,
        )

    with get_db() as conn:
        service = conn.execute(
            "SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)
        ).fetchone()
        if not service:
            return JSONResponse({"error": "service_not_found"}, status_code=404)

        exclude_id: int | None = None
        if exclude_code:
            existing = conn.execute(
                "SELECT id FROM bookings WHERE booking_code = ?", (exclude_code.upper(),)
            ).fetchone()
            if existing:
                exclude_id = existing["id"]

        data = get_day_availability(
            conn,
            target_date,
            int(service["duration_minutes"]),
            exclude_booking_id=exclude_id,
        )
        data["service"] = dict(service)
    return JSONResponse(data)


async def get_availability_summary(request: Request) -> JSONResponse:
    """Return slot counts for the upcoming days so customers can spot free days fast."""
    service_id_raw = request.query_params.get("service_id", "").strip()
    days_raw = request.query_params.get("days", "14").strip()
    try:
        service_id = int(service_id_raw)
        days = max(1, min(int(days_raw), 30))
    except ValueError:
        return JSONResponse({"error": "invalid_params"}, status_code=400)

    with get_db() as conn:
        service = conn.execute(
            "SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)
        ).fetchone()
        if not service:
            return JSONResponse({"error": "service_not_found"}, status_code=404)

        settings = conn.execute("SELECT max_advance_days FROM settings WHERE id = 1").fetchone()
        max_days = int(settings["max_advance_days"]) if settings else 14
        days = min(days, max_days + 1)

        today = today_local()
        summary = []
        for offset in range(days):
            d_str = (today + timedelta(days=offset)).isoformat()
            day_data = get_day_availability(conn, d_str, int(service["duration_minutes"]))
            avail_slots = [s for s in day_data["slots"] if s["available"]]
            summary.append(
                {
                    "date": d_str,
                    "is_open": day_data["is_open"],
                    "reason": day_data.get("reason"),
                    "available_count": len(avail_slots),
                    "first_available": avail_slots[0]["start_time"] if avail_slots else None,
                }
            )

    return JSONResponse({"days": summary})


def fetch_booking_with_service(conn: DBConnection, where_sql: str, params: tuple[Any, ...]) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""
        SELECT b.*, s.name_ar AS service_name_ar, s.name_en AS service_name_en,
               s.duration_minutes, s.price
        FROM bookings b
        JOIN services s ON s.id = b.service_id
        WHERE {where_sql}
        ORDER BY b.booking_date ASC, b.start_time ASC
        """,
        params,
    ).fetchall()
    return [row_to_dict(r) for r in rows]


async def create_booking(request: Request) -> JSONResponse:
    """Create a new customer booking after verifying slot availability."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    customer_name = str(payload.get("customer_name", "")).strip()
    customer_phone = normalize_phone(str(payload.get("customer_phone", "")))
    booking_date = str(payload.get("booking_date", "")).strip()
    start_time = str(payload.get("start_time", "")).strip()
    notes = str(payload.get("notes", "")).strip()[:300]

    try:
        service_id = int(payload.get("service_id"))
        date.fromisoformat(booking_date)
        parse_hhmm(start_time)
    except (TypeError, ValueError):
        return JSONResponse(
            {"error": "invalid_input", "message": "Invalid service, date, or time"},
            status_code=400,
        )

    if len(customer_name) < 2 or len(customer_phone) < 6:
        return JSONResponse(
            {"error": "invalid_customer", "message": "Valid name and phone number are required"},
            status_code=400,
        )

    with get_db() as conn:
        service = conn.execute(
            "SELECT * FROM services WHERE id = ? AND active = 1", (service_id,)
        ).fetchone()
        if not service:
            return JSONResponse({"error": "service_not_found"}, status_code=404)

        duration = int(service["duration_minutes"])
        ok, reason = is_slot_available(conn, booking_date, start_time, duration)
        if not ok:
            return JSONResponse(
                {"error": "slot_unavailable", "reason": reason},
                status_code=409,
            )

        end_time = format_hhmm(parse_hhmm(start_time) + duration)
        code = generate_booking_code(conn)
        conn.execute(
            """
            INSERT INTO bookings (
                booking_code, service_id, customer_name, customer_phone,
                booking_date, start_time, end_time, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
            """,
            (code, service_id, customer_name, customer_phone, booking_date, start_time, end_time, notes),
        )
        created = fetch_booking_with_service(conn, "b.booking_code = ?", (code,))[0]

    return JSONResponse({"booking": created}, status_code=201)


async def lookup_booking(request: Request) -> JSONResponse:
    """Look up booking(s) by booking code or customer phone."""
    code = request.query_params.get("code", "").strip().upper()
    phone = normalize_phone(request.query_params.get("phone", ""))

    if not code and not phone:
        return JSONResponse({"error": "missing_query"}, status_code=400)

    with get_db() as conn:
        if code:
            bookings = fetch_booking_with_service(conn, "b.booking_code = ?", (code,))
        else:
            if len(phone) < 6:
                return JSONResponse({"error": "invalid_phone"}, status_code=400)
            bookings = fetch_booking_with_service(
                conn,
                "b.customer_phone = ? AND b.booking_date >= ?",
                (phone, today_local().isoformat()),
            )
    if not bookings:
        return JSONResponse({"error": "not_found", "bookings": []}, status_code=404)

    return JSONResponse({"bookings": bookings})


async def reschedule_booking(request: Request) -> JSONResponse:
    """Reschedule an active booking by booking_code."""
    code = request.path_params["code"].strip().upper()
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    new_date = str(payload.get("booking_date", "")).strip()
    new_start = str(payload.get("start_time", "")).strip()
    try:
        date.fromisoformat(new_date)
        parse_hhmm(new_start)
    except ValueError:
        return JSONResponse({"error": "invalid_datetime"}, status_code=400)

    with get_db() as conn:
        existing = conn.execute(
            """
            SELECT b.*, s.duration_minutes
            FROM bookings b
            JOIN services s ON s.id = b.service_id
            WHERE b.booking_code = ?
            """,
            (code,),
        ).fetchone()
        if not existing:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if existing["status"] != "confirmed":
            return JSONResponse({"error": "cannot_modify_status"}, status_code=400)

        duration = int(existing["duration_minutes"])
        ok, reason = is_slot_available(
            conn,
            new_date,
            new_start,
            duration,
            exclude_booking_id=int(existing["id"]),
        )
        if not ok:
            return JSONResponse({"error": "slot_unavailable", "reason": reason}, status_code=409)

        new_end = format_hhmm(parse_hhmm(new_start) + duration)
        conn.execute(
            """
            UPDATE bookings
            SET booking_date = ?, start_time = ?, end_time = ?
            WHERE id = ?
            """,
            (new_date, new_start, new_end, existing["id"]),
        )
        updated = fetch_booking_with_service(conn, "b.id = ?", (existing["id"],))[0]

    return JSONResponse({"booking": updated})


async def cancel_booking_by_code(request: Request) -> JSONResponse:
    """Cancel a confirmed booking by booking_code."""
    code = request.path_params["code"].strip().upper()
    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM bookings WHERE booking_code = ?", (code,)
        ).fetchone()
        if not existing:
            return JSONResponse({"error": "not_found"}, status_code=404)
        if existing["status"] == "cancelled":
            updated = fetch_booking_with_service(conn, "b.id = ?", (existing["id"],))[0]
            return JSONResponse({"booking": updated})
        if existing["status"] != "confirmed":
            return JSONResponse({"error": "cannot_cancel_status"}, status_code=400)

        conn.execute("UPDATE bookings SET status = 'cancelled' WHERE id = ?", (existing["id"],))
        updated = fetch_booking_with_service(conn, "b.id = ?", (existing["id"],))[0]

    return JSONResponse({"booking": updated})


# --- Admin Endpoints ---


async def admin_login(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)
    pin = str(payload.get("pin", "")).strip()
    with get_db() as conn:
        row = conn.execute("SELECT admin_pin FROM settings WHERE id = 1").fetchone()
        expected = row["admin_pin"] if row else "1234"
    if not pin or not secrets.compare_digest(pin, expected):
        return JSONResponse({"error": "invalid_pin"}, status_code=401)
    return JSONResponse({"ok": True})


async def admin_get_bookings(request: Request) -> JSONResponse:
    target_date = request.query_params.get("date", "").strip()
    status = request.query_params.get("status", "").strip()
    upcoming_only = request.query_params.get("upcoming", "").strip() == "1"

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        clauses = ["1=1"]
        params: list[Any] = []
        if target_date:
            clauses.append("b.booking_date = ?")
            params.append(target_date)
        elif upcoming_only:
            clauses.append("b.booking_date >= ?")
            params.append(today_local().isoformat())

        if status and status != "all":
            clauses.append("b.status = ?")
            params.append(status)

        bookings = fetch_booking_with_service(conn, " AND ".join(clauses), tuple(params))

        today_str = today_local().isoformat()
        stats_rows = conn.execute(
            """
            SELECT b.status, COUNT(*) AS cnt, COALESCE(SUM(s.price), 0) AS revenue
            FROM bookings b
            JOIN services s ON s.id = b.service_id
            WHERE b.booking_date = ?
            GROUP BY b.status
            """,
            (today_str,),
        ).fetchall()
        stats = {"confirmed": 0, "completed": 0, "cancelled": 0, "no_show": 0, "expected_revenue": 0.0}
        for r in stats_rows:
            stats[r["status"]] = r["cnt"]
            if r["status"] in ("confirmed", "completed"):
                stats["expected_revenue"] += float(r["revenue"])

    return JSONResponse({"bookings": bookings, "today_stats": stats, "today": today_str})


async def admin_create_booking(request: Request) -> JSONResponse:
    """Allow barber to add a walk-in or phone booking."""
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        customer_name = str(payload.get("customer_name", "")).strip()
        customer_phone = normalize_phone(str(payload.get("customer_phone", ""))) or "000000"
        booking_date = str(payload.get("booking_date", "")).strip()
        start_time = str(payload.get("start_time", "")).strip()
        notes = str(payload.get("notes", "")).strip()[:300]

        try:
            service_id = int(payload.get("service_id"))
            date.fromisoformat(booking_date)
            start_min = parse_hhmm(start_time)
        except (TypeError, ValueError):
            return JSONResponse({"error": "invalid_input"}, status_code=400)

        if len(customer_name) < 1:
            return JSONResponse({"error": "invalid_customer"}, status_code=400)

        service = conn.execute("SELECT * FROM services WHERE id = ?", (service_id,)).fetchone()
        if not service:
            return JSONResponse({"error": "service_not_found"}, status_code=404)

        duration = int(service["duration_minutes"])
        ok, reason = is_slot_available(conn, booking_date, start_time, duration)
        if not ok:
            return JSONResponse({"error": "slot_unavailable", "reason": reason}, status_code=409)

        end_time = format_hhmm(start_min + duration)
        code = generate_booking_code(conn)
        conn.execute(
            """
            INSERT INTO bookings (
                booking_code, service_id, customer_name, customer_phone,
                booking_date, start_time, end_time, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'confirmed', ?)
            """,
            (code, service_id, customer_name, customer_phone, booking_date, start_time, end_time, notes),
        )
        created = fetch_booking_with_service(conn, "b.booking_code = ?", (code,))[0]

    return JSONResponse({"booking": created}, status_code=201)


async def admin_update_booking_status(request: Request) -> JSONResponse:
    booking_id = int(request.path_params["id"])
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    new_status = str(payload.get("status", "")).strip()
    if new_status not in ("confirmed", "completed", "cancelled", "no_show"):
        return JSONResponse({"error": "invalid_status"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        cur = conn.execute(
            "UPDATE bookings SET status = ? WHERE id = ?", (new_status, booking_id)
        )
        if cur.rowcount == 0:
            return JSONResponse({"error": "not_found"}, status_code=404)
        updated = fetch_booking_with_service(conn, "b.id = ?", (booking_id,))[0]

    return JSONResponse({"booking": updated})


async def admin_delete_booking(request: Request) -> JSONResponse:
    booking_id = int(request.path_params["id"])
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        cur = conn.execute("DELETE FROM bookings WHERE id = ?", (booking_id,))
        if cur.rowcount == 0:
            return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"ok": True})


async def admin_list_services(request: Request) -> JSONResponse:
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        services = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM services ORDER BY sort_order ASC, id ASC"
            ).fetchall()
        ]
    return JSONResponse({"services": services})


async def admin_save_service(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    service_id = request.path_params.get("id")
    name_ar = str(payload.get("name_ar", "")).strip()
    name_en = str(payload.get("name_en", "")).strip() or name_ar
    desc_ar = str(payload.get("description_ar", "")).strip()
    desc_en = str(payload.get("description_en", "")).strip()
    active = 1 if payload.get("active", True) else 0

    try:
        duration = int(payload.get("duration_minutes"))
        price = float(payload.get("price"))
        sort_order = int(payload.get("sort_order", 0))
    except (TypeError, ValueError):
        return JSONResponse({"error": "invalid_input"}, status_code=400)

    if not name_ar or duration < 5 or duration > 240 or price < 0:
        return JSONResponse({"error": "invalid_service_values"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        if service_id is not None:
            cur = conn.execute(
                """
                UPDATE services
                SET name_ar = ?, name_en = ?, description_ar = ?, description_en = ?,
                    duration_minutes = ?, price = ?, active = ?, sort_order = ?
                WHERE id = ?
                """,
                (name_ar, name_en, desc_ar, desc_en, duration, price, active, sort_order, int(service_id)),
            )
            if cur.rowcount == 0:
                return JSONResponse({"error": "not_found"}, status_code=404)
            row = row_to_dict(conn.execute("SELECT * FROM services WHERE id = ?", (int(service_id),)).fetchone())
            return JSONResponse({"service": row})

        new_id = conn.insert_and_get_id(
            """
            INSERT INTO services (
                name_ar, name_en, description_ar, description_en,
                duration_minutes, price, active, sort_order
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name_ar, name_en, desc_ar, desc_en, duration, price, active, sort_order),
        )
        row = row_to_dict(conn.execute("SELECT * FROM services WHERE id = ?", (new_id,)).fetchone())
        return JSONResponse({"service": row}, status_code=201)


async def admin_delete_service(request: Request) -> JSONResponse:
    service_id = int(request.path_params["id"])
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        has_bookings = conn.execute(
            "SELECT 1 FROM bookings WHERE service_id = ? LIMIT 1", (service_id,)
        ).fetchone()
        if has_bookings:
            # Soft-disable instead of breaking historical booking foreign keys
            conn.execute("UPDATE services SET active = 0 WHERE id = ?", (service_id,))
            return JSONResponse({"ok": True, "soft_disabled": True})
        cur = conn.execute("DELETE FROM services WHERE id = ?", (service_id,))
        if cur.rowcount == 0:
            return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"ok": True, "soft_disabled": False})


async def admin_get_hours(request: Request) -> JSONResponse:
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        hours = [
            dict(r)
            for r in conn.execute("SELECT * FROM working_hours ORDER BY weekday ASC").fetchall()
        ]
    return JSONResponse({"working_hours": hours})


async def admin_update_hours(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    hours_list = payload.get("working_hours", [])
    if not isinstance(hours_list, list) or len(hours_list) != 7:
        return JSONResponse({"error": "invalid_hours_list"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        for item in hours_list:
            weekday = int(item["weekday"])
            is_open = 1 if item.get("is_open") else 0
            open_time = str(item.get("open_time", "10:00")).strip()
            close_time = str(item.get("close_time", "22:00")).strip()
            break_start = str(item.get("break_start") or "").strip()
            break_end = str(item.get("break_end") or "").strip()

            try:
                o_m = parse_hhmm(open_time)
                c_m = parse_hhmm(close_time)
                if is_open and c_m <= o_m:
                    return JSONResponse({"error": "close_before_open"}, status_code=400)
                if break_start and break_end:
                    if parse_hhmm(break_end) <= parse_hhmm(break_start):
                        return JSONResponse({"error": "invalid_break"}, status_code=400)
                else:
                    break_start, break_end = "", ""
            except ValueError:
                return JSONResponse({"error": "invalid_time_format"}, status_code=400)

            conn.execute(
                """
                UPDATE working_hours
                SET is_open = ?, open_time = ?, close_time = ?, break_start = ?, break_end = ?
                WHERE weekday = ?
                """,
                (is_open, open_time, close_time, break_start, break_end, weekday),
            )

        updated = [
            dict(r)
            for r in conn.execute("SELECT * FROM working_hours ORDER BY weekday ASC").fetchall()
        ]
    return JSONResponse({"working_hours": updated})


async def admin_get_blocks(request: Request) -> JSONResponse:
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        blocks = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM blocked_slots ORDER BY block_date ASC, start_time ASC"
            ).fetchall()
        ]
    return JSONResponse({"blocks": blocks})


async def admin_create_block(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    block_date = str(payload.get("block_date", "")).strip()
    all_day = 1 if payload.get("all_day") else 0
    start_time = str(payload.get("start_time") or "").strip()
    end_time = str(payload.get("end_time") or "").strip()
    reason = str(payload.get("reason", "")).strip()[:200]

    try:
        date.fromisoformat(block_date)
        if not all_day:
            if parse_hhmm(end_time) <= parse_hhmm(start_time):
                return JSONResponse({"error": "invalid_block_range"}, status_code=400)
        else:
            start_time, end_time = "", ""
    except ValueError:
        return JSONResponse({"error": "invalid_block_input"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        new_block_id = conn.insert_and_get_id(
            """
            INSERT INTO blocked_slots (block_date, start_time, end_time, all_day, reason)
            VALUES (?, ?, ?, ?, ?)
            """,
            (block_date, start_time, end_time, all_day, reason),
        )
        block = row_to_dict(
            conn.execute("SELECT * FROM blocked_slots WHERE id = ?", (new_block_id,)).fetchone()
        )
    return JSONResponse({"block": block}, status_code=201)


async def admin_delete_block(request: Request) -> JSONResponse:
    block_id = int(request.path_params["id"])
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        cur = conn.execute("DELETE FROM blocked_slots WHERE id = ?", (block_id,))
        if cur.rowcount == 0:
            return JSONResponse({"error": "not_found"}, status_code=404)
    return JSONResponse({"ok": True})


async def admin_get_settings(request: Request) -> JSONResponse:
    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err
        settings = row_to_dict(conn.execute("SELECT * FROM settings WHERE id = 1").fetchone())
    return JSONResponse({"settings": settings})


async def admin_update_settings(request: Request) -> JSONResponse:
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({"error": "invalid_json"}, status_code=400)

    with get_db() as conn:
        err = require_admin(request, conn)
        if err:
            return err

        current = row_to_dict(conn.execute("SELECT * FROM settings WHERE id = 1").fetchone())
        shop_name_ar = str(payload.get("shop_name_ar", current["shop_name_ar"])).strip()
        shop_name_en = str(payload.get("shop_name_en", current["shop_name_en"])).strip()
        barber_name_ar = str(payload.get("barber_name_ar", current["barber_name_ar"])).strip()
        barber_name_en = str(payload.get("barber_name_en", current["barber_name_en"])).strip()
        barber_phone = normalize_phone(str(payload.get("barber_phone", current["barber_phone"])))
        currency = str(payload.get("currency", current["currency"])).strip() or "د.ع"
        new_pin = str(payload.get("admin_pin", "")).strip() or current["admin_pin"]

        try:
            slot_step = int(payload.get("slot_step_minutes", current["slot_step_minutes"]))
            max_days = int(payload.get("max_advance_days", current["max_advance_days"]))
        except (TypeError, ValueError):
            return JSONResponse({"error": "invalid_numbers"}, status_code=400)

        if slot_step not in (10, 15, 20, 30, 60) or not (1 <= max_days <= 60):
            return JSONResponse({"error": "invalid_range"}, status_code=400)
        if len(new_pin) < 4:
            return JSONResponse({"error": "pin_too_short"}, status_code=400)

        conn.execute(
            """
            UPDATE settings
            SET shop_name_ar = ?, shop_name_en = ?, barber_name_ar = ?, barber_name_en = ?,
                barber_phone = ?, currency = ?, slot_step_minutes = ?, max_advance_days = ?, admin_pin = ?
            WHERE id = 1
            """,
            (
                shop_name_ar,
                shop_name_en,
                barber_name_ar,
                barber_name_en,
                barber_phone,
                currency,
                slot_step,
                max_days,
                new_pin,
            ),
        )
        updated = row_to_dict(conn.execute("SELECT * FROM settings WHERE id = 1").fetchone())

    return JSONResponse({"settings": updated})


async def health_check(_: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


init_db()

routes = [
    Route("/", home_page, methods=["GET"]),
    Route("/admin", admin_page, methods=["GET"]),
    Route("/health", health_check, methods=["GET"]),
    Route("/api/shop", get_shop_info, methods=["GET"]),
    Route("/api/availability", get_availability, methods=["GET"]),
    Route("/api/availability/summary", get_availability_summary, methods=["GET"]),
    Route("/api/bookings", create_booking, methods=["POST"]),
    Route("/api/bookings/lookup", lookup_booking, methods=["GET"]),
    Route("/api/bookings/{code}/reschedule", reschedule_booking, methods=["PATCH"]),
    Route("/api/bookings/{code}/cancel", cancel_booking_by_code, methods=["POST"]),
    Route("/api/admin/login", admin_login, methods=["POST"]),
    Route("/api/admin/bookings", admin_get_bookings, methods=["GET"]),
    Route("/api/admin/bookings", admin_create_booking, methods=["POST"]),
    Route("/api/admin/bookings/{id:int}/status", admin_update_booking_status, methods=["PATCH"]),
    Route("/api/admin/bookings/{id:int}", admin_delete_booking, methods=["DELETE"]),
    Route("/api/admin/services", admin_list_services, methods=["GET"]),
    Route("/api/admin/services", admin_save_service, methods=["POST"]),
    Route("/api/admin/services/{id:int}", admin_save_service, methods=["PUT"]),
    Route("/api/admin/services/{id:int}", admin_delete_service, methods=["DELETE"]),
    Route("/api/admin/hours", admin_get_hours, methods=["GET"]),
    Route("/api/admin/hours", admin_update_hours, methods=["PUT"]),
    Route("/api/admin/blocks", admin_get_blocks, methods=["GET"]),
    Route("/api/admin/blocks", admin_create_block, methods=["POST"]),
    Route("/api/admin/blocks/{id:int}", admin_delete_block, methods=["DELETE"]),
    Route("/api/admin/settings", admin_get_settings, methods=["GET"]),
    Route("/api/admin/settings", admin_update_settings, methods=["PUT"]),
    Mount("/static", StaticFiles(directory=STATIC_DIR), name="static"),
]

app = Starlette(debug=False, routes=routes)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


if __name__ == "__main__":
    import uvicorn

    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "8000"))
    uvicorn.run("app:app", host=host, port=port, reload=False)
