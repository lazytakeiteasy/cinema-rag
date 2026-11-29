"""Xây chỉ mục RAG:  python -m scripts.build_index
Lần đầu sẽ tải model embedding (BAAI/bge-m3 ~2 GB). Cần SQL Server đang chạy để đọc danh sách phim."""
import logging

from app.chatbot.rag import kb

logging.basicConfig(level=logging.INFO)

if __name__ == "__main__":
    n = kb.build()
    print(f"Đã lập chỉ mục {n} đoạn.")
