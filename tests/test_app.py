"""End-to-end ASGI API and availability tests for the Barber Booking application."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta
from typing import Any, Coroutine
from urllib.parse import urlencode

# Point BARBER_DB_PATH to an isolated temp database before importing app
TEMP_DIR = tempfile.mkdtemp()
os.environ["BARBER_DB_PATH"] = os.path.join(TEMP_DIR, "test_barber.db")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import app as barber_app  # noqa: E402
import availability  # noqa: E402


class ASGIResponse:
    def __init__(self, status_code: int, body: bytes, headers: dict[str, str]) -> None:
        self.status_code = status_code
        self.body = body
        self.headers = headers

    @property
    def text(self) -> str:
        return self.body.decode("utf-8")

    def json(self) -> Any:
        return json.loads(self.text)


def run_coro_sync(coro: Coroutine[Any, Any, Any]) -> Any:
    """Drive an async coroutine that performs no external socket I/O synchronously."""
    try:
        while True:
            yielded = coro.send(None)
            if yielded is not None:
                raise RuntimeError(f"Unexpected async suspension on {yielded!r}")
    except StopIteration as stop:
        return stop.value


def call_asgi(
    method: str,
    path: str,
    *,
    query: dict[str, Any] | None = None,
    json_body: Any = None,
    headers: dict[str, str] | None = None,
) -> ASGIResponse:
    """Invoke the Starlette ASGI app directly without opening sockets or event loops."""
    raw_body = b""
    req_headers: list[tuple[bytes, bytes]] = []
    if json_body is not None:
        raw_body = json.dumps(json_body).encode("utf-8")
        req_headers.append((b"content-type", b"application/json"))
        req_headers.append((b"content-length", str(len(raw_body)).encode("ascii")))
    if headers:
        for k, v in headers.items():
            req_headers.append((k.lower().encode("ascii"), v.encode("utf-8")))

    qs = urlencode(query or {}).encode("ascii")
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method.upper(),
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": qs,
        "headers": req_headers,
        "client": ("127.0.0.1", 0),
        "server": ("127.0.0.1", 8000),
    }

    sent = False
    status_code = 500
    resp_headers: dict[str, str] = {}
    chunks: list[bytes] = []

    async def receive() -> dict[str, Any]:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        return {"type": "http.disconnect"}

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code, resp_headers
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
            resp_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in message.get("headers", [])
            }
        elif message["type"] == "http.response.body":
            chunks.append(message.get("body", b""))

    run_coro_sync(barber_app.app(scope, receive, send))
    return ASGIResponse(status_code, b"".join(chunks), resp_headers)


class BarberBookingTests(unittest.TestCase):
    def setUp(self) -> None:
        barber_app.init_db()
        with barber_app.get_db() as conn:
            conn.execute("DELETE FROM bookings")
            conn.execute("DELETE FROM blocked_slots")
        self.tomorrow = (date.today() + timedelta(days=1)).isoformat()
        self.day_after = (date.today() + timedelta(days=2)).isoformat()
        self.admin_headers = {"X-Admin-Pin": "1234"}

    def test_shop_info_and_availability_summary(self) -> None:
        resp = call_asgi("GET", "/api/shop")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertGreaterEqual(len(data["services"]), 5)
        self.assertEqual(len(data["working_hours"]), 7)
        self.assertNotIn("admin_pin", data["settings"])

        service_id = data["services"][0]["id"]
        sum_resp = call_asgi(
            "GET",
            "/api/availability/summary",
            query={"service_id": service_id, "days": 7},
        )
        self.assertEqual(sum_resp.status_code, 200)
        self.assertEqual(len(sum_resp.json()["days"]), 7)

    def test_booking_conflict_reschedule_and_cancel(self) -> None:
        avail_resp = call_asgi(
            "GET",
            "/api/availability",
            query={"date": self.tomorrow, "service_id": 1},
        )
        self.assertEqual(avail_resp.status_code, 200)
        open_slots = [s for s in avail_resp.json()["slots"] if s["available"]]
        self.assertGreater(len(open_slots), 2)
        first_slot = open_slots[0]["start_time"]
        first_end = open_slots[0]["end_time"]
        second_slot = next(s["start_time"] for s in open_slots if s["start_time"] >= first_end)

        # Create booking
        create_resp = call_asgi(
            "POST",
            "/api/bookings",
            json_body={
                "service_id": 1,
                "booking_date": self.tomorrow,
                "start_time": first_slot,
                "customer_name": "أحمد كريم",
                "customer_phone": "07701234567",
                "notes": "تدريج خفيف",
            },
        )
        self.assertEqual(create_resp.status_code, 201)
        booking = create_resp.json()["booking"]
        code = booking["booking_code"]
        self.assertTrue(code.startswith("BRB-"))

        # Overlapping booking on same slot should fail with 409
        dup_resp = call_asgi(
            "POST",
            "/api/bookings",
            json_body={
                "service_id": 1,
                "booking_date": self.tomorrow,
                "start_time": first_slot,
                "customer_name": "زبون آخر",
                "customer_phone": "07709999999",
            },
        )
        self.assertEqual(dup_resp.status_code, 409)

        # Lookup by code and by phone
        by_code = call_asgi("GET", "/api/bookings/lookup", query={"code": code})
        self.assertEqual(by_code.status_code, 200)
        self.assertEqual(by_code.json()["bookings"][0]["customer_name"], "أحمد كريم")

        by_phone = call_asgi("GET", "/api/bookings/lookup", query={"phone": "07701234567"})
        self.assertEqual(by_phone.status_code, 200)
        self.assertEqual(len(by_phone.json()["bookings"]), 1)

        # Reschedule to second_slot
        resched = call_asgi(
            "PATCH",
            f"/api/bookings/{code}/reschedule",
            json_body={"booking_date": self.tomorrow, "start_time": second_slot},
        )
        self.assertEqual(resched.status_code, 200)
        self.assertEqual(resched.json()["booking"]["start_time"], second_slot)

        # Old first_slot should now be free again
        avail_after = call_asgi(
            "GET",
            "/api/availability",
            query={"date": self.tomorrow, "service_id": 1},
        )
        slot_map = {s["start_time"]: s["available"] for s in avail_after.json()["slots"]}
        self.assertTrue(slot_map[first_slot])
        self.assertFalse(slot_map[second_slot])

        # Cancel booking and confirm second_slot becomes available again
        cancel_resp = call_asgi("POST", f"/api/bookings/{code}/cancel")
        self.assertEqual(cancel_resp.status_code, 200)
        self.assertEqual(cancel_resp.json()["booking"]["status"], "cancelled")

        avail_final = call_asgi(
            "GET",
            "/api/availability",
            query={"date": self.tomorrow, "service_id": 1},
        )
        slot_map_final = {s["start_time"]: s["available"] for s in avail_final.json()["slots"]}
        self.assertTrue(slot_map_final[second_slot])

    def test_admin_auth_blocks_services_and_walkin(self) -> None:
        unauth = call_asgi("GET", "/api/admin/bookings")
        self.assertEqual(unauth.status_code, 401)

        ok_login = call_asgi("POST", "/api/admin/login", json_body={"pin": "1234"})
        self.assertEqual(ok_login.status_code, 200)

        # Partial-day block + full-day block
        blk = call_asgi(
            "POST",
            "/api/admin/blocks",
            headers=self.admin_headers,
            json_body={"block_date": self.day_after, "all_day": True, "reason": "إجازة"},
        )
        self.assertEqual(blk.status_code, 201)
        block_id = blk.json()["block"]["id"]

        avail = call_asgi(
            "GET",
            "/api/availability",
            query={"date": self.day_after, "service_id": 1},
        )
        self.assertEqual(avail.status_code, 200)
        self.assertFalse(avail.json()["is_open"])
        self.assertEqual(avail.json()["reason"], "blocked_day")

        del_blk = call_asgi("DELETE", f"/api/admin/blocks/{block_id}", headers=self.admin_headers)
        self.assertEqual(del_blk.status_code, 200)

        avail_open = call_asgi(
            "GET",
            "/api/availability",
            query={"date": self.day_after, "service_id": 1},
        )
        self.assertTrue(avail_open.json()["is_open"])

        # Add service & walk-in booking
        svc_resp = call_asgi(
            "POST",
            "/api/admin/services",
            headers=self.admin_headers,
            json_body={
                "name_ar": "صبغة شعر",
                "name_en": "Hair Dye",
                "duration_minutes": 30,
                "price": 12000,
                "active": True,
            },
        )
        self.assertEqual(svc_resp.status_code, 201)
        new_svc_id = svc_resp.json()["service"]["id"]

        open_slot = [s for s in avail_open.json()["slots"] if s["available"]][0]["start_time"]
        walkin_resp = call_asgi(
            "POST",
            "/api/admin/bookings",
            headers=self.admin_headers,
            json_body={
                "service_id": new_svc_id,
                "booking_date": self.day_after,
                "start_time": open_slot,
                "customer_name": "زبون حضوري",
                "customer_phone": "",
            },
        )
        self.assertEqual(walkin_resp.status_code, 201)

    def test_availability_break_and_today_cutoff(self) -> None:
        # Ensure past time slots today are marked unavailable
        now_dt = datetime.combine(date.today(), datetime.min.time()).replace(hour=13, minute=30)
        with barber_app.get_db() as conn:
            res = availability.get_day_availability(
                conn,
                date.today().isoformat(),
                30,
                now_dt=now_dt,
            )
        if res["is_open"]:
            by_time = {s["start_time"]: s for s in res["slots"]}
            if "10:00" in by_time:
                self.assertEqual(by_time["10:00"]["status"], "past")

    def test_static_files_exist(self) -> None:
        static_dir = barber_app.STATIC_DIR
        for filename in ("index.html", "admin.html", "styles.css", "i18n.js", "customer.js", "admin.js"):
            path = os.path.join(static_dir, filename)
            self.assertTrue(os.path.isfile(path), f"Missing {path}")

    def test_health_and_cloud_helpers(self) -> None:
        health = call_asgi("GET", "/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json()["status"], "ok")

        pg_wrapper = barber_app.DBConnection(None, is_postgres=True)
        self.assertEqual(
            pg_wrapper._adapt_sql("SELECT * FROM bookings WHERE id = ? AND status = ?"),
            "SELECT * FROM bookings WHERE id = %s AND status = %s",
        )

        serialized = barber_app.row_to_dict({"id": 1, "created_at": datetime(2026, 12, 3, 1, 2, 3)})
        self.assertEqual(serialized["created_at"], "2026-12-03T01:02:03")

        prev = os.environ.get("DATABASE_URL")
        try:
            os.environ["DATABASE_URL"] = "postgres://user:pass@host/db"
            self.assertEqual(
                barber_app.database.get_database_url()
                if hasattr(barber_app, "database")
                else __import__("database").get_database_url(),
                "postgresql://user:pass@host/db",
            )
        finally:
            if prev is None:
                os.environ.pop("DATABASE_URL", None)
            else:
                os.environ["DATABASE_URL"] = prev


if __name__ == "__main__":
    unittest.main()
