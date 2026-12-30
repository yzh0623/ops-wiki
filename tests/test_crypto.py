"""内容加密工具回归：AES-256-GCM + RSA-2048 OAEP 混合加密 roundtrip。"""
from __future__ import annotations

import pytest

from ops_wiki.services.crypto import (
    decrypt_content,
    encrypt_content,
    generate_key_pair,
)


def test_hybrid_encryption_roundtrip():
    private_pem, public_pem = generate_key_pair()
    plaintext = '机密文章内容 secret-1234\n第二行'
    encrypted, wrapped_key = encrypt_content(plaintext, public_pem)

    assert encrypted
    assert wrapped_key
    assert '机密文章内容' not in encrypted
    assert decrypt_content(encrypted, wrapped_key, private_pem) == plaintext


def test_empty_content_roundtrip():
    private_pem, public_pem = generate_key_pair()
    assert encrypt_content('', public_pem) == ('', '')
    assert decrypt_content('', '', private_pem) == ''


def test_wrong_private_key_cannot_decrypt():
    private_a, public_a = generate_key_pair()
    private_b, _public_b = generate_key_pair()
    encrypted, wrapped_key = encrypt_content('secret', public_a)
    with pytest.raises(Exception):
        decrypt_content(encrypted, wrapped_key, private_b)
