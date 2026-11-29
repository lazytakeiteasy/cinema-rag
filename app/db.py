"""Truy cập SQL Server bằng pyodbc. Chỉ có hàm đọc; mọi tham số đi qua dấu ? (tham số hóa)."""
from __future__ import annotations

from contextlib import closing, contextmanager
from typing import Any, Iterator, Sequence

from .config import settings


def _esc(value: str) -> str:
    """Bọc giá trị trong {} theo quy tắc chuỗi kết nối ODBC."""
    return "{" + value.replace("}", "}}") + "}"


def connection_string(user: str | None = None, password: str | None = None,
                      force_trusted: bool = False) -> str:
    """Chuỗi kết nối ODBC. Mặc định lấy từ .env; user rỗng hoặc force_trusted -> Windows Authentication."""
    s = settings
    u = user if user is not None else s.db_user
    pw = password if password is not None else s.db_password
    parts = [
        f"DRIVER={_esc(s.db_driver)}",
        f"SERVER={s.db_server}",
        f"DATABASE={s.db_name}",
        "TrustServerCertificate=yes",
    ]
    if u and not force_trusted:
        parts += [f"UID={_esc(u)}", f"PWD={_esc(pw)}"]
    else:
        parts.append("Trusted_Connection=yes")
    return ";".join(parts)


def fetch_all(sql: str, params: Sequence[Any] = ()) -> list[dict[str, Any]]:
    import pyodbc  # import muộn để module khác vẫn import được khi chưa cài pyodbc

    with closing(pyodbc.connect(connection_string(), timeout=5)) as conn:
        conn.timeout = 10  # giới hạn thời gian mỗi truy vấn (giây)
        cur = conn.cursor()
        cur.execute(sql, tuple(params))
        if cur.description is None:
            return []
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


@contextmanager
def transaction() -> Iterator[Any]:
    """Một transaction: yield cursor; thoát bình thường thì COMMIT, có lỗi thì ROLLBACK."""
    import pyodbc

    conn = pyodbc.connect(connection_string(), timeout=5, autocommit=False)
    try:
        conn.timeout = 15
        yield conn.cursor()
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
