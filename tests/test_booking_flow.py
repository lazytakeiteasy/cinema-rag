"""Test logic đặt vé bằng cursor giả (không cần SQL Server). Chỉ kiểm tra luồng Python,
không kiểm tra cú pháp T-SQL."""
import unittest
from contextlib import contextmanager
from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from app import booking, db


class FakeCursor:
    def __init__(self, responders, fail_on=None):
        self.responders, self.fail_on = responders, fail_on
        self.calls, self._rows = [], []

    def execute(self, sql, *params):
        self.calls.append((sql, params))
        if self.fail_on and self.fail_on[0] in sql:
            raise self.fail_on[1]
        self._rows = next((rows for key, rows in self.responders if key in sql), [])
        return self

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def sql_with(self, text):
        return [c for c in self.calls if text in c[0]]


class Harness(unittest.TestCase):
    def run_with(self, responders, fn, fail_on=None):
        cur = FakeCursor(responders, fail_on)
        state = {"committed": False}

        @contextmanager
        def fake_tx():
            yield cur
            state["committed"] = True      # chỉ chạy tới đây khi khối with không lỗi

        with patch.object(db, "transaction", fake_tx), \
             patch.object(booking, "get_booking", return_value={"BookingID": 77}):
            try:
                result, error = fn(), None
            except Exception as exc:   # noqa: BLE001
                result, error = None, exc
        return cur, result, error, state["committed"]


class HoldTests(Harness):
    OK = [("FROM dbo.Screenings sc", [(5, Decimal("90000"))]),
          ("SELECT SeatID FROM dbo.Seats", [(1,), (2,)]),
          ("OUTPUT INSERTED.BookingID", [(77,)])]

    def test_success_inserts_one_ticket_per_seat(self):
        cur, result, err, committed = self.run_with(self.OK, lambda: booking.hold_seats(9, 3, [2, 1]))
        self.assertIsNone(err)
        self.assertTrue(committed)
        self.assertEqual(result, {"BookingID": 77})
        self.assertEqual(len(cur.sql_with("INSERT INTO dbo.Tickets")), 2)
        total = cur.sql_with("INSERT INTO dbo.Bookings")[0][1][1]
        self.assertEqual(total, Decimal("180000"))
        self.assertTrue(cur.sql_with("usp_ExpireHolds"))          # dọn ghế quá hạn trước khi chèn

    def test_seat_outside_room_is_rejected_and_rolled_back(self):
        responders = [r for r in self.OK if "SeatID FROM" not in r[0]] + [("SELECT SeatID FROM dbo.Seats", [(1,)])]
        cur, _, err, committed = self.run_with(responders, lambda: booking.hold_seats(9, 3, [1, 2]))
        self.assertIsInstance(err, booking.BookingError)
        self.assertEqual(err.status, 400)
        self.assertFalse(committed)                               # không commit => việc hủy đơn cũ cũng được hoàn tác
        self.assertFalse(cur.sql_with("INSERT INTO dbo.Tickets"))

    def test_started_or_missing_screening(self):
        responders = [r for r in self.OK if "Screenings" not in r[0]]
        _, _, err, _ = self.run_with(responders, lambda: booking.hold_seats(9, 3, [1]))
        self.assertEqual(err.status, 404)

    def test_double_booking_becomes_409(self):
        _, _, err, committed = self.run_with(
            self.OK, lambda: booking.hold_seats(9, 3, [1, 2]),
            fail_on=("INSERT INTO dbo.Tickets", Exception("23000", "unique index violated")))
        self.assertIsInstance(err, booking.BookingError)
        self.assertEqual(err.status, 409)
        self.assertFalse(committed)

    def test_other_database_errors_are_not_hidden(self):
        _, _, err, _ = self.run_with(
            self.OK, lambda: booking.hold_seats(9, 3, [1, 2]),
            fail_on=("INSERT INTO dbo.Tickets", Exception("08S01", "mất kết nối")))
        self.assertNotIsInstance(err, booking.BookingError)
        self.assertIsNotNone(err)


class PayCancelTests(Harness):
    def test_pay_success_writes_payment(self):
        cur, _, err, committed = self.run_with(
            [("FROM dbo.Bookings WITH", [("PENDING", Decimal("180000"), 1)])], lambda: booking.pay_booking(9, 77))
        self.assertIsNone(err); self.assertTrue(committed)
        self.assertEqual(len(cur.sql_with("INSERT INTO dbo.Payments")), 1)
        self.assertTrue(any("'SOLD'" in c[0] for c in cur.calls))

    def test_pay_expired_releases_seats_and_reports_409(self):
        cur, _, err, committed = self.run_with(
            [("FROM dbo.Bookings WITH", [("PENDING", Decimal("180000"), 0)])], lambda: booking.pay_booking(9, 77))
        self.assertEqual(err.status, 409)
        self.assertTrue(committed)                                # việc nhả ghế phải được lưu dù trả lỗi
        self.assertFalse(cur.sql_with("INSERT INTO dbo.Payments"))
        self.assertTrue(any("'EXPIRED'" in c[0] for c in cur.calls))

    def test_pay_twice_does_not_charge_twice(self):
        cur, _, err, _ = self.run_with(
            [("FROM dbo.Bookings WITH", [("CONFIRMED", Decimal("180000"), 0)])], lambda: booking.pay_booking(9, 77))
        self.assertIsNone(err)
        self.assertFalse(cur.sql_with("INSERT INTO dbo.Payments"))

    def test_pay_someone_elses_or_missing_booking(self):
        _, _, err, _ = self.run_with([], lambda: booking.pay_booking(9, 77))
        self.assertEqual(err.status, 404)

    def test_cancel_pending_ok_but_confirmed_refused(self):
        cur, _, err, _ = self.run_with([("FROM dbo.Bookings WITH", [("PENDING",)])], lambda: booking.cancel_booking(9, 77))
        self.assertIsNone(err)
        self.assertTrue(any("'CANCELLED'" in c[0] for c in cur.calls))
        _, _, err, _ = self.run_with([("FROM dbo.Bookings WITH", [("CONFIRMED",)])], lambda: booking.cancel_booking(9, 77))
        self.assertEqual(err.status, 409)


class CreateScreeningTests(Harness):
    FUTURE = datetime.now().replace(second=0, microsecond=0) + timedelta(days=2)

    def base(self, **over):
        r = {"movie": [(120, "NOW_SHOWING")], "room": [(4, "ACTIVE")], "clash": [], "new": [(31,)]}
        r.update(over)
        return [("FROM dbo.Movies", r["movie"]), ("FROM dbo.Rooms", r["room"]),
                ("FROM dbo.Screenings s WITH", r["clash"]), ("INTO @new", r["new"])]

    def go(self, responders, start=None):
        with patch.object(db, "fetch_all", return_value=[{"ScreeningID": 31}]):
            return self.run_with(responders, lambda: booking.create_screening(1, 2, "P03", start or self.FUTURE, 90000))

    def test_success_computes_end_from_duration(self):
        cur, result, err, committed = self.go(self.base())
        self.assertIsNone(err); self.assertTrue(committed)
        params = cur.sql_with("INTO @new")[0][1]
        self.assertEqual(params[3] - params[2], timedelta(minutes=120))   # EndTime - StartTime

    def test_overlap_names_the_clashing_screening(self):
        clash = [("Vương Quốc Mây", self.FUTURE, self.FUTURE + timedelta(minutes=95))]
        cur, _, err, committed = self.go(self.base(clash=clash))
        self.assertEqual(err.status, 409)
        self.assertIn("Vương Quốc Mây", err.message)
        self.assertFalse(committed)
        self.assertFalse(cur.sql_with("INTO @new"))

    def test_rejects_past_ended_movie_and_inactive_room(self):
        _, _, err, _ = self.go(self.base(), start=datetime.now() - timedelta(hours=1))
        self.assertEqual(err.status, 400)
        _, _, err, _ = self.go(self.base(movie=[(120, "ENDED")]))
        self.assertEqual(err.status, 409)
        _, _, err, _ = self.go(self.base(room=[(9, "MAINTENANCE")]))
        self.assertEqual(err.status, 409)


if __name__ == "__main__":
    unittest.main()
