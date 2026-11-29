"""Định dạng số/ngày/giờ và nhãn tiếng Việt (không phụ thuộc DB)."""
from __future__ import annotations

from datetime import datetime
from typing import Iterable

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]

ROOM_TYPE = {"STANDARD": "phòng thường", "VIP": "phòng VIP", "IMAX": "phòng IMAX"}
ROOM_STATUS = {"ACTIVE": "đang hoạt động", "MAINTENANCE": "đang bảo trì", "CLOSED": "tạm đóng"}
BOOKING_STATUS = {
    "PENDING": "đang giữ chỗ, chờ thanh toán",
    "CONFIRMED": "đã xác nhận",
    "CANCELLED": "đã hủy",
    "EXPIRED": "đã hết hạn giữ chỗ",
}
PAYMENT_STATUS = {
    "PENDING": "chờ thanh toán",
    "SUCCESS": "đã thanh toán",
    "FAILED": "thanh toán thất bại",
    "REFUNDED": "đã hoàn tiền",
}
MOVIE_STATUS = {"NOW_SHOWING": "đang chiếu", "COMING_SOON": "sắp chiếu", "ENDED": "đã ngừng chiếu"}


def fmt_money(value) -> str:
    n = int(round(float(value)))
    return f"{n:,}".replace(",", ".") + "đ"


def fmt_day(dt: datetime) -> str:
    return f"{WEEKDAYS[dt.weekday()]} {dt.day:02d}/{dt.month:02d}"


def fmt_hm(dt: datetime) -> str:
    return f"{dt.hour:02d}:{dt.minute:02d}"


def compress_numbers(nums: Iterable[int]) -> str:
    """[1,2,3,5,7,8] -> '1-3, 5, 7-8'."""
    ordered = sorted(set(nums))
    if not ordered:
        return ""
    runs: list[list[int]] = [[ordered[0], ordered[0]]]
    for n in ordered[1:]:
        if n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def seats_phrase(available: int, total: int) -> str:
    if available <= 0:
        return "hết vé"
    if available <= 10:
        return f"sắp hết (còn {available}/{total} ghế)"
    return f"còn {available}/{total} ghế"


def room_type(code: str) -> str:
    return ROOM_TYPE.get(code, code)
