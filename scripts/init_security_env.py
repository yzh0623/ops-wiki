#!/usr/bin/env python3
"""Generate the ops-wiki security environment (.env) and TOTP setup file.

This script intentionally uses only the Python standard library and does not
import the Flask app, so it can run before SECRET_KEY exists.

Example:
    conda run -n wiki python scripts/init_security_env.py --account yzh0623@outlook.com
"""
from __future__ import annotations

import argparse
import base64
import os
import secrets
from urllib.parse import quote

PROJECT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
DEFAULT_LOG_DIR = '/Users/paohe/Documents/logs/ops-wiki'


def generate_totp_secret() -> str:
    """Return a base32 TOTP secret (160 bits, no padding)."""
    return base64.b32encode(secrets.token_bytes(20)).decode('ascii').rstrip('=')


def provisioning_uri(secret: str, account: str, issuer: str) -> str:
    label = quote(f'{issuer}:{account}', safe='')
    return (
        f'otpauth://totp/{label}?secret={secret}'
        f'&issuer={quote(issuer, safe="")}&algorithm=SHA1&digits=6&period=30'
    )


def _write_private(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(content)
    finally:
        os.chmod(path, 0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', default=os.path.join(PROJECT_DIR, '.env'))
    parser.add_argument('--log-dir', default=os.environ.get('LOG_DIR', DEFAULT_LOG_DIR))
    parser.add_argument('--account', default='owner', help='label used in the otpauth URI')
    parser.add_argument('--issuer', default='OpsWiki')
    parser.add_argument('--force', action='store_true', help='overwrite an existing .env')
    args = parser.parse_args()

    env_path = os.path.abspath(args.env_file)
    if os.path.exists(env_path) and not args.force:
        print(f'{env_path} already exists; use --force to rotate secrets.')
        return 1

    secret_key = secrets.token_hex(32)
    totp_secret = generate_totp_secret()
    env_content = '\n'.join([
        '# ops-wiki local security configuration (never commit this file)',
        f'OPS_WIKI_SECRET_KEY={secret_key}',
        f'OPS_WIKI_TOTP_SECRET={totp_secret}',
        f'OPS_WIKI_TOTP_ISSUER={args.issuer}',
        'OPS_WIKI_ALLOW_REGISTRATION=0',
        'OPS_WIKI_COOKIE_SECURE=1',
        'OPS_WIKI_TRUST_PROXY=1',
        'OPS_WIKI_TUNNEL=1',
        'OPS_WIKI_MAX_UPLOAD_MB=64',
        'OPS_WIKI_SESSION_HOURS=12',
        'OPS_WIKI_MIN_PASSWORD_LENGTH=12',
        'OPS_WIKI_HSTS=0',
        '',
    ])
    _write_private(env_path, env_content)

    setup_path = os.path.join(args.log_dir, 'totp-setup.txt')
    uri = provisioning_uri(totp_secret, args.account, args.issuer)
    setup_content = '\n'.join([
        'OpsWiki TOTP setup',
        '==================',
        'Add this URI to Google Authenticator / Authy / 1Password,',
        'or enter the base32 secret manually.',
        '',
        f'Account: {args.account}',
        f'Issuer:  {args.issuer}',
        f'Secret:  {totp_secret}',
        '',
        f'URI: {uri}',
        '',
        'If you lose the authenticator, remove OPS_WIKI_TOTP_SECRET from',
        f'{env_path} and restart the service locally.',
        '',
    ])
    _write_private(setup_path, setup_content)
    os.chmod(args.log_dir, 0o700)

    print(f'Wrote {env_path} (mode 600)')
    print(f'Wrote {setup_path} (mode 600)')
    print('Add the URI in that file to your authenticator before logging in.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
