"""Xử lý văn bản tiếng Việt cho chatbot: bỏ dấu, tách ngày/giờ, khớp tên phim.

Toàn bộ là hàm thuần (không đụng DB) nên test được độc lập.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date, timedelta
from difflib import SequenceMatcher
from typing import Any, Iterable


# ---------------------------------------------------------------- chuẩn hóa chữ
def strip_accents(text: str) -> str:
    text = text.replace("đ", "d").replace("Đ", "D")
    text = unicodedata.normalize("NFD", text)
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def fold(text: str) -> str:
    """Bỏ dấu + chữ thường, giữ nguyên dấu câu (dùng khi cần đọc '19:30', '25/10')."""
    return strip_accents(text).lower()


def normalize(text: str) -> str:
    """Bỏ dấu + chữ thường + chỉ giữ chữ/số, ngăn cách bằng một dấu cách."""
    return re.sub(r"[^a-z0-9]+", " ", fold(text)).strip()


# ---------------------------------------------------------------------- ngày
_WEEKDAY = {"hai": 0, "ba": 1, "tu": 2, "nam": 3, "sau": 4, "bay": 5,
            "2": 0, "3": 1, "4": 2, "5": 3, "6": 4, "7": 5}


def _safe_date(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        if year is None:
            d = date(today.year, month, day)
            return d if d >= today else date(today.year + 1, month, day)
        year = year + 2000 if year < 100 else year
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str, today: date | None = None) -> date | None:
    """Tìm ngày được nhắc tới: '25/10', 'ngày 3 tháng 11', 'ngày mai', 'thứ 7', 'chủ nhật'..."""
    today = today or date.today()
    f = fold(text)
    q = normalize(text)

    m = re.search(r"(?<!\d)(\d{1,2})\s*[/\-]\s*(\d{1,2})(?:\s*[/\-]\s*(\d{2,4}))?(?!\d)", f)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)),
                       int(m.group(3)) if m.group(3) else None, today)
        if d:
            return d

    m = re.search(r"\bngay (\d{1,2}) thang (\d{1,2})\b", q)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)), None, today)
        if d:
            return d

    m = re.search(r"\bngay (\d{1,2})\b", q)
    if m:
        day = int(m.group(1))
        for add_month in (0, 1):
            month = today.month + add_month
            year = today.year + (month - 1) // 12
            month = (month - 1) % 12 + 1
            d = _safe_date(day, month, year, today)
            if d and d >= today:
                return d

    if re.search(r"\b(ngay mot|ngay kia)\b", q):
        return today + timedelta(days=2)
    if re.search(r"\b(ngay mai|mai)\b", q):
        return today + timedelta(days=1)
    if re.search(r"\b(hom nay|toi nay|chieu nay|sang nay|trua nay)\b", q):
        return today

    m = re.search(r"\bthu (hai|ba|tu|nam|sau|bay|[2-7])\b", q)
    target = _WEEKDAY[m.group(1)] if m else (6 if re.search(r"\bchu nhat\b", q) else None)
    if target is not None:
        return today + timedelta(days=(target - today.weekday()) % 7)
    return None


# ----------------------------------------------------------------------- giờ
_PART_WINDOWS = {"sang": (6 * 60, 12 * 60), "trua": (11 * 60, 14 * 60),
                 "chieu": (12 * 60, 18 * 60), "toi": (18 * 60, 24 * 60)}
_ACCENTED_PART = {"sáng": "sang", "trưa": "trua", "chiều": "chieu", "tối": "toi"}


def _part_of_day(text: str) -> str | None:
    low = unicodedata.normalize("NFC", text.lower())
    m = re.search(r"\b(sáng|trưa|chiều|tối)\b", low)
    if m:
        return _ACCENTED_PART[m.group(1)]
    f = fold(text)
    # Không dấu: 'toi' trùng với đại từ 'tôi' nên chỉ nhận trong cụm rõ nghĩa.
    m = re.search(r"\b(sang|trua|chieu)\b", f)
    if m:
        return m.group(1)
    if re.search(r"\btoi nay\b", f) or re.search(r"\d\s*(?:h|gio)\s*toi\b", f):
        return "toi"
    return None


def parse_time_window(text: str) -> tuple[int, int] | None:
    """Trả về (phút bắt đầu, phút kết thúc) tính từ 00:00, hoặc None nếu không nhắc tới giờ."""
    f = fold(text)
    part = _part_of_day(text)
    m = re.search(r"(?<!\d)(\d{1,2})\s*(?:h(?![a-z])|:|gio(?![a-z]))\s*(\d{2})?(?!\d)", f)
    if m:
        hour, minute = int(m.group(1)), int(m.group(2) or 0)
        if hour <= 23 and minute <= 59:
            if hour < 12 and part in ("chieu", "toi"):
                hour += 12
            start = hour * 60 + minute
            return max(0, start - 30), min(24 * 60 - 1, start + 30)
    if part:
        lo, hi = _PART_WINDOWS[part]
        return lo, min(hi, 24 * 60 - 1)
    return None


# ---------------------------------------------------------------- khớp tên phim
_STOP = frozenset(
    "phim cua va la the co khong con ve suat chieu cho toi minh em anh chi may gio nao nay "
    "do dang xem muon hay thi o tai luc ngay mai hom bao nhieu ghe trong gi nhe a voi cac "
    "mot nhung cuoi tuan phong so hoi xin vui long ban oi".split()
)


def _window_ratio(title_norm: str, query_tokens: list[str]) -> float:
    n = len(title_norm.split())
    best = 0.0
    for i in range(0, max(1, len(query_tokens) - n + 1)):
        window = " ".join(query_tokens[i:i + n])
        if window:
            best = max(best, SequenceMatcher(None, title_norm, window).ratio())
    return best


def find_movies(text: str, movies: Iterable[dict[str, Any]], threshold: float = 0.75) -> list[dict[str, Any]]:
    """Tìm các phim được nhắc trong câu hỏi (chịu được thiếu dấu, gõ tắt, sai chính tả nhẹ).

    movies: danh sách dict có khóa 'Title'. Trả về danh sách rỗng nếu không chắc chắn.
    """
    q = normalize(text)
    if not q:
        return []
    qtokens = q.split()
    qset = set(qtokens)
    padded = f" {q} "

    substring_hits: list[tuple[int, dict[str, Any]]] = []
    scored: list[tuple[float, dict[str, Any]]] = []
    for movie in movies:
        title = normalize(movie["Title"])
        if not title:
            continue
        if f" {title} " in padded:
            substring_hits.append((len(title), movie))
            continue
        key_tokens = [t for t in title.split() if t not in _STOP]
        score = 0.0
        if key_tokens:
            common = [t for t in key_tokens if t in qset]
            coverage = len(common) / len(key_tokens)
            if (len(common) >= 2 and coverage >= 0.66) or (len(key_tokens) == 1 and common):
                score = 0.6 + 0.4 * coverage
        if len(title) >= 5:
            ratio = _window_ratio(title, qtokens)
            if ratio >= 0.82:
                score = max(score, ratio)
        if score >= threshold:
            scored.append((score, movie))

    if substring_hits:
        longest = max(length for length, _ in substring_hits)
        return [m for length, m in substring_hits if length == longest]
    if not scored:
        return []
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0][0]
    return [m for s, m in scored if s >= best - 0.05][:3]
