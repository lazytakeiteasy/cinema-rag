"""Đặt mật khẩu thật cho admin01 và user1..user100 (trong seed mật khẩu đang để trống).

  python -m scripts.set_passwords                     # mỗi tài khoản một mật khẩu ngẫu nhiên
  python -m scripts.set_passwords --password 123456   # cùng một mật khẩu cho tất cả (chỉ để thử)

Mật khẩu được băm (PBKDF2) trước khi lưu vào CSDL. Danh sách mật khẩu rõ được ghi vào
data/accounts.csv để bạn phát cho người dùng; file này nằm trong .gitignore, đừng đưa lên mạng.

Ứng dụng web chạy bằng tài khoản cinema_app không có quyền sửa bảng Users, nên script này mặc định
kết nối bằng Windows Authentication. Nếu SQL Server chỉ cho đăng nhập SQL:
  python -m scripts.set_passwords --user sa --db-password "mat_khau_sa"
"""
from __future__ import annotations

import argparse
import csv
import secrets
import sys

from app import auth, db
from app.config import ROOT

ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # bỏ ký tự dễ nhầm: l, I, O, 0, 1


def random_password(length: int = 10) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--password", help="dùng chung một mật khẩu cho mọi tài khoản")
    parser.add_argument("--user", help="tài khoản SQL (bỏ trống = Windows Authentication)")
    parser.add_argument("--db-password", default="", help="mật khẩu của tài khoản SQL ở trên")
    args = parser.parse_args()
    if args.password is not None and len(args.password) < 6:
        print("Mật khẩu phải có ít nhất 6 ký tự.")
        return 1

    import pyodbc

    conn_str = db.connection_string(args.user, args.db_password, force_trusted=not args.user)
    conn = pyodbc.connect(conn_str, timeout=10)
    try:
        cur = conn.cursor()
        cur.execute("SELECT Username, [Role] FROM dbo.Users ORDER BY [Role], UserID")
        accounts = [(r[0], r[1]) for r in cur.fetchall()]
        if not accounts:
            print("Bảng Users đang trống. Hãy chạy sql/02_seed.sql trước.")
            return 1
        print(f"Đang đặt mật khẩu cho {len(accounts)} tài khoản (mỗi tài khoản mất khoảng 0,3 giây)...")
        rows = []
        for i, (username, role) in enumerate(accounts, 1):
            plain = args.password if args.password is not None else random_password()
            cur.execute("UPDATE dbo.Users SET PasswordHash = ? WHERE Username = ?", auth.hash_password(plain), username)
            rows.append((username, plain, role))
            if i % 20 == 0:
                print(f"  {i}/{len(accounts)}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    out = ROOT / "data" / "accounts.csv"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", newline="", encoding="utf-8-sig") as f:  # utf-8-sig để Excel mở đúng
        writer = csv.writer(f)
        writer.writerow(["username", "password", "role"])
        writer.writerows(rows)
    print(f"Xong. Danh sách tài khoản và mật khẩu: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
