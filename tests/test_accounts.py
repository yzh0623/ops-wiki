"""账号闭环回归：强制改密、管理员自我保护、别名失效、停用即时失效。"""
from __future__ import annotations

from conftest import login, user_api_key

NEW_ADMIN_PASSWORD = 'NewAdminPass-2026'


def _admin_ready(client):
    assert login(client, 'admin', '123456').status_code == 200
    res = client.post('/api/auth/change-password', json={
        'current_password': '123456',
        'new_password': NEW_ADMIN_PASSWORD,
    })
    assert res.status_code == 200
    return client.get('/api/auth/me').get_json()


def test_bootstrap_admin_forced_password_change(client):
    res = login(client, 'admin', '123456')
    assert res.status_code == 200
    assert res.get_json()['must_change_password'] is True

    # 初始密码账号写入被后端拦截（除改密 / 登出 / 登录）
    blocked = client.post('/api/nodes', json={'title': 'blocked', 'type': 'document'})
    assert blocked.status_code == 403

    weak = client.post('/api/auth/change-password', json={
        'current_password': '123456', 'new_password': 'short'})
    assert weak.status_code == 400
    same_default = client.post('/api/auth/change-password', json={
        'current_password': '123456', 'new_password': '123456'})
    assert same_default.status_code == 400
    same_current = client.post('/api/auth/change-password', json={
        'current_password': '123456', 'new_password': '123456'})
    assert same_current.status_code == 400

    ok = client.post('/api/auth/change-password', json={
        'current_password': '123456', 'new_password': NEW_ADMIN_PASSWORD})
    assert ok.status_code == 200
    assert ok.get_json()['must_change_password'] is False

    created = client.post('/api/nodes', json={'title': 'after change', 'type': 'document'})
    assert created.status_code == 201


def test_admin_self_protection_rules(client):
    me = _admin_ready(client)
    uid = me['id']
    assert client.post(f'/api/admin/users/{uid}/reset-password').status_code == 400
    assert client.post(f'/api/admin/users/{uid}/deactivate').status_code == 400
    assert client.put(f'/api/admin/users/{uid}', json={'is_admin': False}).status_code == 400


def test_admin_alias_disabled_after_binding_email(client):
    me = _admin_ready(client)
    res = client.put(f'/api/admin/users/{me["id"]}', json={'email': 'admin@example.com'})
    assert res.status_code == 200
    assert client.post('/api/auth/logout').status_code == 200

    assert login(client, 'admin', NEW_ADMIN_PASSWORD).status_code == 401
    assert login(client, 'admin@example.com', NEW_ADMIN_PASSWORD).status_code == 200


def test_created_user_provisions_key_and_deactivation_invalidates(app, client):
    me = _admin_ready(client)
    assert me['is_admin'] is True

    created = client.post('/api/admin/users', json={
        'email': 'member@example.com', 'nickname': 'Member'})
    assert created.status_code == 201
    body = created.get_json()
    assert body['must_change_password'] is True
    assert body['has_api_key'] is True
    uid = body['id']

    member_client = app.test_client()
    assert login(member_client, 'member@example.com', '123456').status_code == 200
    assert member_client.get('/api/auth/me').get_json()['must_change_password'] is True
    # 初始密码账号不能写
    assert member_client.post('/api/nodes', json={'title': 'no', 'type': 'document'}).status_code == 403

    member_key = user_api_key(app, 'member@example.com')
    assert member_client.get(
        '/api/auth/me', headers={'X-API-Key': member_key}).status_code == 200

    deactivated = client.post(f'/api/admin/users/{uid}/deactivate')
    assert deactivated.status_code == 200
    # 停用后 Session 与 API Key 立即失效
    assert member_client.get('/api/auth/me').status_code == 401
    assert member_client.get(
        '/api/auth/me', headers={'X-API-Key': member_key}).status_code == 401
