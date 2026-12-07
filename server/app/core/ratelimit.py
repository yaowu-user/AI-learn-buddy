from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone

from app.core.errors import rate_limited


class RateLimiter:
    """P0 内存限流：client 每日额度 + IP 每分钟窗口。单机够用，P1 可换 Redis。"""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._daily: dict[str, int] = {}
        self._ip_hits: dict[str, deque[float]] = defaultdict(deque)

    @staticmethod
    def _day(now: float) -> str:
        return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")

    def hit_daily(self, client_id: str, kind: str, limit: int, *, now: float | None = None) -> None:
        ts = time.time() if now is None else now
        key = f"{self._day(ts)}:{client_id}:{kind}"
        with self._lock:
            used = self._daily.get(key, 0)
            if used >= limit:
                raise rate_limited("今日额度已用完，请明天再来")
            self._daily[key] = used + 1

    def hit_ip(self, ip: str, limit: int, *, now: float | None = None) -> None:
        ts = time.time() if now is None else now
        window_start = ts - 60
        with self._lock:
            hits = self._ip_hits[ip]
            while hits and hits[0] < window_start:
                hits.popleft()
            if len(hits) >= limit:
                raise rate_limited("请求过于频繁，请稍后再试")
            hits.append(ts)

    def reset(self) -> None:
        with self._lock:
            self._daily.clear()
            self._ip_hits.clear()


limiter = RateLimiter()
