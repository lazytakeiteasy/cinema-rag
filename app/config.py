"""Cấu hình đọc từ biến môi trường / file .env."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # cho phép chạy test khi chưa cài python-dotenv
    pass

ROOT = Path(__file__).resolve().parent.parent


def _flag(value: str | None, default: bool = False) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # SQL Server
    db_server: str = os.getenv("DB_SERVER", "localhost")
    db_name: str = os.getenv("DB_NAME", "CinemaDB")
    db_user: str = os.getenv("DB_USER", "")
    db_password: str = os.getenv("DB_PASSWORD", "")
    db_driver: str = os.getenv("DB_DRIVER", "ODBC Driver 18 for SQL Server")

    # LLM local (Ollama, API tương thích OpenAI)
    llm_base_url: str = os.getenv("LLM_BASE_URL", "http://localhost:11434/v1")
    llm_model: str = os.getenv("LLM_MODEL", "cinema-bot")
    llm_no_think: bool = _flag(os.getenv("LLM_NO_THINK"), True)
    llm_timeout: float = float(os.getenv("LLM_TIMEOUT", "90"))

    # RAG
    embed_model: str = os.getenv("EMBED_MODEL", "BAAI/bge-m3")
    embed_device: str = os.getenv("EMBED_DEVICE", "cpu")
    rag_min_score: float = float(os.getenv("RAG_MIN_SCORE", "0.30"))
    index_dir: Path = Path(os.getenv("INDEX_DIR", str(ROOT / "data" / "index")))
    policy_dir: Path = Path(os.getenv("POLICY_DIR", str(ROOT / "data" / "policies")))

    # Đăng nhập
    # Để trống SECRET_KEY thì tự sinh và lưu vào data/secret_key ở lần chạy đầu.
    secret_key: str = os.getenv("SECRET_KEY", "")
    # Đặt COOKIE_SECURE=1 khi chạy qua HTTPS (không đặt khi thử trên http://localhost).
    cookie_secure: bool = _flag(os.getenv("COOKIE_SECURE"), False)


settings = Settings()
