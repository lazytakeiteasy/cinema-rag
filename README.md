# Rạp phim: đặt vé + chatbot RAG chạy local

Web bán vé xem phim: đăng nhập, xem lịch chiếu, chọn ghế trên sơ đồ phòng, giữ chỗ 10 phút, thanh toán (giả lập), admin tạo suất chiếu, và chatbot hỏi đáp (SQL + RAG + LLM local).

## Quy ước dữ liệu

- 15 phòng **P01 đến P15**, mỗi phòng **100 ghế**: 10 hàng A–J, mỗi hàng 10 ghế (hàng I, J là ghế VIP). P09 trong dữ liệu mẫu đang bảo trì.
- Tài khoản tạo sẵn: **admin01** (quản trị) và **user1 … user100** (khách). Không có đăng ký tự do.
- Mật khẩu do script `set_passwords` đặt và ghi ra `data/accounts.csv`.

## Cài đặt (làm theo thứ tự)

Yêu cầu: SQL Server 2017+, ODBC Driver 18, Python 3.10+, [Ollama](https://ollama.com). Mọi lệnh Python dưới đây dùng Python trong venv (`.venv\Scripts\python`).

**1. Tạo lại CSDL** (SSMS hoặc `sqlcmd -S localhost -E -f 65001 -i <file>`). Nếu đã có CSDL từ bản trước thì chạy `00_drop.sql` trước, vì cấu trúc và dữ liệu mẫu đã đổi.
```
sql/00_drop.sql     (chỉ khi cần xóa CSDL cũ, MẤT HẾT DỮ LIỆU)
sql/01_schema.sql
sql/02_seed.sql
sql/03_app_user.sql     (tạo tài khoản SQL cinema_app; nhớ đổi mật khẩu trong file)
```

**2. Python**
```
py -3.10 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
copy .env.example .env
```
Sửa `.env`: `DB_SERVER`, và `DB_USER`/`DB_PASSWORD` cho khớp tài khoản `cinema_app` (bỏ trống `DB_USER` nếu muốn dùng Windows Authentication).

**3. Đặt mật khẩu cho 101 tài khoản** (kết nối Windows Authentication, cần quyền ghi bảng Users)
```
.venv\Scripts\python -m scripts.set_passwords
```
Danh sách tài khoản/mật khẩu nằm ở `data\accounts.csv`. Muốn một mật khẩu chung để thử: thêm `--password 123456`. Nếu SQL Server chỉ cho đăng nhập SQL: thêm `--user sa --db-password "..."`.

**4. Model chat local + chỉ mục RAG**
```
ollama pull qwen3:4b
ollama create cinema-bot -f Modelfile
.venv\Scripts\python -m scripts.build_index
```
Phải chạy lại `build_index` vì file chính sách đã đổi.

**5. Chạy**
```
.venv\Scripts\python -m uvicorn app.main:app --reload
```
Mở http://localhost:8000. Kiểm tra nhanh: http://localhost:8000/api/health.

## Cách dùng

- **Khách (user1…)**: đăng nhập → chọn ngày → bấm giờ chiếu → bấm ghế trống (tối đa 8) → "Giữ chỗ & thanh toán" → "Thanh toán (giả lập)". Ghế được giữ 10 phút; hết hạn tự mở lại. Mục "Vé của tôi" xem đơn, hủy đơn đang giữ chỗ.
- **Admin (admin01)**: mục "Quản trị": chọn phim, phòng, giờ bắt đầu, giá → tạo suất. Giờ kết thúc tự tính theo thời lượng phim; suất trùng giờ trong cùng phòng bị từ chối.
- **Chatbot**: nút "Hỏi trợ lý" (sau khi đăng nhập). "Đơn của tôi" lấy đúng đơn của tài khoản đang đăng nhập.

## Kiến trúc chatbot

```
Câu hỏi ─► router.py (luật)
            ├─ khớp: số liệu thẳng từ SQL, trả lời bằng mẫu câu (không dùng LLM)
            └─ không khớp ─► RAG lấy đoạn liên quan (phim, chính sách) ─► LLM local + 5 tool SQL
```
Số liệu thời gian thực luôn từ SQL; RAG chỉ cho nội dung phim và chính sách (`data/policies/chinh_sach.md`).

## Bảo mật đã làm

- Mật khẩu băm PBKDF2-SHA256 (600.000 vòng, salt riêng). Cookie phiên HttpOnly, SameSite=Lax, có chữ ký HMAC và hạn 8 giờ; quyền đọc lại từ CSDL mỗi yêu cầu.
- Chặn dò mật khẩu: sai 5 lần trong 5 phút thì khóa tạm cặp (tên đăng nhập, IP).
- Chống bán trùng ghế bằng index duy nhất trong CSDL; mọi thao tác đặt vé nằm trong transaction.
- Tài khoản SQL của ứng dụng chỉ có quyền tối thiểu (không sửa/xóa Users). LLM không viết SQL và không biết `user_id`.
- Header bảo mật (CSP, nosniff...). Giao diện chỉ dùng `textContent`, không chèn HTML từ dữ liệu.

## Giới hạn hiện tại

- **Thanh toán là giả lập**: chưa có cổng thanh toán thật. Đơn đã thanh toán chưa hủy được trực tuyến vì chính sách hoàn tiền chưa được chốt.
- Chưa có trang quản lý phim (thêm/sửa/ẩn phim), chưa có hủy/sửa suất chiếu, chưa có đổi mật khẩu.
- Giá mọi ghế bằng giá cơ bản của suất (chưa có phụ thu ghế VIP).
- Giới hạn tần suất mới áp dụng cho đăng nhập, chưa áp dụng cho `/api/chat`.
- Chạy qua HTTPS thì đặt `COOKIE_SECURE=1`.
- Code đã có test (`python -m unittest discover -s tests -t .`, chạy không cần SQL Server), nhưng các script SQL và câu lệnh T-SQL trong `booking.py` chưa được chạy thử trên SQL Server thật khi viết. Nếu gặp lỗi, gửi lại thông báo lỗi để sửa.
