"""Các "tool" mà chatbot dùng để lấy dữ liệu thật từ SQL Server.

Nguyên tắc:
- Chỉ SELECT, mọi tham số đi qua dấu ? (không ghép chuỗi từ dữ liệu người dùng).
- LLM chỉ được gọi các hàm cố định bên dưới, không tự viết SQL.
- get_my_bookings lấy user_id từ phiên đăng nhập, không bao giờ từ LLM.
"""
from __future__ import annotations

import logging
import re
import time as _time
from collections import Counter
from datetime import date, datetime, timedelta, time as dtime
from typing import Any, Callable

from .. import db
from . import textutil as tu

log = logging.getLogger(__name__)

# ------------------------------------------------------------------ cache nhỏ
_cache: dict[str, tuple[float, Any]] = {}


def _cached(key: str, ttl: float, fn: Callable[[], Any]) -> Any:
    hit = _cache.get(key)
    if hit and _time.monotonic() - hit[0] < ttl:
        return hit[1]
    value = fn()
    _cache[key] = (_time.monotonic(), value)
    return value


def clear_cache() -> None:
    _cache.clear()


def list_movies() -> list[dict[str, Any]]:
    """Danh sách (MovieID, Title, Status) của mọi phim - dùng để khớp tên phim."""
    return _cached("movies", 60, lambda: db.fetch_all(
        "SELECT MovieID, Title, [Status] FROM dbo.Movies ORDER BY Title"))


def list_genres() -> list[str]:
    rows = _cached("genres", 300, lambda: db.fetch_all(
        "SELECT GenreName FROM dbo.Genres ORDER BY GenreName"))
    return [r["GenreName"] for r in rows]


def find_movie(name: str | None) -> tuple[dict[str, Any] | None, list[str]]:
    """Tìm phim theo tên gần đúng. Trả về (phim hoặc None, danh sách tên gợi ý)."""
    if not name:
        return None, []
    movies = list_movies()
    hits = tu.find_movies(name, movies)
    if len(hits) == 1:
        return hits[0], []
    suggestions = [m["Title"] for m in (hits or [m for m in movies if m["Status"] == "NOW_SHOWING"])][:6]
    return None, suggestions


# ------------------------------------------------------------------- phim
def get_movies(status: str = "NOW_SHOWING", genre: str | None = None) -> list[dict[str, Any]]:
    if status not in ("NOW_SHOWING", "COMING_SOON"):
        status = "NOW_SHOWING"
    rows = db.fetch_all(
        """
        SELECT m.MovieID, m.Title, m.DurationMinutes, m.AgeRating, m.[Language], m.[Status], m.ReleaseDate,
               (SELECT STRING_AGG(g.GenreName, N', ')
                  FROM dbo.MovieGenres mg JOIN dbo.Genres g ON g.GenreID = mg.GenreID
                 WHERE mg.MovieID = m.MovieID) AS Genres
        FROM dbo.Movies m
        WHERE m.[Status] = ?
        ORDER BY m.Title
        """,
        (status,),
    )
    if genre:
        wanted = f" {tu.normalize(genre)} "
        rows = [r for r in rows if wanted in f" {tu.normalize(r['Genres'] or '')} "]
    return rows


# -------------------------------------------------------------- suất chiếu
def query_screenings(movie_id: int | None = None, day: date | None = None,
                     start_min: int | None = None, end_min: int | None = None,
                     limit: int = 10, days: int = 7,
                     room_name: str | None = None) -> list[dict[str, Any]]:
    """Các suất sắp chiếu (đã loại phòng bảo trì và suất đã hủy), theo thứ tự thời gian.

    Không truyền day thì lấy các suất trong `days` ngày tới."""
    now = datetime.now()
    if day is None:
        lower, upper = now, now + timedelta(days=max(1, min(int(days), 30)))
    else:
        if day < now.date():
            return []
        d0 = datetime.combine(day, dtime.min)
        lower = max(now, d0) if day == now.date() else d0
        upper = d0 + timedelta(days=1)

    sql = [
        f"SELECT TOP ({max(1, min(int(limit), 300))}) ScreeningID, MovieID, Title, RoomName, RoomType, "
        "StartTime, EndTime, BasePrice, TotalSeats, AvailableSeats "
        "FROM dbo.vw_ScreeningAvailability "
        "WHERE [Status] = 'SCHEDULED' AND RoomStatus = 'ACTIVE' AND StartTime >= ? AND StartTime < ?"
    ]
    params: list[Any] = [lower, upper]
    if movie_id is not None:
        sql.append("AND MovieID = ?")
        params.append(int(movie_id))
    if room_name:
        sql.append("AND RoomName = ?")
        params.append(normalize_room_name(room_name))
    if start_min is not None or end_min is not None:
        sql.append("AND (DATEPART(HOUR, StartTime) * 60 + DATEPART(MINUTE, StartTime)) BETWEEN ? AND ?")
        params += [max(0, start_min or 0), min(1439, end_min if end_min is not None else 1439)]
    sql.append("ORDER BY StartTime, RoomName")
    return db.fetch_all(" ".join(sql), params)


def _parse_hhmm(value: str | None) -> int | None:
    m = re.fullmatch(r"\s*(\d{1,2})[:h](\d{2})?\s*", value or "")
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2) or 0)
    return h * 60 + mi if h <= 23 and mi <= 59 else None


def search_screenings(movie: str | None = None, date_str: str | None = None,
                      time_from: str | None = None, time_to: str | None = None) -> dict[str, Any]:
    """Phiên bản dành cho LLM: nhận chuỗi, tự chuẩn hóa tham số."""
    movie_id = None
    if movie:
        found, suggestions = find_movie(movie)
        if not found:
            return {"error": f"Không tìm thấy phim '{movie}'", "phim_goi_y": suggestions}
        movie_id = found["MovieID"]
    day = None
    if date_str:
        try:
            day = date.fromisoformat(date_str)
        except ValueError:
            day = tu.parse_date(date_str)
    rows = query_screenings(movie_id, day, _parse_hhmm(time_from), _parse_hhmm(time_to), limit=10)
    return {"screenings": rows} if rows else {"screenings": [], "note": "Không có suất chiếu phù hợp"}


# -------------------------------------------------------------------- ghế
def get_available_seats(screening_id: int) -> dict[str, Any]:
    info = db.fetch_all(
        "SELECT ScreeningID, Title, RoomName, RoomType, StartTime, EndTime, BasePrice, [Status], "
        "TotalSeats, AvailableSeats FROM dbo.vw_ScreeningAvailability WHERE ScreeningID = ?",
        (int(screening_id),),
    )
    if not info:
        return {"error": "Không tìm thấy suất chiếu"}
    seats = db.fetch_all(
        "SELECT RowLabel, SeatNumber, SeatType, [State] FROM dbo.vw_SeatState WHERE ScreeningID = ?",
        (int(screening_id),),
    )
    free = [s for s in seats if s["State"] == "FREE"]
    result: dict[str, Any] = {
        "screening": info[0],
        "available": len(free),
        "by_type": dict(Counter(s["SeatType"] for s in free)),
    }
    if 0 < len(free) <= 40:  # còn ít thì liệt kê ghế cụ thể
        rows: dict[str, list[int]] = {}
        for s in free:
            rows.setdefault(s["RowLabel"], []).append(s["SeatNumber"])
        from .formatting import compress_numbers
        result["free_by_row"] = {k: compress_numbers(v) for k, v in sorted(rows.items())}
    return result


def get_seat_map(screening_id: int) -> list[dict[str, Any]]:
    """Sơ đồ ghế đầy đủ cho giao diện web."""
    return db.fetch_all(
        "SELECT SeatID, RowLabel, SeatNumber, SeatType, [State] FROM dbo.vw_SeatState "
        "WHERE ScreeningID = ? ORDER BY RowLabel, SeatNumber",
        (int(screening_id),),
    )


# ------------------------------------------------------------------ phòng
def normalize_room_name(name: str) -> str:
    m = re.search(r"(\d{1,2})", name or "")
    return f"P{int(m.group(1)):02d}" if m else (name or "").strip().upper()


def get_room_info(room_name: str | None = None) -> dict[str, Any]:
    if not room_name:
        rooms = db.fetch_all("SELECT RoomName, RoomType, [Status] FROM dbo.Rooms ORDER BY RoomName")
        return {"total": len(rooms), "rooms": rooms}
    name = normalize_room_name(room_name)
    rows = db.fetch_all(
        """
        SELECT r.RoomID, r.RoomName, r.RoomType, r.[Status],
               (SELECT COUNT(*) FROM dbo.Seats s WHERE s.RoomID = r.RoomID AND s.IsActive = 1) AS ActiveSeats,
               (SELECT COUNT(*) FROM dbo.Seats s WHERE s.RoomID = r.RoomID AND s.IsActive = 1
                   AND s.SeatType = 'VIP') AS VipSeats
        FROM dbo.Rooms r WHERE r.RoomName = ?
        """,
        (name,),
    )
    if not rows:
        return {"error": f"Không có phòng {name}. Rạp có các phòng từ P01 đến P15."}
    room = rows[0]
    upcoming = db.fetch_all(
        "SELECT TOP (4) ScreeningID, Title, StartTime, AvailableSeats, TotalSeats "
        "FROM dbo.vw_ScreeningAvailability "
        "WHERE RoomID = ? AND [Status] = 'SCHEDULED' AND StartTime >= ? ORDER BY StartTime",
        (room["RoomID"], datetime.now()),
    )
    return {"room": room, "upcoming": upcoming}


# --------------------------------------------------------------- đơn của tôi
def get_my_bookings(user_id: int | None, limit: int = 5) -> dict[str, Any]:
    if user_id is None:
        return {"error": "Cần đăng nhập để xem đơn đặt vé"}
    rows = db.fetch_all(
        f"SELECT TOP ({max(1, min(int(limit), 20))}) BookingID, BookedAt, TotalAmount, BookingStatus, "
        "ExpiresAt, SecondsLeft, Title, RoomName, StartTime, TicketCount, Seats, PaymentStatus "
        "FROM dbo.vw_BookingDetail WHERE UserID = ? ORDER BY BookedAt DESC, BookingID DESC",
        (int(user_id),),
    )
    return {"bookings": rows}


# ------------------------------------------------- schema tool đưa cho LLM
TOOLS_SPEC: list[dict[str, Any]] = [
    {"type": "function", "function": {
        "name": "get_movies",
        "description": "Danh sách phim đang chiếu hoặc sắp chiếu, có thể lọc theo thể loại.",
        "parameters": {"type": "object", "properties": {
            "status": {"type": "string", "enum": ["NOW_SHOWING", "COMING_SOON"]},
            "genre": {"type": "string", "description": "Tên thể loại, ví dụ: Kinh dị"}}}}},
    {"type": "function", "function": {
        "name": "search_screenings",
        "description": "Tìm suất chiếu sắp tới kèm phòng, giá và số ghế còn trống.",
        "parameters": {"type": "object", "properties": {
            "movie": {"type": "string", "description": "Tên phim"},
            "date": {"type": "string", "description": "Ngày dạng YYYY-MM-DD"},
            "time_from": {"type": "string", "description": "Giờ bắt đầu HH:MM"},
            "time_to": {"type": "string", "description": "Giờ kết thúc HH:MM"}}}}},
    {"type": "function", "function": {
        "name": "get_available_seats",
        "description": "Số ghế còn trống của một suất chiếu theo mã suất (ScreeningID).",
        "parameters": {"type": "object", "properties": {
            "screening_id": {"type": "integer"}}, "required": ["screening_id"]}}},
    {"type": "function", "function": {
        "name": "get_room_info",
        "description": "Thông tin phòng chiếu (loại, trạng thái, số ghế, suất sắp tới). "
                       "Bỏ trống room_name để xem tổng quan 15 phòng.",
        "parameters": {"type": "object", "properties": {
            "room_name": {"type": "string", "description": "Ví dụ: P05"}}}}},
    {"type": "function", "function": {
        "name": "get_my_bookings",
        "description": "Các đơn đặt vé gần đây của chính khách đang đăng nhập.",
        "parameters": {"type": "object", "properties": {}}}},
]


def call_tool(name: str, args: Any, user_id: int | None = None) -> dict[str, Any]:
    """Cổng duy nhất để LLM chạm vào dữ liệu: kiểm tra tham số, bắt lỗi, không để lộ chi tiết lỗi."""
    args = args if isinstance(args, dict) else {}
    try:
        if name == "get_movies":
            return {"movies": get_movies(args.get("status") or "NOW_SHOWING", args.get("genre"))}
        if name == "search_screenings":
            return search_screenings(args.get("movie"), args.get("date"),
                                     args.get("time_from"), args.get("time_to"))
        if name == "get_available_seats":
            return get_available_seats(int(args["screening_id"]))
        if name == "get_room_info":
            return get_room_info(args.get("room_name"))
        if name == "get_my_bookings":
            return get_my_bookings(user_id)
        return {"error": f"Không có công cụ '{name}'"}
    except (KeyError, ValueError, TypeError):
        return {"error": "Tham số không hợp lệ"}
    except Exception:  # lỗi DB, mất kết nối...
        log.exception("Tool %s lỗi", name)
        return {"error": "Không truy vấn được dữ liệu lúc này"}
