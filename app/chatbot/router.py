"""Bộ định tuyến theo luật (rule-based) cho các câu hỏi thường gặp.

Lý do tồn tại: model local 4B-8B dễ chọn sai tool hoặc bịa số. Với những câu có cấu trúc rõ
("còn ghế không", "suất chiếu", "phòng P05"...) ta lấy số liệu thẳng từ SQL và trả lời bằng mẫu
câu cố định: nhanh, đúng, không tốn VRAM. Câu nào không chắc chắn thì trả về None để chuyển
sang LLM (kèm RAG và tool).
"""
from __future__ import annotations

import re
from datetime import date
from typing import Any

from . import formatting as fm
from . import textutil as tu
from . import tools

GREETINGS = {"xin chao", "chao", "chao ban", "hello", "hi", "alo", "chao ad", "chao shop"}
GREETING_REPLY = (
    "Xin chào! Mình có thể giúp bạn xem phim đang chiếu, suất chiếu, số ghế còn trống, thông tin "
    "phòng chiếu và các đơn đặt vé của bạn. Bạn muốn hỏi gì ạ?"
)

BOOKING_KW = ("don cua toi", "ve cua toi", "don dat ve", "lich su dat", "ve da dat", "don hang cua toi",
              "booking cua toi", "toi da dat", "ve toi da mua", "ve toi da dat")
AVAIL_KW = ("con ghe", "con ve", "het ve", "het cho", "ghe trong", "cho trong", "con cho",
            "bao nhieu ghe", "bao nhieu ve", "con bao nhieu")
SHOWTIME_KW = ("suat chieu", "lich chieu", "gio chieu", "chieu luc", "may gio", "chieu khi nao",
               "suat nao", "co suat")
NOW_KW = ("dang chieu", "co phim nao", "co phim gi", "phim gi", "phim nao", "phim moi", "lich phim",
          "danh sach phim")
SOON_KW = ("sap chieu", "sap ra mat")
ROOM_KW = ("phong chieu", "bao nhieu phong", "phong imax", "phong vip", "phong thuong")
# Câu hỏi về chính sách hoặc xin gợi ý/nội dung phim cần RAG + LLM
POLICY_HINT = ("hoan tien", "huy ve", "doi ve", "chinh sach", "quy dinh", "do an", "thuc uong",
               "tre em", "giu cho", "het han", "khuyen mai", "uu dai", "lien he", "dia chi",
               "gio mo cua", "do tuoi", "phan loai")
RECO_HINT = ("hay nhat", "hay khong", "goi y", "de xuat", "nen xem", "phu hop", "noi dung", "ve gi",
             "review", "dien vien", "dao dien", "danh gia", "cho be", "gia dinh")

_SCREENING_ID_RE = re.compile(r"\b(?:ma suat|suat so|suat id|screening)\s*#?(\d{1,6})\b")
_ROOM_RE = re.compile(r"\b(?:phong\s*(?:so\s*)?|p\s?)0?(\d{1,2})\b")

FOOTER = ("Số ghế có thể thay đổi khi có khách đặt. Bạn chọn suất và ghế trên trang web để đặt vé nhé.")


def try_route(message: str, user_id: int | None = None, today: date | None = None) -> str | None:
    """Trả về câu trả lời hoàn chỉnh, hoặc None nếu nên chuyển cho LLM."""
    today = today or date.today()
    q = tu.normalize(message)
    if not q:
        return None
    padded = f" {q} "

    def has(*keywords: str) -> bool:
        return any(f" {k} " in padded for k in keywords)

    if q in GREETINGS:
        return GREETING_REPLY
    if has(*BOOKING_KW):
        return _my_bookings(user_id)
    if has(*POLICY_HINT) or has(*RECO_HINT):
        return None

    m = _SCREENING_ID_RE.search(q)
    if m:
        return _seats_of_screening(int(m.group(1)))

    room_match = _ROOM_RE.search(q)
    asks_avail, asks_showtime = has(*AVAIL_KW), has(*SHOWTIME_KW)
    if asks_avail or asks_showtime:
        return _screenings(message, q, today, asks_avail, room_match)
    if has(*ROOM_KW) or room_match:
        return _room(room_match)
    if has(*SOON_KW):
        return _movie_list(q, "COMING_SOON")
    if has(*NOW_KW):
        return _movie_list(q, "NOW_SHOWING")
    return None


# ------------------------------------------------------------ từng loại câu hỏi
def _screening_line(r: dict[str, Any], with_title: bool = False, with_date: bool = True) -> str:
    when = f"{fm.fmt_day(r['StartTime'])} {fm.fmt_hm(r['StartTime'])}" if with_date else fm.fmt_hm(r["StartTime"])
    parts = [when, f"{r['RoomName']} ({fm.room_type(r['RoomType'])})",
             f"giá cơ bản {fm.fmt_money(r['BasePrice'])}", fm.seats_phrase(int(r["AvailableSeats"]), int(r["TotalSeats"]))]
    if with_title:
        parts.insert(0, r["Title"])
    return "• " + " – ".join(parts)


def _screenings(message: str, q: str, today: date, asks_avail: bool, room_match) -> str:
    day = tu.parse_date(message, today)
    window = tu.parse_time_window(message)
    movies = tu.find_movies(message, tools.list_movies())

    if len(movies) > 1:
        names = " hoặc ".join(f"“{m['Title']}”" for m in movies)
        return f"Bạn muốn hỏi phim nào: {names}?"

    if not movies:
        if room_match:
            return _room(room_match)
        if asks_avail:
            titles = [m["Title"] for m in tools.list_movies() if m["Status"] == "NOW_SHOWING"][:8]
            hint = ("Các phim đang chiếu: " + ", ".join(titles) + ".") if titles else ""
            return f"Bạn muốn hỏi số ghế của phim nào ạ? {hint}".strip()
        rows = tools.query_screenings(None, day, *(window or (None, None)), limit=10)
        if day and day < today:
            return "Ngày bạn hỏi đã qua. Bạn thử chọn một ngày từ hôm nay trở đi nhé."
        if not rows:
            return "Hiện chưa có suất chiếu nào phù hợp với yêu cầu của bạn."
        when = f" ngày {day.day:02d}/{day.month:02d}" if day else " sắp tới"
        lines = [_screening_line(r, with_title=True) for r in rows]
        return f"Các suất chiếu{when}:\n" + "\n".join(lines) + "\n\n" + FOOTER

    movie = movies[0]
    title = movie["Title"]
    if movie.get("Status") == "ENDED":
        return f"Phim “{title}” đã ngừng chiếu."
    if day and day < today:
        return "Ngày bạn hỏi đã qua. Bạn thử chọn một ngày từ hôm nay trở đi nhé."

    rows = tools.query_screenings(movie["MovieID"], day, *(window or (None, None)), limit=12)
    note = ""
    if not rows and window:
        rows = tools.query_screenings(movie["MovieID"], day, limit=12)
        note = "Không có suất đúng khung giờ bạn hỏi. Các suất khác:\n" if rows else ""
    if not rows:
        if movie.get("Status") == "COMING_SOON":
            return f"Phim “{title}” là phim sắp chiếu, rạp chưa mở bán suất chiếu."
        when = f" vào ngày {day.day:02d}/{day.month:02d}" if day else " trong 7 ngày tới"
        return f"Phim “{title}” hiện không có suất chiếu nào{when}."

    when = f" ngày {day.day:02d}/{day.month:02d}" if day else " sắp tới"
    if len(rows) == 1 and asks_avail:
        r = rows[0]
        return f"Phim “{title}”:\n{note}{_screening_line(r)}\n\n{FOOTER}"
    lines = [_screening_line(r, with_date=day is None or bool(note)) for r in rows]
    head = f"Các suất chiếu{when} của phim “{title}”:\n"
    return head + note + "\n".join(lines) + "\n\n" + FOOTER


def _seats_of_screening(screening_id: int) -> str:
    data = tools.get_available_seats(screening_id)
    if "error" in data:
        return f"Mình không tìm thấy suất chiếu mã {screening_id}."
    s = data["screening"]
    head = f"Suất {screening_id} – “{s['Title']}”, {fm.fmt_day(s['StartTime'])} {fm.fmt_hm(s['StartTime'])}, {s['RoomName']}"
    if data["available"] <= 0:
        return f"{head}: đã hết vé."
    kinds = ", ".join(f"{n} ghế {'VIP' if k == 'VIP' else 'thường'}" for k, n in sorted(data["by_type"].items()))
    text = f"{head}: còn {data['available']}/{s['TotalSeats']} ghế ({kinds})."
    if data.get("free_by_row"):
        text += "\nGhế còn trống: " + "; ".join(f"hàng {r}: {nums}" for r, nums in data["free_by_row"].items()) + "."
    return text + "\n\n" + FOOTER


def _room(room_match) -> str:
    if not room_match:
        data = tools.get_room_info(None)
        rooms = data["rooms"]
        by_type: dict[str, int] = {}
        for r in rooms:
            by_type[r["RoomType"]] = by_type.get(r["RoomType"], 0) + 1
        kinds = ", ".join(f"{n} {fm.room_type(k)}" for k, n in sorted(by_type.items()))
        text = f"Rạp có {data['total']} phòng chiếu ({kinds})."
        off = [f"{r['RoomName']} ({fm.ROOM_STATUS.get(r['Status'], r['Status'])})" for r in rooms if r["Status"] != "ACTIVE"]
        return text + (" Phòng không hoạt động: " + ", ".join(off) + "." if off else " Tất cả đang hoạt động.")

    data = tools.get_room_info(f"P{int(room_match.group(1)):02d}")
    if "error" in data:
        return data["error"]
    r = data["room"]
    text = (f"Phòng {r['RoomName']} là {fm.room_type(r['RoomType'])}, {fm.ROOM_STATUS.get(r['Status'], r['Status'])}, "
            f"có {r['ActiveSeats']} ghế (trong đó {r['VipSeats']} ghế VIP).")
    if r["Status"] != "ACTIVE":
        return text + " Hiện phòng này chưa nhận suất chiếu."
    if data["upcoming"]:
        lines = [f"• {fm.fmt_day(u['StartTime'])} {fm.fmt_hm(u['StartTime'])} – {u['Title']} – "
                 f"{fm.seats_phrase(int(u['AvailableSeats']), int(u['TotalSeats']))}" for u in data["upcoming"]]
        text += "\nCác suất sắp tới:\n" + "\n".join(lines)
    return text


def _movie_list(q: str, status: str) -> str:
    padded = f" {q} "
    genre = next((g for g in tools.list_genres() if f" {tu.normalize(g)} " in padded), None)
    movies = tools.get_movies(status, genre)
    label = fm.MOVIE_STATUS[status]
    if not movies:
        extra = f" thể loại {genre}" if genre else ""
        return f"Hiện chưa có phim{extra} {label}."
    lines = []
    for m in movies:
        extra = f", ra mắt {m['ReleaseDate']:%d/%m}" if status == "COMING_SOON" and m.get("ReleaseDate") else ""
        lines.append(f"• {m['Title']} – {m['Genres'] or 'chưa rõ thể loại'} – {m['DurationMinutes']} phút – {m['AgeRating'] or '?'}{extra}")
    head = f"Phim {label}" + (f" thể loại {genre}" if genre else "") + ":\n"
    return head + "\n".join(lines)


def _my_bookings(user_id: int | None) -> str:
    data = tools.get_my_bookings(user_id)
    if "error" in data:
        return "Bạn cần đăng nhập để xem đơn đặt vé của mình."
    rows = data["bookings"]
    if not rows:
        return "Bạn chưa có đơn đặt vé nào."
    lines = []
    for b in rows:
        status = fm.BOOKING_STATUS.get(b["BookingStatus"], b["BookingStatus"])
        pay = fm.PAYMENT_STATUS.get(b["PaymentStatus"] or "", "")
        extra = f", {pay}" if pay else ""
        hold = ""
        if b["BookingStatus"] == "PENDING":
            left = b.get("SecondsLeft")
            if left is not None and left <= 0:
                status, hold = fm.BOOKING_STATUS["EXPIRED"], ""
            elif b.get("ExpiresAt"):
                hold = f" (giữ chỗ đến {fm.fmt_hm(b['ExpiresAt'])})"
        lines.append(f"• Đơn #{b['BookingID']} – “{b['Title']}” – {fm.fmt_day(b['StartTime'])} {fm.fmt_hm(b['StartTime'])} – "
                     f"{b['RoomName']} – ghế {b['Seats']} – {fm.fmt_money(b['TotalAmount'])} – {status}{extra}{hold}")
    return "Các đơn gần đây của bạn:\n" + "\n".join(lines)
