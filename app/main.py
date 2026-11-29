"""API FastAPI: đăng nhập, lịch chiếu, sơ đồ ghế, đặt vé, admin tạo suất chiếu, chatbot."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import auth, booking, db
from .chatbot import agent, tools
from .chatbot.rag import kb
from .config import ROOT, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cinema")

SECRET = auth.load_secret(settings.secret_key, Path(ROOT) / "data" / "secret_key")
limiter = auth.LoginLimiter()
COOKIE = "session"


async def _expire_loop() -> None:
    """Mỗi phút giải phóng ghế của các đơn giữ chỗ quá hạn."""
    while True:
        await asyncio.sleep(60)
        try:
            await run_in_threadpool(booking.expire_holds)
        except Exception:
            log.exception("Không dọn được ghế giữ chỗ quá hạn")


@asynccontextmanager
async def lifespan(_: FastAPI):
    if kb.load():
        log.info("Đã nạp chỉ mục RAG: %d đoạn", len(kb.chunks))
    else:
        log.warning("Chưa có chỉ mục RAG. Chạy: python -m scripts.build_index")
    task = asyncio.create_task(_expire_loop())
    yield
    task.cancel()


app = FastAPI(title="Rạp phim - đặt vé và chatbot", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:; frame-ancestors 'none'",
    )
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    return response


@app.exception_handler(booking.BookingError)
async def booking_error_handler(_: Request, exc: booking.BookingError):
    return JSONResponse({"detail": exc.message}, status_code=exc.status)


# ------------------------------------------------------------------ đăng nhập
def current_user(request: Request) -> dict:
    """Đọc cookie phiên, rồi đọc lại người dùng từ CSDL (để quyền/khóa tài khoản có hiệu lực ngay)."""
    user_id = auth.read_token(request.cookies.get(COOKIE), SECRET)
    if user_id is None:
        raise HTTPException(401, "Chưa đăng nhập hoặc phiên đã hết hạn")
    rows = db.fetch_all(
        "SELECT UserID, Username, FullName, [Role] FROM dbo.Users WHERE UserID = ? AND IsActive = 1",
        (user_id,),
    )
    if not rows:
        raise HTTPException(401, "Tài khoản không còn hoạt động")
    return rows[0]


def require_customer(user: dict = Depends(current_user)) -> dict:
    if user["Role"] != "CUSTOMER":
        raise HTTPException(403, "Chỉ tài khoản khách hàng mới đặt vé được")
    return user


def require_admin(user: dict = Depends(current_user)) -> dict:
    if user["Role"] != "ADMIN":
        raise HTTPException(403, "Chỉ quản trị viên mới thực hiện được")
    return user


def public_user(user: dict) -> dict:
    return {"user_id": user["UserID"], "username": user["Username"],
            "full_name": user["FullName"], "role": user["Role"]}


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    password: str = Field(min_length=1, max_length=200)


@app.post("/api/login")
def login(req: LoginRequest, request: Request, response: Response):
    username = req.username.strip()
    key = (username.lower(), request.client.host if request.client else "?")
    if limiter.blocked(key):
        raise HTTPException(429, "Đăng nhập sai quá nhiều lần. Vui lòng thử lại sau vài phút.")
    rows = db.fetch_all(
        "SELECT UserID, Username, PasswordHash, FullName, [Role], IsActive FROM dbo.Users WHERE Username = ?",
        (username,),
    )
    user = rows[0] if rows else None
    # Luôn băm một lần dù tài khoản có tồn tại hay không, để không lộ qua thời gian phản hồi.
    password_ok = auth.verify_password(req.password, user["PasswordHash"] if user else auth.dummy_hash())
    if not (user and password_ok and user["IsActive"]):
        limiter.fail(key)
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    limiter.reset(key)
    response.set_cookie(
        COOKIE, auth.make_token(user["UserID"], SECRET), max_age=auth.SESSION_SECONDS,
        httponly=True, samesite="lax", secure=settings.cookie_secure, path="/",
    )
    return public_user(user)


@app.post("/api/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return public_user(user)


@app.get("/api/health")
def health():
    status = {"db": False, "rag_ready": kb.ready, "rag_chunks": len(kb.chunks)}
    try:
        db.fetch_all("SELECT 1 AS ok")
        status["db"] = True
    except Exception:
        log.exception("Không kết nối được SQL Server")
    return status


# ------------------------------------------------------------- lịch chiếu, ghế
@app.get("/api/movies")
def movies(status: str = Query("NOW_SHOWING", pattern="^(NOW_SHOWING|COMING_SOON)$"),
           _: dict = Depends(current_user)):
    return tools.get_movies(status)


@app.get("/api/rooms")
def rooms(_: dict = Depends(current_user)):
    return tools.get_room_info(None)["rooms"]


@app.get("/api/screenings")
def screenings(movie_id: int | None = None, day: date | None = None, room: str | None = Query(None, max_length=10),
               days: int = Query(7, ge=1, le=30), limit: int = Query(100, ge=1, le=300),
               _: dict = Depends(current_user)):
    return tools.query_screenings(movie_id, day, limit=limit, days=days, room_name=room)


@app.get("/api/screenings/{screening_id}/seats")
def seats(screening_id: int, user: dict = Depends(current_user)):
    data = booking.seat_map(user["UserID"], screening_id)
    if data is None:
        raise HTTPException(404, "Không tìm thấy suất chiếu")
    return data


# ---------------------------------------------------------------------- đặt vé
class HoldRequest(BaseModel):
    seat_ids: list[int] = Field(min_length=1, max_length=booking.MAX_SEATS)


@app.post("/api/screenings/{screening_id}/hold")
def hold(screening_id: int, req: HoldRequest, user: dict = Depends(require_customer)):
    return booking.hold_seats(user["UserID"], screening_id, req.seat_ids)


@app.post("/api/bookings/{booking_id}/pay")
def pay(booking_id: int, user: dict = Depends(require_customer)):
    return booking.pay_booking(user["UserID"], booking_id)


@app.post("/api/bookings/{booking_id}/cancel")
def cancel(booking_id: int, user: dict = Depends(require_customer)):
    booking.cancel_booking(user["UserID"], booking_id)
    return {"ok": True}


@app.get("/api/my/bookings")
def my_bookings(user: dict = Depends(require_customer)):
    return booking.list_my_bookings(user["UserID"])


# ----------------------------------------------------------------------- admin
class ScreeningCreate(BaseModel):
    movie_id: int
    room_name: str = Field(pattern=r"^P\d{2}$")
    start_time: datetime
    base_price: int = Field(ge=0, le=5_000_000)


@app.post("/api/admin/screenings", status_code=201)
def create_screening(req: ScreeningCreate, admin: dict = Depends(require_admin)):
    return booking.create_screening(admin["UserID"], req.movie_id, req.room_name, req.start_time, req.base_price)


@app.post("/api/admin/reindex")
def reindex(_: dict = Depends(require_admin)):
    """Xây lại chỉ mục RAG sau khi sửa phim/chính sách."""
    tools.clear_cache()
    return {"chunks": kb.build()}


# --------------------------------------------------------------------- chatbot
class ChatTurn(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(max_length=1000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=500)
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)


class ChatResponse(BaseModel):
    answer: str
    source: str


@app.post("/api/chat", response_model=ChatResponse)
def chat(req: ChatRequest, user: dict = Depends(current_user)):
    return agent.answer(req.message.strip(), [t.model_dump() for t in req.history], user["UserID"])


WEB_DIR = Path(ROOT) / "web"
app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
