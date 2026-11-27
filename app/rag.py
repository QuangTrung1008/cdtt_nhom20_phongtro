"""RAG đơn giản: chia kho tri thức Markdown thành đoạn theo heading, truy xuất bằng BM25.

Chọn BM25 thay vì embedding cho MVP vì: không cần tải model, chạy offline, kết quả giải thích được.
Có thể thay bằng embedding + vector DB (Chroma, pgvector) mà không đổi giao diện `search()`.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .config import KNOWLEDGE_DIR
from .data_store import strip_accents

# Bỏ cả các từ hỏi chung chung ("kinh nghiệm", "thế nào"...) vì chúng không mang chủ đề
STOPWORDS = set(("va la cua cho co khi nen thi de cac nhung mot duoc trong khong neu voi ve tu nay do o hay bi theo nhu "
                 "kinh nghiem can gi the nao sao lam minh toi ban em hoi muon biet").split())


@dataclass
class Chunk:
    id: str
    source: str
    title: str
    text: str
    tokens: list[str]


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", strip_accents(text))
    words = [w for w in words if w not in STOPWORDS and len(w) > 1]
    # Thêm bigram để bắt cụm từ tiếng Việt như "dat coc", "tam tru"
    return words + [f"{a}_{b}" for a, b in zip(words, words[1:])]


class KnowledgeBase:
    def __init__(self, k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self.chunks: list[Chunk] = []
        for path in sorted(KNOWLEDGE_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            doc_title = text.splitlines()[0].lstrip("# ").strip()
            for i, part in enumerate(re.split(r"\n(?=## )", text)):
                lines = part.strip().splitlines()
                heading = lines[0].lstrip("# ").strip()
                body = "\n".join(lines[1:]).strip() if lines[0].startswith("#") else part.strip()
                if not body:
                    continue
                title = doc_title if heading == doc_title else f"{doc_title} › {heading}"
                # Tiêu đề lặp 2 lần để tăng trọng số: tiêu đề mô tả chủ đề của đoạn tốt hơn thân bài
                self.chunks.append(Chunk(f"{path.stem}#{i}", path.name, title, body, tokenize(f"{heading} {title} {body}")))
        self.N = len(self.chunks)
        self.avgdl = sum(len(c.tokens) for c in self.chunks) / max(1, self.N)
        df = Counter(t for c in self.chunks for t in set(c.tokens))
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        self.tf = [Counter(c.tokens) for c in self.chunks]

    def search(self, query: str, k: int = 3, min_score: float = 4.0) -> list[dict]:
        q = tokenize(query)
        unigrams = {t for t in q if "_" not in t}
        need = min(2, len(unigrams))  # phải khớp ít nhất 2 từ khác nhau (hoặc 1 cụm từ) để tránh khớp ngẫu nhiên
        scored = []
        for chunk, tf in zip(self.chunks, self.tf):
            dl = len(chunk.tokens)
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            matched = {t for t in q if t in tf}
            if len(matched & unigrams) < need and not any("_" in t for t in matched):
                continue
            if s >= min_score:
                scored.append((s, chunk))
        scored.sort(key=lambda x: -x[0])
        if scored:  # bỏ các đoạn quá yếu so với đoạn tốt nhất
            scored = [x for x in scored if x[0] >= 0.35 * scored[0][0]]
        return [
            {"id": c.id, "source": c.source, "title": c.title, "text": c.text, "score": round(s, 2)}
            for s, c in scored[:k]
        ]


@lru_cache(maxsize=1)
def get_kb() -> KnowledgeBase:
    return KnowledgeBase()
