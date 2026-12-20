#!/usr/bin/env python3
'''
生成 / 补齐 ops-wiki 的 .env 配置（会话签名密钥）。
Generate or complete the ops-wiki .env configuration (session signing secret).

设计说明 / Design notes:
    - 只使用 Python 标准库，不导入 Flask 应用，因此可以在初始化前运行。
      Standard library only and no Flask import, so it can run before setup.
    - 默认是幂等的：.env 已存在且密钥完整时不改任何内容；缺少密钥时只补密钥。
      Idempotent by default: an existing .env with a secret is untouched; a
      missing secret is filled in without overwriting other settings.
    - --force 轮换 SECRET_KEY。
      --force rotates SECRET_KEY.

示例 / Examples:
    python scripts/init_security_env.py
    python scripts/init_security_env.py --force
'''
from __future__ import annotations

import argparse
import os
import secrets

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
ENV_EXAMPLE = os.path.join(PROJECT_DIR, '.env.example')
DEFAULT_ENV_FILE = os.path.join(PROJECT_DIR, '.env')


def _write_private(path: str, content: str) -> None:
    '''以 0600 权限写入文件（目录不存在时自动创建）。/ Write a file with 0600 mode, creating its directory.'''
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(content)
    finally:
        os.chmod(path, 0o600)


def _template_text() -> str:
    '''读取 .env.example 作为模板；缺失时使用内置最小模板。
    Read .env.example as the template; fall back to a built-in minimal one.'''
    try:
        with open(ENV_EXAMPLE, 'r', encoding='utf-8') as handle:
            return handle.read()
    except OSError:
        return '\n'.join([
            '# Ops Wiki configuration',
            'OPS_WIKI_SECRET_KEY=',
            'OPS_WIKI_HOST=127.0.0.1',
            'OPS_WIKI_PORT=5100',
            'OPS_WIKI_DATA_DIR=./data',
            'OPS_WIKI_COOKIE_SECURE=0',
            '',
        ])


def _set_env_value(text: str, key: str, value: str) -> str:
    '''在 .env 文本中设置或追加一个键，保留其余行与注释。
    Set or append one key in .env text while preserving other lines and comments.'''
    lines = text.splitlines()
    prefix = f'{key}='
    replaced = False
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith('export '):
            stripped = stripped[7:].strip()
        if stripped.startswith(prefix):
            lines[idx] = f'{key}={value}'
            replaced = True
            break
    if not replaced:
        if lines and lines[-1].strip():
            lines.append('')
        lines.append(f'{key}={value}')
    return '\n'.join(lines) + '\n'


def _read_env_value(text: str, key: str) -> str:
    '''读取 .env 文本中的键值（不存在或为空返回空串）。
    Read a key from .env text; return an empty string when missing or blank.'''
    prefix = f'{key}='
    for raw in text.splitlines():
        line = raw.strip()
        if line.startswith('export '):
            line = line[7:].strip()
        if line.startswith(prefix):
            value = line[len(prefix):].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            return value
    return ''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', default=os.environ.get('OPS_WIKI_ENV_FILE', DEFAULT_ENV_FILE))
    parser.add_argument('--force', action='store_true', help='rotate OPS_WIKI_SECRET_KEY in an existing .env')
    args = parser.parse_args()

    env_path = os.path.abspath(args.env_file)
    exists = os.path.exists(env_path)
    old_text = ''
    if exists:
        with open(env_path, 'r', encoding='utf-8') as handle:
            old_text = handle.read()

    text = old_text if exists else _template_text()

    secret_key = _read_env_value(text, 'OPS_WIKI_SECRET_KEY')
    key_changed = False
    if not secret_key or args.force:
        secret_key = secrets.token_hex(32)
        text = _set_env_value(text, 'OPS_WIKI_SECRET_KEY', secret_key)
        key_changed = True

    if text != old_text:
        _write_private(env_path, text)

    if exists and not key_changed:
        print(f'{env_path} already initialised; use --force to rotate secrets.')
        return 0

    print(f'Wrote {env_path} (mode 600)')
    if key_changed:
        print('Generated OPS_WIKI_SECRET_KEY.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
