#!/usr/bin/env python3
'''
API Key 管理脚本：为只读机器对接（如 ai-coach）创建 / 查看 / 吊销密钥。
Manage read-only API keys for machine integration (e.g. ai-coach).

用法（在 conda wiki 环境执行）/ Usage (run inside the conda "wiki" env):
    python scripts/manage_api_key.py create --user <email> [--name ai-coach] [--days 365]
    python scripts/manage_api_key.py list   [--user <email>]
    python scripts/manage_api_key.py revoke <key_id>

说明 / Notes:
    - 明文 Key 只在 create 时打印一次，请立即保存；库中只存 sha256 哈希
      The plaintext key is printed once at creation; only its sha256 hash is stored
    - API Key 全局只读：任何 POST / PUT / DELETE 都会被 403 拒绝
      API keys are read-only: every POST / PUT / DELETE is rejected with 403
    - 调用方式：请求头 X-API-Key: <明文>（或 Authorization: Bearer <明文>）
      Send it via the X-API-Key header (or Authorization: Bearer <key>)
'''
from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime, timedelta

# 让脚本能直接 import src 下的包
# Make the src/ package importable when running this script directly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# Key 管理不需要预加载 embedding 模型
# Key management does not need the embedding model preloaded
os.environ.setdefault('OPS_WIKI_EMBED_WARMUP', 'false')

from src.ops_wiki.core.app import create_app  # noqa: E402
from src.ops_wiki.core.extensions import db  # noqa: E402
from src.ops_wiki.models import ApiKey, User  # noqa: E402
from src.ops_wiki.services.api_key import generate_key, hash_key  # noqa: E402


def _find_user(email: str) -> User:
    user = User.query.filter_by(email=email.strip()).first()
    if user is None:
        print(f'错误：用户不存在: {email}', file=sys.stderr)
        sys.exit(1)
    if not user.is_active:
        print(f'错误：用户未激活: {email}', file=sys.stderr)
        sys.exit(1)
    return user


def cmd_create(args: argparse.Namespace) -> None:
    user = _find_user(args.user)
    expires_at = (
        datetime.utcnow() + timedelta(days=args.days) if args.days and args.days > 0 else None
    )
    plain = generate_key()
    row = ApiKey(
        user_id=user.id,
        name=(args.name or 'default').strip() or 'default',
        key_hash=hash_key(plain),
        key_prefix=plain[:12],
        is_active=True,
        expires_at=expires_at,
    )
    db.session.add(row)
    db.session.commit()

    print('API Key 创建成功 / API key created')
    print(f'  id        : {row.id}')
    print(f'  user      : {user.email} (id={user.id})')
    print(f'  name      : {row.name}')
    print(f'  prefix    : {row.key_prefix}...')
    print(f'  expires_at: {row.expires_at.isoformat() if row.expires_at else "长期有效 / no expiry"}')
    print()
    print('请立即保存明文 Key（仅显示这一次，库中只存哈希）:')
    print('Save the plaintext key now (shown only once; only the hash is stored):')
    print()
    print(f'  {plain}')
    print()
    print('调用示例 / Example:')
    print(f'  curl -H "X-API-Key: {plain}" http://127.0.0.1:5100/api/nodes?flat=true')


def cmd_list(args: argparse.Namespace) -> None:
    query = ApiKey.query
    if args.user:
        user = _find_user(args.user)
        query = query.filter_by(user_id=user.id)
    rows = query.order_by(ApiKey.created_at.desc()).all()
    if not rows:
        print('暂无 API Key / no API keys')
        return
    print(f'{"id":>4}  {"prefix":<14}  {"name":<16}  {"active":<6}  {"last_used_at":<20}  expires_at')
    for row in rows:
        print(
            f'{row.id:>4}  {row.key_prefix + "...":<14}  {row.name:<16}  '
            f'{str(bool(row.is_active)):<6}  '
            f'{row.last_used_at.isoformat() if row.last_used_at else "-":<20}  '
            f'{row.expires_at.isoformat() if row.expires_at else "-"}'
        )


def cmd_revoke(args: argparse.Namespace) -> None:
    row = db.session.get(ApiKey, args.key_id)
    if row is None:
        print(f'错误：Key 不存在: id={args.key_id}', file=sys.stderr)
        sys.exit(1)
    row.is_active = False
    db.session.commit()
    print(f'已吊销 / revoked: id={row.id} prefix={row.key_prefix}... name={row.name}')


def main() -> None:
    parser = argparse.ArgumentParser(description='ops-wiki API Key 管理 / API key management')
    sub = parser.add_subparsers(dest='command', required=True)

    p_create = sub.add_parser('create', help='创建新 Key / create a key')
    p_create.add_argument('--user', required=True, help='所属用户邮箱 / owner email')
    p_create.add_argument('--name', default='default', help='用途备注 / purpose note')
    p_create.add_argument(
        '--days', type=int, default=0, help='有效天数，0 表示长期 / valid days; 0 = no expiry'
    )
    p_create.set_defaults(func=cmd_create)

    p_list = sub.add_parser('list', help='列出 Key / list keys')
    p_list.add_argument('--user', default=None, help='按用户邮箱过滤 / filter by owner email')
    p_list.set_defaults(func=cmd_list)

    p_revoke = sub.add_parser('revoke', help='吊销 Key / revoke a key')
    p_revoke.add_argument('key_id', type=int, help='Key id')
    p_revoke.set_defaults(func=cmd_revoke)

    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        args.func(args)


if __name__ == '__main__':
    main()
