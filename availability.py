"""Availability calculation and time-slot conflict helpers."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from database import now_local


def parse_hhmm(value: str) -> int:
    """Convert 'HH:MM' into minutes since midnight."""
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Invalid time format: {value}")
    hours, minutes = int(parts[0]), int(parts[1])
    if not (0 <= hours <= 23 and 0 <= minutes <= 59):
        raise ValueError(f"Time out of range: {value}")
    return hours * 60 + minutes


def format_hhmm(minutes: int) -> str:
    """Convert minutes since midnight into 'HH:MM'."""
    hours, mins = divmod(minutes, 60)
    return f"{hours:02d}:{mins:02d}"


def intervals_overlap(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    """Return True if half-open intervals [a_start, a_end) and [b_start, b_end) overlap."""
    return a_start < b_end and b_start < a_end


def get_day_availability(
    conn: Any,
    target_date_str: str,
    service_duration: int,
    exclude_booking_id: int | None = None,
    now_dt: datetime | None = None,
) -> dict[str, Any]:
    """Compute available and unavailable slots for a given date and service duration."""
    target_date = date.fromisoformat(target_date_str)
    weekday = target_date.weekday()

    settings = conn.execute("SELECT * FROM settings WHERE id = 1").fetchone()
    step = int(settings["slot_step_minutes"]) if settings else 15
    max_days = int(settings["max_advance_days"]) if settings else 14

    now = now_dt or now_local()
    today = now.date()

    if target_date < today:
        return {
            "date": target_date_str,
            "is_open": False,
            "reason": "past_date",
            "slots": [],
        }

    if target_date > today + timedelta(days=max_days):
        return {
            "date": target_date_str,
            "is_open": False,
            "reason": "beyond_advance_limit",
            "slots": [],
        }

    hours = conn.execute(
        "SELECT * FROM working_hours WHERE weekday = ?", (weekday,)
    ).fetchone()
    if not hours or not hours["is_open"]:
        return {
            "date": target_date_str,
            "is_open": False,
            "reason": "closed_day",
            "slots": [],
        }

    open_min = parse_hhmm(hours["open_time"])
    close_min = parse_hhmm(hours["close_time"])
    if close_min <= open_min:
        return {
            "date": target_date_str,
            "is_open": False,
            "reason": "closed_day",
            "slots": [],
        }

    busy_intervals: list[tuple[int, int, str]] = []

    # Daily break window
    break_start = (hours["break_start"] or "").strip()
    break_end = (hours["break_end"] or "").strip()
    if break_start and break_end:
        b_s = parse_hhmm(break_start)
        b_e = parse_hhmm(break_end)
        if b_e > b_s:
            busy_intervals.append((b_s, b_e, "break"))

    # Blocked slots / day-off overrides
    blocks = conn.execute(
        "SELECT * FROM blocked_slots WHERE block_date = ?", (target_date_str,)
    ).fetchall()
    for blk in blocks:
        if blk["all_day"]:
            return {
                "date": target_date_str,
                "is_open": False,
                "reason": "blocked_day",
                "block_reason": blk["reason"],
                "slots": [],
            }
        if blk["start_time"] and blk["end_time"]:
            s_m = parse_hhmm(blk["start_time"])
            e_m = parse_hhmm(blk["end_time"])
            if e_m > s_m:
                busy_intervals.append((s_m, e_m, "blocked"))

    # Existing active bookings
    query = """
        SELECT id, start_time, end_time
        FROM bookings
        WHERE booking_date = ? AND status = 'confirmed'
    """
    params: list[Any] = [target_date_str]
    if exclude_booking_id is not None:
        query += " AND id != ?"
        params.append(exclude_booking_id)

    for bk in conn.execute(query, params).fetchall():
        busy_intervals.append(
            (parse_hhmm(bk["start_time"]), parse_hhmm(bk["end_time"]), "booked")
        )

    # Current time cutoff for today (with 10-minute grace buffer)
    min_start_today = -1
    if target_date == today:
        min_start_today = now.hour * 60 + now.minute + 10

    slots: list[dict[str, Any]] = []
    cursor = open_min
    while cursor + service_duration <= close_min:
        slot_start = cursor
        slot_end = cursor + service_duration
        status = "available"

        if target_date == today and slot_start < min_start_today:
            status = "past"
        else:
            for b_start, b_end, reason in busy_intervals:
                if intervals_overlap(slot_start, slot_end, b_start, b_end):
                    status = reason
                    break

        slots.append(
            {
                "start_time": format_hhmm(slot_start),
                "end_time": format_hhmm(slot_end),
                "available": status == "available",
                "status": status,
            }
        )
        cursor += step

    return {
        "date": target_date_str,
        "is_open": True,
        "open_time": hours["open_time"],
        "close_time": hours["close_time"],
        "slots": slots,
    }


def is_slot_available(
    conn: Any,
    target_date_str: str,
    start_time_str: str,
    service_duration: int,
    exclude_booking_id: int | None = None,
    now_dt: datetime | None = None,
) -> tuple[bool, str]:
    """Validate whether a specific start time is available for booking."""
    availability = get_day_availability(
        conn,
        target_date_str,
        service_duration,
        exclude_booking_id=exclude_booking_id,
        now_dt=now_dt,
    )
    if not availability["is_open"]:
        return False, availability.get("reason", "closed")

    for slot in availability["slots"]:
        if slot["start_time"] == start_time_str:
            return slot["available"], slot["status"]

    # Also handle custom walk-in/manual times aligned to minute precision?
    # For customer bookings, the slot must match an available slot or fit cleanly.
    return False, "invalid_slot"
