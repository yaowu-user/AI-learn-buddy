from __future__ import annotations

import hashlib
import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

from app.core.config import settings

_TOKEN_PATTERN = re.compile(r"[a-z0-9_]+|[\u4e00-\u9fff]+")
# 百炼 text-embedding-v4 单次请求的稳妥批大小
_DASHSCOPE_BATCH_SIZE = 10
_MAX_INPUT_CHARS = 8000


class EmbeddingError(Exception):
    """向量化失败；调用方需要给出明确错误而不是静默降级。"""


@dataclass(frozen=True)
class EmbeddingInfo:
    mode: str
    model: str
    dim: int


def current_embedding_info() -> EmbeddingInfo:
    """有百炼 Key 用云端向量，无 Key 用本地确定性 hash 向量。"""
    if settings.dashscope_api_key.strip():
        return EmbeddingInfo(
            mode="dashscope",
            model=settings.embedding_model,
            dim=settings.embedding_dim,
        )
    return EmbeddingInfo(
        mode="hash",
        model="hash-local",
        dim=settings.embedding_dim,
    )


def _tokenize(text: str) -> list[str]:
    """英文按词、中文按单字 + 双字切分，保留一定的语义区分度。"""
    lowered = (text or "").lower()
    tokens: list[str] = []
    for match in _TOKEN_PATTERN.finditer(lowered):
        value = match.group(0)
        if value and value[0] >= "\u4e00" and value[0] <= "\u9fff":
            tokens.extend(value)
            tokens.extend(value[index : index + 2] for index in range(len(value) - 1))
        else:
            tokens.append(value)
    return tokens


def hash_embed_text(text: str, dim: int | None = None) -> list[float]:
    """确定性本地向量：同样的文本永远得到同样的向量，且不依赖网络。"""
    size = dim or settings.embedding_dim
    vector = [0.0] * size
    tokens = _tokenize(text)
    if not tokens:
        return vector
    for token, count in Counter(tokens).items():
        digest = hashlib.md5(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:4], "big") % size
        sign = 1.0 if digest[4] & 1 else -1.0
        vector[index] += sign * (1.0 + math.log(count))
    norm = math.sqrt(sum(value * value for value in vector))
    if norm > 0:
        vector = [value / norm for value in vector]
    return vector


def hash_embed_texts(texts: Iterable[str], dim: int | None = None) -> list[list[float]]:
    return [hash_embed_text(text, dim=dim) for text in texts]


def _create_dashscope_client():
    from openai import OpenAI

    if not settings.dashscope_api_key.strip():
        raise EmbeddingError("未配置 DASHSCOPE_API_KEY，无法调用百炼向量模型")
    return OpenAI(
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
        timeout=30,
    )


class Embedder:
    """统一的向量化入口：文档与查询必须使用同一模式、同一维度。"""

    def __init__(self, info: EmbeddingInfo | None = None) -> None:
        self.info = info or current_embedding_info()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self.info.mode == "hash":
            return hash_embed_texts(texts, dim=self.info.dim)

        client = _create_dashscope_client()
        vectors: list[list[float]] = []
        for start in range(0, len(texts), _DASHSCOPE_BATCH_SIZE):
            batch = [
                (text or " ")[:_MAX_INPUT_CHARS] or " "
                for text in texts[start : start + _DASHSCOPE_BATCH_SIZE]
            ]
            try:
                response = client.embeddings.create(
                    model=self.info.model,
                    input=batch,
                    dimensions=self.info.dim,
                    encoding_format="float",
                )
            except Exception as exc:  # noqa: BLE001 - 外部接口异常统一转业务错误
                raise EmbeddingError(f"向量化失败：{str(exc)[:160]}") from exc
            data = list(getattr(response, "data", []) or [])
            if len(data) != len(batch):
                raise EmbeddingError("向量化返回数量与文本数量不一致")
            for item in data:
                vector = [float(value) for value in item.embedding]
                if len(vector) != self.info.dim:
                    raise EmbeddingError(
                        f"向量维度不一致：期望 {self.info.dim}，实际 {len(vector)}"
                    )
                vectors.append(vector)
        return vectors

    def embed_query(self, text: str) -> list[float]:
        vectors = self.embed_documents([text or " "])
        return vectors[0]


def get_embedder() -> Embedder:
    return Embedder()
