#!/usr/bin/env python3
'''
用户管理 CLI：关闭公开注册后，在本机创建用户或重置密码。
Local user management CLI: create users or reset passwords after public
registration is disabled.

用法（在 conda wiki 环境执行）/ Usage (run inside the conda "wiki" env):
    python scripts/manage_users.py list
    python scripts/manage_users.py create --email me@example.com --nickname Pao --admin
    python scripts/manage_users.py passwd --email me@example.com

密码交互输入、不回显；新密码至少 12 位。创建用户时会生成 RSA 密钥对。
Passwords are prompted without echo and must be at least 12 characters.
Creating a user also generates the RSA key pair used for article encryption.
'''
from __future__ import annotations

import argparse
import getpass
import os
import sys

# 让脚本能直接 import src 下的包
# Make the src/ package importable when running this script directly
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

# 用户管理不需要预加载 embedding 模型
# User management does not need the embedding model preloaded
os.environ.setdefault('OPS_WIKI_EMBED_WARMUP', 'false')

from src.ops_wiki.core.app import create_app  # noqa: E402
from src.ops_wiki.core.extensions import db  # noqa: E402
from src.ops_wiki.models import User  # noqa: E402
from src.ops_wiki.services.crypto import generate_key_pair  # noqa: E402
from src.ops_wiki.services.security import password_error  # noqa: E402


def _read_password() -> str:
    password = getpass.getpass('New password: ')
    confirm = getpass.getpass('Confirm password: ')
    if password != confirm:
        print('错误：两次输入不一致', file=sys.stderr)
        sys.exit(1)
    return password


def _validate_password(password: str, min_length: int) -> None:
    error = password_error(password, min_length)
    if error:
        print(f'错误：{error}', file=sys.stderr)
        sys.exit(1)


def cmd_list(_args) -> int:
    users = User.query.order_by(User.id).all()
    if not users:
        print('（没有用户）')
        return 0
    print(f'{"ID":>4}  {"ADMIN":<5} {"ACTIVE":<6} EMAIL / NICKNAME')
    for user in users:
        print(
            f'{user.id:>4}  {str(bool(user.is_admin)):<5} '
            f'{str(bool(user.is_active)):<6} {user.email} / {user.nickname or "-"}'
        )
    return 0


def cmd_create(args) -> int:
    email = args.email.strip()
    if not email or '@' not in email:
        print('错误：邮箱格式不正确', file=sys.stderr)
        return 1
    if User.query.filter_by(email=email).first():
        print(f'错误：邮箱已存在: {email}', file=sys.stderr)
        return 1

    password = args.password or _read_password()
    _validate_password(password, args.min_password_length)

    is_first = User.query.count() == 0
    is_admin = bool(args.admin or is_first)
    is_active = not args.inactive

    user = User(email=email, nickname=(args.nickname or '').strip())
    user.set_password(password)
    user.is_admin = is_admin
    user.is_active = is_active
    private_pem, public_pem = generate_key_pair()
    user.rsa_public_key = public_pem
    user.rsa_private_key = private_pem

    db.session.add(user)
    db.session.commit()
    print(
        f'已创建用户 id={user.id} email={user.email} '
        f'admin={user.is_admin} active={user.is_active}'
    )
    return 0


def cmd_passwd(args) -> int:
    email = args.email.strip()
    user = User.query.filter_by(email=email).first()
    if user is None:
        print(f'错误：用户不存在: {email}', file=sys.stderr)
        return 1

    password = args.password or _read_password()
    _validate_password(password, args.min_password_length)
    user.set_password(password)
    db.session.commit()
    print(f'已更新密码: {user.email}')
    print('提示：已有 session 仍可能在有效期内；如怀疑泄露，请同时轮换 OPS_WIKI_SECRET_KEY 并重启。')
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--min-password-length', type=int,
        default=int(os.environ.get('OPS_WIKI_MIN_PASSWORD_LENGTH', '12')),
    )
    sub = parser.add_subparsers(dest='command', required=True)

    p_list = sub.add_parser('list', help='list users')
    p_list.set_defaults(func=cmd_list)

    p_create = sub.add_parser('create', help='create a user')
    p_create.add_argument('--email', required=True)
    p_create.add_argument('--nickname', default='')
    p_create.add_argument('--admin', action='store_true')
    p_create.add_argument('--inactive', action='store_true')
    p_create.add_argument('--password', help='prefer the interactive prompt instead')
    p_create.set_defaults(func=cmd_create)

    p_passwd = sub.add_parser('passwd', help='reset a user password')
    p_passwd.add_argument('--email', required=True)
    p_passwd.add_argument('--password', help='prefer the interactive prompt instead')
    p_passwd.set_defaults(func=cmd_passwd)

    args = parser.parse_args()
    app = create_app()
    with app.app_context():
        return args.func(args)


if __name__ == '__main__':
    raise SystemExit(main())
