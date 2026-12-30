"""文档保护、锁定文章与阅读位置回归（对应宪法 §2.3–§2.6、§3）。"""
from __future__ import annotations

from conftest import login, user_api_key


def _create_node(client, title, parent_id=None, node_type='document', **extra):
    payload = {'title': title, 'type': node_type}
    if parent_id is not None:
        payload['parent_id'] = parent_id
    payload.update(extra)
    res = client.post('/api/nodes', json=payload)
    assert res.status_code == 201, res.get_json()
    return res.get_json()['id']


def test_document_protection_hides_subtree_and_revokes_grants(app, client, make_user):
    owner_id = make_user('owner@example.com')
    other_id = make_user('other@example.com')
    assert owner_id and other_id

    owner_client = client
    assert login(owner_client, 'owner@example.com').status_code == 200
    parent_id = _create_node(owner_client, 'ProtectedParent')
    child_id = _create_node(owner_client, 'ProtectedChild', parent_id=parent_id)

    # 先分享子节点给 other（历史授权）
    shared = owner_client.post(
        f'/api/nodes/{child_id}/share', json={'grantee_id': other_id})
    assert shared.status_code == 200

    other_client = app.test_client()
    assert login(other_client, 'other@example.com').status_code == 200
    assert other_client.get(f'/api/nodes/{child_id}').status_code == 200

    # 开启父节点文档保护：自动收回历史授权
    protected = owner_client.put(
        f'/api/nodes/{parent_id}', json={'api_hidden': True})
    assert protected.status_code == 200

    # 非所有者即使有历史授权也不可见、不可读
    assert other_client.get(f'/api/nodes/{child_id}').status_code == 404
    other_list = other_client.get('/api/nodes?flat=true').get_json()['nodes']
    assert all(n['id'] not in (parent_id, child_id) for n in other_list)

    # 所有者 Web 端可正常读写
    assert owner_client.get(f'/api/nodes/{parent_id}').status_code == 200
    assert owner_client.get(f'/api/nodes/{child_id}').status_code == 200

    # API Key 视角：无 Session Cookie 的独立 client，列表隐藏、详情 403、标题搜索排除
    owner_key = user_api_key(app, 'owner@example.com')
    api_client = app.test_client()
    headers = {'X-API-Key': owner_key}
    api_list = api_client.get('/api/nodes?flat=true', headers=headers)
    assert api_list.status_code == 200
    assert all(n['id'] not in (parent_id, child_id) for n in api_list.get_json()['nodes'])
    assert api_client.get(f'/api/nodes/{parent_id}', headers=headers).status_code == 403
    assert api_client.get(f'/api/nodes/{child_id}', headers=headers).status_code == 403
    api_search = api_client.get('/api/nodes/search?q=Protected', headers=headers)
    assert api_search.status_code == 200
    assert api_search.get_json()['nodes'] == []

    # 受保护节点禁止分享 / 批量授权 / 转让；撤销授权仍允许
    assert owner_client.post(
        f'/api/nodes/{parent_id}/share', json={'grantee_id': other_id}).status_code == 403
    assert owner_client.post('/api/nodes/batch-authorize', json={
        'node_ids': [parent_id], 'user_ids': [other_id], 'is_active': True,
    }).status_code == 403
    assert owner_client.post('/api/nodes/batch-authorize', json={
        'node_ids': [parent_id], 'user_ids': [other_id], 'is_active': False,
    }).status_code == 200
    assert owner_client.post(
        f'/api/nodes/{parent_id}/transfer', json={
            'new_owner_id': other_id, 'recursive': True}).status_code == 403


def test_locked_article_hidden_from_api(app, client, make_user):
    make_user('lockowner@example.com')
    assert login(client, 'lockowner@example.com').status_code == 200

    parent_id = _create_node(client, 'LockFolder')
    article_id = _create_node(
        client, 'LockedArticle', parent_id=parent_id, node_type='article',
        is_locked=True, lock_password='lock-secret-1234')

    owner_key = user_api_key(app, 'lockowner@example.com')
    api_client = app.test_client()
    headers = {'X-API-Key': owner_key}
    assert api_client.get(f'/api/nodes/{article_id}', headers=headers).status_code == 403
    search = api_client.get('/api/nodes/search?q=LockedArticle', headers=headers)
    assert search.status_code == 200
    assert all(n['id'] != article_id for n in search.get_json()['nodes'])

    # Web 所有者获取详情时不含明文且 locked=True
    detail = client.get(f'/api/nodes/{article_id}')
    assert detail.status_code == 200
    body = detail.get_json()
    assert body['locked'] is True
    assert body['content'] == ''


def test_read_position_web_only(app, client, make_user, admin_key):
    make_user('reader@example.com')
    assert login(client, 'reader@example.com').status_code == 200
    node_id = _create_node(client, 'Readable')

    saved = client.put(f'/api/nodes/{node_id}/read-position', json={'scroll_top': 321})
    assert saved.status_code == 200
    detail = client.get(f'/api/nodes/{node_id}').get_json()
    assert detail['read_position'] == 321

    # API Key 写阅读位置被只读守卫 403（无 Session 的独立 client）
    api_client = app.test_client()
    api_res = api_client.put(
        f'/api/nodes/{node_id}/read-position',
        json={'scroll_top': 10},
        headers={'X-API-Key': admin_key},
    )
    assert api_res.status_code == 403
