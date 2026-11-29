"""Đăng nhập: băm mật khẩu PBKDF2-SHA256 và cookie phiên ký HMAC (chỉ dùng thư viện chuẩn).

- Mật khẩu không bao giờ lưu dạng thô: "pbkdf2_sha256$<số vòng>$<salt>$<hash>".
- Cookie phiên chứa {uid, exp} và chữ ký HMAC-SHA256 bằng khóa bí mật của server;
  sửa nội dung hoặc hết hạn thì bị từ chối. Quyền (ADMIN/CUSTOMER) luôn đọc lại từ CSDL.
"""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

PBKDF2_ITERATIONS = 600_000
SESSION_SECONDS = 8 * 3600
_PREFIX = "pbkdf2_sha256"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


# ------------------------------------------------------------------ mật khẩu
def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"{_PREFIX}${iterations}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str | None) -> bool:
    try:
        prefix, iters_text, salt_text, hash_text = (stored or "").split("$")
        iterations = int(iters_text)
        salt, expected = _unb64(salt_text), _unb64(hash_text)
    except (ValueError, TypeError):
        return False
    if prefix != _PREFIX or not 1_000 <= iterations <= 5_000_000:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(digest, expected)


@functools.lru_cache(maxsize=1)
def dummy_hash() -> str:
    """Hash giả để tốn cùng thời gian khi tên đăng nhập không tồn tại (chống dò tài khoản)."""
    return hash_password("khong-ai-dung-mat-khau-nay")


# ------------------------------------------------------------------ phiên
def load_secret(configured: str, key_file: Path) -> bytes:
    """Khóa ký phiên: lấy từ SECRET_KEY, nếu trống thì tạo và lưu ở data/secret_key."""
    if configured:
        return configured.encode("utf-8")
    try:
        text = key_file.read_text(encoding="utf-8").strip()
        if len(text) >= 32:
            return text.encode("utf-8")
    except OSError:
        pass
    key_file.parent.mkdir(parents=True, exist_ok=True)
    text = secrets.token_hex(32)
    key_file.write_text(text, encoding="utf-8")
    try:
        os.chmod(key_file, 0o600)
    except OSError:
        pass
    return text.encode("utf-8")


def _sign(body: str, secret: bytes) -> str:
    return _b64(hmac.new(secret, body.encode("ascii"), hashlib.sha256).digest())


def make_token(user_id: int, secret: bytes, ttl: int = SESSION_SECONDS, now: float | None = None) -> str:
    payload = json.dumps({"uid": int(user_id), "exp": int((now or time.time()) + ttl)}, separators=(",", ":"))
    body = _b64(payload.encode("utf-8"))
    return f"{body}.{_sign(body, secret)}"


def read_token(token: str | None, secret: bytes, now: float | None = None) -> int | None:
    """Trả về user_id nếu token hợp lệ và chưa hết hạn, ngược lại None."""
    try:
        body, signature = (token or "").split(".")
        if not hmac.compare_digest(signature, _sign(body, secret)):
            return None
        data = json.loads(_unb64(body))
        if int(data["exp"]) < (now or time.time()):
            return None
        return int(data["uid"])
    except (ValueError, KeyError, TypeError):
        return None


# ------------------------------------------------------ chặn dò mật khẩu
class LoginLimiter:
    """Khóa tạm một (tên đăng nhập, IP) sau nhiều lần sai liên tiếp."""

    def __init__(self, max_failures: int = 5, window_seconds: int = 300) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._fails: dict[tuple[str, str], list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key, now: float) -> list[float]:
        recent = [t for t in self._fails.get(key, []) if now - t < self.window]
        if recent:
            self._fails[key] = recent
        else:
            self._fails.pop(key, None)
        return recent

    def blocked(self, key, now: float | None = None) -> bool:
        with self._lock:
            return len(self._recent(key, now or time.time())) >= self.max_failures

    def fail(self, key, now: float | None = None) -> None:
        with self._lock:
            now = now or time.time()
            self._recent(key, now)
            self._fails.setdefault(key, []).append(now)

    def reset(self, key) -> None:
        with self._lock:
            self._fails.pop(key, None)
