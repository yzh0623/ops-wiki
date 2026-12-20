#!/usr/bin/env python3
'''
下载语义检索使用的本地 embedding 模型（默认 Qwen3-Embedding-0.6B）。
Download the local embedding model used by semantic search (default
Qwen3-Embedding-0.6B).

用法 / Usage:
    ./run.sh model
    python scripts/download_model.py
    python scripts/download_model.py --repo BAAI/bge-large-zh-v1.5
    python scripts/download_model.py --mirror https://hf-mirror.com

说明 / Notes:
    - 模型目录取自配置：OPS_WIKI_EMBED_MODEL，留空时为 <OPS_WIKI_DATA_DIR>/models/embedding。
      Target comes from OPS_WIKI_EMBED_MODEL, or <OPS_WIKI_DATA_DIR>/models/embedding.
    - 向量表固定为 1024 维，因此只接受 hidden_size=1024 的模型。
      The vector table is fixed at 1024 dimensions, so only 1024-d models work.
    - 网络受限时可用 --mirror 指定 Hugging Face 镜像（等价于设置 HF_ENDPOINT）。
      Behind a restricted network, use --mirror (same as setting HF_ENDPOINT).
'''
from __future__ import annotations

import argparse
import json
import os
import sys

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DEFAULT_REPO = 'Qwen/Qwen3-Embedding-0.6B'


def _load_env_file(path: str) -> None:
    '''读取 .env 到环境变量（不覆盖已有变量）。/ Load .env into env vars without overriding existing ones.'''
    if not os.path.isfile(path):
        return
    with open(path, 'r', encoding='utf-8') as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:].strip()
            if '=' not in line:
                continue
            key, value = line.split('=', 1)
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)


def _resolve_path(value: str) -> str:
    '''相对路径按项目根目录解析。/ Resolve relative paths against the project root.'''
    value = os.path.expanduser((value or '').strip())
    if not value:
        return ''
    if os.path.isabs(value):
        return os.path.normpath(value)
    return os.path.normpath(os.path.join(PROJECT_DIR, value))


def resolve_target() -> str:
    '''按配置解析模型目录。/ Resolve the model directory from configuration.'''
    explicit = os.environ.get('OPS_WIKI_EMBED_MODEL', '').strip()
    if explicit:
        return _resolve_path(explicit)
    data_dir = _resolve_path(os.environ.get('OPS_WIKI_DATA_DIR') or 'data')
    return os.path.join(data_dir, 'models', 'embedding')


def check_hidden_size(target: str, expected: int = 1024) -> bool:
    '''检查下载后的模型维度是否与向量表一致。/ Verify the model dimension matches the vector table.'''
    config_path = os.path.join(target, 'config.json')
    try:
        with open(config_path, 'r', encoding='utf-8') as handle:
            config = json.load(handle)
    except (OSError, ValueError):
        return True
    hidden = config.get('hidden_size') or config.get('d_model')
    if hidden and int(hidden) != expected:
        print(f'错误 / Error: model hidden_size={hidden}, expected {expected}', file=sys.stderr)
        return False
    return True


def main() -> int:
    _load_env_file(os.environ.get('OPS_WIKI_ENV_FILE', os.path.join(PROJECT_DIR, '.env')))
    parser = argparse.ArgumentParser(description='Download the Ops Wiki embedding model')
    parser.add_argument(
        '--repo',
        default=os.environ.get('OPS_WIKI_EMBED_REPO', DEFAULT_REPO),
        help='Hugging Face repo id (default: %(default)s)',
    )
    parser.add_argument('--model-dir', default=resolve_target(), help='target directory')
    parser.add_argument('--mirror', default='', help='optional Hugging Face endpoint, e.g. https://hf-mirror.com')
    parser.add_argument('--force', action='store_true', help='re-download even if the model exists')
    args = parser.parse_args()

    target = _resolve_path(args.model_dir)
    if os.path.isfile(os.path.join(target, 'config.json')) and not args.force:
        if not check_hidden_size(target):
            return 1
        print(f'模型已存在 / Model already present: {target}')
        return 0

    if args.mirror:
        os.environ['HF_ENDPOINT'] = args.mirror

    try:
        from huggingface_hub import snapshot_download
    except ImportError:
        print('错误 / Error: huggingface_hub is not installed; run ./run.sh setup first.', file=sys.stderr)
        return 1

    os.makedirs(target, exist_ok=True)
    print(f'开始下载 / Downloading {args.repo} -> {target}')
    try:
        snapshot_download(repo_id=args.repo, local_dir=target)
    except Exception as exc:
        print(f'下载失败 / Download failed: {exc}', file=sys.stderr)
        print('提示 / Hint: try --mirror https://hf-mirror.com or set OPS_WIKI_EMBED_REPO.', file=sys.stderr)
        return 1

    if not check_hidden_size(target):
        return 1
    print(f'完成 / Done: {target}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
