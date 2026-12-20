'''
API Key 服务：生成、校验与鉴权（只读机器对接）。
API key service: generation, verification and auth for read-only machine access.

设计要点 / Design notes:
    - 明文只在创建时返回一次；数据库只存 sha256 哈希与前缀
      Plaintext is returned once at creation; only the sha256 hash and a prefix are stored
    - 通过 X-API-Key 头或 Authorization: Bearer 携带
      Sent via the X-API-Key header or an Authorization: Bearer header
    - Key 等价于其所属用户的只读身份；写入一律拒绝（守卫见 core/app.py）
      A key acts as its owner read-only; writes are always rejected (guard in core/app.py)
    - last_used_at 每分钟最多刷新一次，避免每次 GET 都写库
      last_used_at is refreshed at most once a minute to avoid a write per GET
'''
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from flask import g, request

from ..core.extensions import db
from ..models import ApiKey, User

# 支持的请求头 / Supported headers
HEADER_NAME = 'X-API-Key'

# last_used_at 刷新间隔 / refresh interval for last_used_at
_LAST_USED_REFRESH = timedelta(seconds=60)


# 计算明文 Key 的 sha256 哈希
# Hash a plaintext key with sha256
def hash_key(plain: str) -> str:
    return hashlib.sha256(plain.encode('utf-8')).hexdigest()


# 生成一个新的明文 Key（owk_ 前缀 + 32 字节随机串）
# Generate a new plaintext key ("owk_" prefix + 32 random bytes)
def generate_key() -> str:
    return 'owk_' + secrets.token_urlsafe(32)


# 从请求头提取 Key；不存在返回 None
# Extract the key from headers; None when absent
def extract_key() -> str | None:
    value = (request.headers.get(HEADER_NAME) or '').strip()
    if value:
        return value
    auth = (request.headers.get('Authorization') or '').strip()
    if auth.lower().startswith('bearer '):
        candidate = auth[7:].strip()
        return candidate or None
    return None


# 当前请求是否经由 API Key 鉴权（供文档保护等逻辑区分来源）
# Whether the current request was authenticated via an API key
def is_api_request() -> bool:
    return bool(getattr(g, 'auth_via_api_key', False))


# 校验请求携带的 Key；有效则返回 (user, key_row)，无效返回 None
# Validate the key carried by the request; (user, key_row) when valid, else None
def authenticate() -> tuple[User, ApiKey] | None:
    plain = extract_key()
    if not plain:
        g.auth_via_api_key = False
        return None

    # 只要带了 Key 就标记为 API Key 鉴权，供只读守卫判断
    # Mark the request as API-key auth as soon as a key is present (read-only guard)
    g.auth_via_api_key = True

    row = ApiKey.query.filter_by(key_hash=hash_key(plain)).first()
    if row is None or not row.is_active:
        return None
    if row.expires_at is not None and row.expires_at < datetime.utcnow():
        return None

    user = row.user
    if user is None or not user.is_active:
        return None

    now = datetime.utcnow()
    if row.last_used_at is None or (now - row.last_used_at) > _LAST_USED_REFRESH:
        row.last_used_at = now
        db.session.commit()

    return user, row


# ─── 预置与自助轮换 / Provisioning and self-service rotation ───

# 用户默认 Key 的用途名（每个用户一条；自助轮换只针对它）
# Name of a user's default key; self-service rotation only touches this one
DEFAULT_KEY_NAME = 'default'


def get_default_key(user: User) -> ApiKey | None:
    '''返回用户当前有效的默认 Key；不存在返回 None。
    Return the user's active default key, or None when absent.'''
    return ApiKey.query.filter_by(
        user_id=user.id, name=DEFAULT_KEY_NAME, is_active=True
    ).first()


def ensure_default_key(user: User) -> ApiKey:
    '''
    保证用户有一条有效的默认 Key（幂等）：已有则原样返回，
    没有则生成一条（明文不落任何地方，只存哈希）。
    Idempotently make sure the user has an active default key.
    '''
    row = get_default_key(user)
    if row is not None:
        return row
    plain = generate_key()
    row = ApiKey(
        user_id=user.id,
        name=DEFAULT_KEY_NAME,
        key_hash=hash_key(plain),
        key_prefix=plain[:12],
        is_active=True,
    )
    db.session.add(row)
    db.session.commit()
    return row


def rotate_default_key(user: User) -> tuple[str, ApiKey]:
    '''
    轮换默认 Key：旧的全部吊销，生成新 Key 并把明文返回一次（仅此一次）。
    Rotate the default key: revoke old ones, return the new plaintext once.
    '''
    ApiKey.query.filter_by(
        user_id=user.id, name=DEFAULT_KEY_NAME, is_active=True
    ).update({'is_active': False})
    plain = generate_key()
    row = ApiKey(
        user_id=user.id,
        name=DEFAULT_KEY_NAME,
        key_hash=hash_key(plain),
        key_prefix=plain[:12],
        is_active=True,
    )
    db.session.add(row)
    db.session.commit()
    return plain, row
