"""RAG cho phần dữ liệu VĂN BẢN: nội dung phim và chính sách của rạp.

Số liệu thời gian thực (ghế trống, suất chiếu, đơn hàng) KHÔNG nằm ở đây, chúng đi qua tools.py.
Dữ liệu chỉ vài trăm chunk nên dùng ma trận numpy + cosine, không cần vector DB riêng.
"""
from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from .. import db
from ..config import settings

log = logging.getLogger(__name__)

MAX_CHUNK_CHARS = 900


def _split_paragraphs(body: str, limit: int = MAX_CHUNK_CHARS) -> list[str]:
    pieces: list[str] = []
    current = ""
    for para in [p.strip() for p in body.split("\n") if p.strip()]:
        if current and len(current) + len(para) + 1 > limit:
            pieces.append(current)
            current = para
        else:
            current = f"{current}\n{para}".strip()
    if current:
        pieces.append(current)
    return pieces


def chunks_from_policy_text(text: str, source: str) -> list[dict[str, Any]]:
    """Cắt tài liệu markdown theo mục '## ...'; mỗi mục (hoặc đoạn của mục dài) là một chunk."""
    chunks: list[dict[str, Any]] = []
    title: str | None = None
    buf: list[str] = []

    def flush() -> None:
        if title is None:
            return
        for i, piece in enumerate(_split_paragraphs("\n".join(buf))):
            chunks.append({
                "id": f"policy:{source}:{title}:{i}",
                "kind": "policy",
                "title": title,
                "text": f"{title}\n{piece}",
            })

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            title, buf = line[3:].strip(), []
        elif line.startswith("# ") or line.startswith(">"):
            continue  # tiêu đề tài liệu và ghi chú soạn thảo không đưa vào chỉ mục
        else:
            buf.append(line)
    flush()
    return chunks


def chunks_from_movies() -> list[dict[str, Any]]:
    rows = db.fetch_all(
        """
        SELECT m.MovieID, m.Title, m.[Description], m.DurationMinutes, m.AgeRating, m.[Language], m.[Status],
               (SELECT STRING_AGG(g.GenreName, N', ')
                  FROM dbo.MovieGenres mg JOIN dbo.Genres g ON g.GenreID = mg.GenreID
                 WHERE mg.MovieID = m.MovieID) AS Genres
        FROM dbo.Movies m
        """
    )
    status = {"NOW_SHOWING": "đang chiếu", "COMING_SOON": "sắp chiếu", "ENDED": "đã ngừng chiếu"}
    out = []
    for r in rows:
        text = (
            f"Phim: {r['Title']}. Thể loại: {r['Genres'] or 'chưa rõ'}. "
            f"Phân loại độ tuổi: {r['AgeRating'] or 'chưa rõ'}. Thời lượng: {r['DurationMinutes']} phút. "
            f"Ngôn ngữ: {r['Language'] or 'chưa rõ'}. Trạng thái: {status.get(r['Status'], r['Status'])}. "
            f"Nội dung: {r['Description'] or 'chưa có mô tả'}"
        )
        out.append({"id": f"movie:{r['MovieID']}", "kind": "movie", "title": r["Title"],
                    "movie_id": r["MovieID"], "movie_status": r["Status"], "text": text})
    return out


class KnowledgeBase:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._model = None
        self.chunks: list[dict[str, Any]] = []
        self._matrix = None  # numpy array (n, dim), đã chuẩn hóa độ dài

    @property
    def ready(self) -> bool:
        return self._matrix is not None and len(self.chunks) > 0

    # ----- embedding
    def _embed(self, texts: list[str]):
        import numpy as np

        if self._model is None:
            from sentence_transformers import SentenceTransformer

            log.info("Nạp model embedding %s trên %s", settings.embed_model, settings.embed_device)
            self._model = SentenceTransformer(settings.embed_model, device=settings.embed_device)
        vecs = self._model.encode(texts, normalize_embeddings=True, batch_size=16, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32)

    # ----- xây / nạp chỉ mục
    def collect_chunks(self) -> list[dict[str, Any]]:
        chunks = chunks_from_movies()
        policy_dir: Path = settings.policy_dir
        for path in sorted(policy_dir.glob("*.md")):
            chunks += chunks_from_policy_text(path.read_text(encoding="utf-8"), path.stem)
        return chunks

    def build(self) -> int:
        """Xây lại toàn bộ chỉ mục (vài giây với dữ liệu nhỏ). Gọi lại mỗi khi đổi phim/chính sách."""
        import numpy as np

        chunks = self.collect_chunks()
        if not chunks:
            raise RuntimeError("Không có dữ liệu để lập chỉ mục")
        matrix = self._embed([c["text"] for c in chunks])
        index_dir: Path = settings.index_dir
        index_dir.mkdir(parents=True, exist_ok=True)
        np.save(index_dir / "vectors.npy", matrix)
        (index_dir / "chunks.json").write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
        (index_dir / "meta.json").write_text(json.dumps({"model": settings.embed_model}), encoding="utf-8")
        with self._lock:
            self.chunks, self._matrix = chunks, matrix
        return len(chunks)

    def load(self) -> bool:
        import numpy as np

        d: Path = settings.index_dir
        try:
            meta = json.loads((d / "meta.json").read_text(encoding="utf-8"))
            if meta.get("model") != settings.embed_model:
                log.warning("Chỉ mục được tạo bằng model khác (%s), cần build lại", meta.get("model"))
                return False
            matrix = np.load(d / "vectors.npy")
            chunks = json.loads((d / "chunks.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if len(chunks) != len(matrix):
            return False
        with self._lock:
            self.chunks, self._matrix = chunks, matrix
        return True

    # ----- tìm kiếm
    def search(self, query: str, k: int = 3, min_score: float | None = None) -> list[dict[str, Any]]:
        if not self.ready or not query.strip():
            return []
        import numpy as np

        threshold = settings.rag_min_score if min_score is None else min_score
        with self._lock:
            chunks, matrix = self.chunks, self._matrix
        q = self._embed([query])[0]
        scores = matrix @ q
        top = np.argsort(-scores)[:k]
        return [{**chunks[i], "score": float(scores[i])} for i in top if scores[i] >= threshold]


kb = KnowledgeBase()
