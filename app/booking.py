"""Nghiệp vụ đặt vé. Mọi thao tác ghi nằm trong MỘT transaction.

Chống bán trùng ghế do chính CSDL bảo đảm: index duy nhất UX_Tickets_ActiveSeat chỉ cho phép
một vé còn hiệu lực (HELD/SOLD) trên mỗi (suất chiếu, ghế). Hai người cùng bấm một ghế thì
người đến sau nhận lỗi vi phạm ràng buộc, ta dịch thành thông báo 409.

Thanh toán hiện là GIẢ LẬP (không có cổng thanh toán thật): bấm "Thanh toán" là thành công.
"""
from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Any

from . import db
from .chatbot import tools

log = logging.getLogger(__name__)

MAX_SEATS = 8        # số ghế tối đa mỗi đơn
HOLD_MINUTES = 10    # thời gian giữ chỗ


class BookingError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def validate_seat_ids(seat_ids: list[int]) -> list[int]:
    """Bỏ trùng, kiểm tra số lượng; trả về danh sách đã sắp xếp."""
    try:
        unique = sorted({int(s) for s in seat_ids})
    except (TypeError, ValueError):
        raise BookingError(400, "Mã ghế không hợp lệ")
    if not unique:
        raise BookingError(400, "Bạn chưa chọn ghế nào")
    if len(unique) > MAX_SEATS:
        raise BookingError(400, f"Mỗi đơn tối đa {MAX_SEATS} ghế")
    return unique


def _is_unique_violation(exc: Exception) -> bool:
    # pyodbc đặt SQLSTATE ở args[0]; 23000 = vi phạm ràng buộc (khóa/unique)
    return bool(getattr(exc, "args", None)) and exc.args[0] == "23000"


# --------------------------------------------------------------------- đọc
def get_booking(user_id: int, booking_id: int) -> dict[str, Any] | None:
    rows = db.fetch_all(
        "SELECT BookingID, BookedAt, TotalAmount, BookingStatus, SecondsLeft, ScreeningID, Title, "
        "RoomName, StartTime, TicketCount, Seats, PaymentStatus "
        "FROM dbo.vw_BookingDetail WHERE BookingID = ? AND UserID = ?",
        (int(booking_id), int(user_id)),
    )
    return rows[0] if rows else None


def list_my_bookings(user_id: int) -> list[dict[str, Any]]:
    return tools.get_my_bookings(user_id, limit=20)["bookings"]


def seat_map(user_id: int, screening_id: int) -> dict[str, Any] | None:
    info = db.fetch_all(
        "SELECT ScreeningID, MovieID, Title, RoomName, RoomType, StartTime, EndTime, BasePrice, "
        "[Status], RoomStatus, TotalSeats, AvailableSeats "
        "FROM dbo.vw_ScreeningAvailability WHERE ScreeningID = ?",
        (int(screening_id),),
    )
    if not info:
        return None
    mine = db.fetch_all(
        "SELECT t.SeatID, b.BookingID, DATEDIFF(SECOND, SYSDATETIME(), b.ExpiresAt) AS SecondsLeft "
        "FROM dbo.Tickets t JOIN dbo.Bookings b ON b.BookingID = t.BookingID "
        "WHERE b.UserID = ? AND b.[Status] = 'PENDING' AND t.ScreeningID = ? AND t.[Status] = 'HELD' "
        "AND b.ExpiresAt > SYSDATETIME()",
        (int(user_id), int(screening_id)),
    )
    pending = {"booking_id": mine[0]["BookingID"], "seconds_left": mine[0]["SecondsLeft"]} if mine else None
    return {
        "screening": info[0],
        "seats": tools.get_seat_map(screening_id),
        "mine": [m["SeatID"] for m in mine],
        "pending": pending,
    }


# -------------------------------------------------------------------- ghi
def expire_holds() -> None:
    """Giải phóng ghế của các đơn giữ chỗ quá hạn."""
    with db.transaction() as cur:
        cur.execute("EXEC dbo.usp_ExpireHolds")


def hold_seats(user_id: int, screening_id: int, seat_ids: list[int]) -> dict[str, Any]:
    seats = validate_seat_ids(seat_ids)
    try:
        with db.transaction() as cur:
            cur.execute("EXEC dbo.usp_ExpireHolds")   # vé HELD quá hạn vẫn chiếm index nên phải dọn trước
            # Mỗi khách chỉ giữ một đơn chờ thanh toán: đơn cũ tự được hủy khi chọn lại ghế.
            cur.execute(
                "UPDATE t SET t.[Status] = 'CANCELLED' FROM dbo.Tickets t "
                "JOIN dbo.Bookings b ON b.BookingID = t.BookingID "
                "WHERE b.UserID = ? AND b.[Status] = 'PENDING' AND t.[Status] = 'HELD'",
                user_id,
            )
            cur.execute(
                "UPDATE dbo.Bookings SET [Status] = 'CANCELLED', ExpiresAt = NULL "
                "WHERE UserID = ? AND [Status] = 'PENDING'",
                user_id,
            )
            cur.execute(
                "SELECT sc.RoomID, sc.BasePrice FROM dbo.Screenings sc "
                "JOIN dbo.Rooms r ON r.RoomID = sc.RoomID "
                "WHERE sc.ScreeningID = ? AND sc.[Status] = 'SCHEDULED' AND r.[Status] = 'ACTIVE' "
                "AND sc.StartTime > SYSDATETIME()",
                screening_id,
            )
            row = cur.fetchone()
            if not row:
                raise BookingError(404, "Suất chiếu không tồn tại hoặc đã bắt đầu")
            room_id, price = row[0], row[1]

            marks = ",".join("?" * len(seats))
            cur.execute(
                f"SELECT SeatID FROM dbo.Seats WHERE RoomID = ? AND IsActive = 1 AND SeatID IN ({marks})",
                room_id, *seats,
            )
            if {r[0] for r in cur.fetchall()} != set(seats):
                raise BookingError(400, "Có ghế không thuộc phòng chiếu của suất này")

            cur.execute(
                "INSERT INTO dbo.Bookings (UserID, TotalAmount, [Status], ExpiresAt) "
                "OUTPUT INSERTED.BookingID VALUES (?, ?, 'PENDING', DATEADD(MINUTE, ?, SYSDATETIME()))",
                user_id, price * len(seats), HOLD_MINUTES,
            )
            booking_id = int(cur.fetchone()[0])
            for seat_id in seats:
                cur.execute(
                    "INSERT INTO dbo.Tickets (BookingID, ScreeningID, SeatID, Price, [Status]) "
                    "VALUES (?, ?, ?, ?, 'HELD')",
                    booking_id, screening_id, seat_id, price,
                )
    except BookingError:
        raise
    except Exception as exc:
        if _is_unique_violation(exc):
            raise BookingError(409, "Một hoặc nhiều ghế vừa được người khác chọn. Vui lòng chọn ghế khác.")
        raise
    return get_booking(user_id, booking_id)  # type: ignore[return-value]


def pay_booking(user_id: int, booking_id: int) -> dict[str, Any]:
    """Thanh toán GIẢ LẬP: xác nhận đơn và ghi một dòng Payments."""
    expired = False
    with db.transaction() as cur:
        cur.execute(
            "SELECT [Status], TotalAmount, CASE WHEN ExpiresAt > SYSDATETIME() THEN 1 ELSE 0 END "
            "FROM dbo.Bookings WITH (UPDLOCK, ROWLOCK) WHERE BookingID = ? AND UserID = ?",
            booking_id, user_id,
        )
        row = cur.fetchone()
        if not row:
            raise BookingError(404, "Không tìm thấy đơn đặt vé")
        status, total, alive = row[0], row[1], bool(row[2])
        if status == "CONFIRMED":
            pass  # bấm lại sau khi đã thanh toán: coi như thành công, không ghi thêm
        elif status != "PENDING":
            raise BookingError(409, "Đơn này không còn ở trạng thái chờ thanh toán")
        elif not alive:
            cur.execute("UPDATE dbo.Tickets SET [Status] = 'CANCELLED' WHERE BookingID = ? AND [Status] = 'HELD'", booking_id)
            cur.execute("UPDATE dbo.Bookings SET [Status] = 'EXPIRED' WHERE BookingID = ?", booking_id)
            expired = True
        else:
            cur.execute("UPDATE dbo.Tickets SET [Status] = 'SOLD' WHERE BookingID = ? AND [Status] = 'HELD'", booking_id)
            cur.execute("UPDATE dbo.Bookings SET [Status] = 'CONFIRMED', ExpiresAt = NULL WHERE BookingID = ?", booking_id)
            cur.execute(
                "INSERT INTO dbo.Payments (BookingID, Amount, PaymentMethod, PaymentStatus, TransactionCode, PaidAt) "
                "VALUES (?, ?, 'DEMO', 'SUCCESS', ?, SYSDATETIME())",
                booking_id, total, "DEMO-" + uuid.uuid4().hex[:12].upper(),
            )
    if expired:
        raise BookingError(409, "Đơn đã hết hạn giữ chỗ. Vui lòng chọn ghế lại.")
    return get_booking(user_id, booking_id)  # type: ignore[return-value]


def cancel_booking(user_id: int, booking_id: int) -> None:
    with db.transaction() as cur:
        cur.execute(
            "SELECT [Status] FROM dbo.Bookings WITH (UPDLOCK, ROWLOCK) WHERE BookingID = ? AND UserID = ?",
            booking_id, user_id,
        )
        row = cur.fetchone()
        if not row:
            raise BookingError(404, "Không tìm thấy đơn đặt vé")
        if row[0] == "CONFIRMED":
            raise BookingError(409, "Đơn đã thanh toán chưa thể hủy trực tuyến. Vui lòng liên hệ rạp.")
        if row[0] != "PENDING":
            raise BookingError(409, "Đơn này không ở trạng thái có thể hủy")
        cur.execute("UPDATE dbo.Tickets SET [Status] = 'CANCELLED' WHERE BookingID = ? AND [Status] = 'HELD'", booking_id)
        cur.execute("UPDATE dbo.Bookings SET [Status] = 'CANCELLED', ExpiresAt = NULL WHERE BookingID = ?", booking_id)


# ------------------------------------------------------------------ admin
def create_screening(admin_id: int, movie_id: int, room_name: str, start: datetime, price: int) -> dict[str, Any]:
    start = start.replace(tzinfo=None, second=0, microsecond=0)
    if start <= datetime.now():
        raise BookingError(400, "Giờ chiếu phải ở tương lai")
    try:
        with db.transaction() as cur:
            cur.execute("SELECT DurationMinutes, [Status] FROM dbo.Movies WHERE MovieID = ?", movie_id)
            movie = cur.fetchone()
            if not movie:
                raise BookingError(404, "Không tìm thấy phim")
            if movie[1] == "ENDED":
                raise BookingError(409, "Phim đã ngừng chiếu, không thể tạo suất mới")
            cur.execute("SELECT RoomID, [Status] FROM dbo.Rooms WHERE RoomName = ?", room_name)
            room = cur.fetchone()
            if not room:
                raise BookingError(404, f"Không có phòng {room_name}")
            if room[1] != "ACTIVE":
                raise BookingError(409, f"Phòng {room_name} đang không hoạt động (bảo trì/đóng)")
            end = start + timedelta(minutes=int(movie[0]))
            # Kiểm tra trùng lịch có khóa phạm vi (trigger trong CSDL là lớp chặn cuối cùng).
            cur.execute(
                "SELECT TOP (1) m.Title, s.StartTime, s.EndTime FROM dbo.Screenings s WITH (UPDLOCK, HOLDLOCK) "
                "JOIN dbo.Movies m ON m.MovieID = s.MovieID "
                "WHERE s.RoomID = ? AND s.[Status] <> 'CANCELLED' AND s.StartTime < ? AND ? < s.EndTime",
                room[0], end, start,
            )
            clash = cur.fetchone()
            if clash:
                raise BookingError(
                    409,
                    f"Phòng {room_name} đã có suất “{clash[0]}” từ {clash[1]:%H:%M} đến {clash[2]:%H:%M} "
                    f"ngày {clash[1]:%d/%m}.",
                )
            # Bảng Screenings có trigger nên phải dùng OUTPUT ... INTO (OUTPUT trần bị SQL Server từ chối).
            cur.execute(
                "SET NOCOUNT ON; DECLARE @new TABLE (ScreeningID INT); "
                "INSERT INTO dbo.Screenings (MovieID, RoomID, StartTime, EndTime, BasePrice, [Status], CreatedBy) "
                "OUTPUT INSERTED.ScreeningID INTO @new VALUES (?, ?, ?, ?, ?, 'SCHEDULED', ?); "
                "SELECT ScreeningID FROM @new;",
                movie_id, room[0], start, end, price, admin_id,
            )
            screening_id = int(cur.fetchone()[0])
    except BookingError:
        raise
    except Exception as exc:
        if _is_unique_violation(exc) or "đã có suất" in str(exc):
            raise BookingError(409, "Phòng chiếu đã có suất khác trong khoảng thời gian này")
        raise
    rows = db.fetch_all(
        "SELECT ScreeningID, Title, RoomName, StartTime, EndTime, BasePrice, TotalSeats, AvailableSeats "
        "FROM dbo.vw_ScreeningAvailability WHERE ScreeningID = ?", (screening_id,))
    return rows[0]
