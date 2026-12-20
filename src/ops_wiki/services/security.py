'''
认证与请求安全工具：滑动窗口限流、客户端 IP、同源校验、密码强度。
Auth/request security helpers: sliding-window rate limiting, client IP,
same-origin checks and password strength.

只使用 Python 标准库，避免为公网访问新增运行时依赖。
Standard library only, so public exposure does not add runtime dependencies.
'''
from __future__ import annotations

import threading
import time
from collections import OrderedDict, deque
from urllib.parse import urlparse

from flask import request


# ─── 客户端 IP / Client IP ───

def client_ip() -> str:
    '''
    取得真实客户端 IP。请求来自本机反代时优先使用转发头
    （CF-Connecting-IP / X-Forwarded-For）；ProxyFix 已改写 remote_addr 时直接使用它。
    Resolve the real client IP: behind a local reverse proxy prefer forwarded
    headers (CF-Connecting-IP / X-Forwarded-For); otherwise use remote_addr.
    '''
    remote = (request.remote_addr or '').strip()
    if remote in ('', '127.0.0.1', '::1'):
        forwarded = (request.headers.get('CF-Connecting-IP') or '').strip()
        if not forwarded:
            forwarded = (request.headers.get('X-Forwarded-For') or '').split(',')[0].strip()
        if forwarded:
            return forwarded
    return remote or 'unknown'


# ─── 同源校验 / Same-origin check ───

def _netloc(value: str) -> str:
    try:
        parsed = urlparse(value)
    except Exception:
        return ''
    if parsed.scheme.lower() == 'null' or not parsed.netloc:
        return ''
    return parsed.netloc.lower().rstrip('/')


def request_origin_allowed(extra_origins: list[str] | None = None) -> bool:
    '''
    非安全方法必须来自同源。浏览器跨站 POST 会带 Origin；没有 Origin/Referer
    的非浏览器客户端（curl、脚本）放行，由登录与 API Key 守卫负责鉴权。
    '''
    if request.method in ('GET', 'HEAD', 'OPTIONS'):
        return True

    allowed = {request.host.lower().rstrip('/')}
    for item in extra_origins or []:
        netloc = _netloc(item)
        if netloc:
            allowed.add(netloc)

    origin = (request.headers.get('Origin') or '').strip()
    if origin:
        return _netloc(origin) in allowed

    referer = (request.headers.get('Referer') or '').strip()
    if referer:
        return _netloc(referer) in allowed

    return True


# ─── 滑动窗口限流 / Sliding-window rate limiter ───

class SlidingWindowLimiter:
    '''线程安全的失败计数 / 请求频率限制器（单进程内存）。
    Thread-safe failure counter / request rate limiter held in process memory.'''

    def __init__(self, limit: int, window_seconds: int, max_keys: int = 10000):
        self.limit = max(1, int(limit))
        self.window = max(1, int(window_seconds))
        self.max_keys = max(100, int(max_keys))
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    def _prune(self, hits: deque[float], now: float) -> None:
        while hits and now - hits[0] > self.window:
            hits.popleft()

    def _cleanup_key(self, key: str, now: float) -> deque[float] | None:
        hits = self._hits.get(key)
        if hits is None:
            return None
        self._prune(hits, now)
        if not hits:
            self._hits.pop(key, None)
            return None
        return hits

    def retry_after(self, key: str) -> int:
        '''返回 0 表示未触发限制；否则返回建议的重试秒数。
        Return 0 when not limited, otherwise the suggested retry delay in seconds.'''
        now = time.monotonic()
        with self._lock:
            hits = self._cleanup_key(key, now)
            if hits is None or len(hits) < self.limit:
                return 0
            return max(1, int(self.window - (now - hits[0])) + 1)

    def hit(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            hits = self._cleanup_key(key, now)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            hits.append(now)
            if len(self._hits) > self.max_keys:
                oldest = next(iter(self._hits))
                self._hits.pop(oldest, None)

    def allow(self, key: str) -> tuple[bool, int]:
        '''请求频率限制：未超限则记录本次请求并放行。
        Rate limit: record this request and allow it when under the limit.'''
        now = time.monotonic()
        with self._lock:
            hits = self._cleanup_key(key, now)
            if hits is None:
                hits = deque()
                self._hits[key] = hits
            if len(hits) >= self.limit:
                return False, max(1, int(self.window - (now - hits[0])) + 1)
            hits.append(now)
            if len(self._hits) > self.max_keys:
                oldest = next(iter(self._hits))
                self._hits.pop(oldest, None)
            return True, 0

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)

    def reset_all(self) -> None:
        with self._lock:
            self._hits.clear()


# ─── 密码强度 / Password strength ───

def password_error(password: str, min_length: int = 12) -> str | None:
    '''返回中文错误消息（交给 i18n 翻译），合格时返回 None。
    Return a Chinese error message (translated by i18n), or None when valid.'''
    if len(password or '') < min_length:
        return f'密码至少{min_length}位'
    return None
