"""只读 API Key 体系回归（对应宪法 §2.6 的自动化子集）。"""
from __future__ import annotations


def test_valid_key_get_allowed(client, admin_key):
    headers = {'X-API-Key': admin_key}
    me = client.get('/api/auth/me', headers=headers)
    assert me.status_code == 200
    body = me.get_json()
    assert body['is_admin'] is True
    assert body['email'] == ''

    nodes = client.get('/api/nodes?flat=true', headers=headers)
    assert nodes.status_code == 200
    assert isinstance(nodes.get_json()['nodes'], list)


def test_bearer_header_authenticates(client, admin_key):
    res = client.get(
        '/api/auth/me',
        headers={'Authorization': f'Bearer {admin_key}'},
    )
    assert res.status_code == 200


def test_key_cannot_write_any_method(client, admin_key):
    headers = {'X-API-Key': admin_key}
    for method, path in (
        ('post', '/api/nodes'),
        ('put', '/api/nodes/1'),
        ('delete', '/api/nodes/1'),
        ('patch', '/api/nodes/1'),
        ('put', '/api/nodes/1/read-position'),
        ('post', '/api/images/upload'),
        ('post', '/api/admin/users'),
    ):
        res = getattr(client, method)(
            path, json={'title': 'x', 'type': 'document'}, headers=headers)
        assert res.status_code == 403, (method, path, res.status_code)


def test_missing_or_invalid_key_is_unauthorized(client):
    assert client.get('/api/auth/me').status_code == 401
    assert client.get('/api/nodes?flat=true').status_code == 401
    assert client.get(
        '/api/auth/me', headers={'X-API-Key': 'owk_invalid_key_value'}
    ).status_code == 401


def test_api_key_cannot_read_images(client, admin_key):
    res = client.get('/images/not-exist.png', headers={'X-API-Key': admin_key})
    assert res.status_code == 403
