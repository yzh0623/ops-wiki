"""AI 供应商配置、润色 / 校验 / 选中润色回归（mock OpenAI 与搜索，不访问外部网络）。"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from conftest import login, user_api_key
from ops_wiki.services import ai_provider


class _FakeCompletions:
    def __init__(self, contents, stream_chunks=None):
        self.contents = list(contents)
        self.stream_chunks = list(stream_chunks or [])
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if kwargs.get('stream'):
            return iter([
                SimpleNamespace(choices=[SimpleNamespace(
                    delta=SimpleNamespace(content=chunk))])
                for chunk in self.stream_chunks
            ])
        content = self.contents.pop(0) if self.contents else '{}'
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))]
        )


class _FakeClient:
    def __init__(self, contents=None, stream_chunks=None):
        self.completions = _FakeCompletions(contents or [], stream_chunks)
        self.chat = SimpleNamespace(completions=self.completions)


def _parse_sse(text: str) -> list[dict]:
    events = []
    for line in text.splitlines():
        if not line.startswith('data:'):
            continue
        payload = line[5:].strip()
        if payload:
            events.append(json.loads(payload))
    return events


def _configure(client, monkeypatch):
    monkeypatch.setattr(ai_provider, '_host_is_public', lambda _host: True)
    res = client.put('/api/ai/config', json={
        'url': 'https://provider.example/v1',
        'apikey': 'sk-test-secret-key-1234567890',
        'model': 'test-model',
        'max_tokens': 2048,
    })
    assert res.status_code == 200, res.get_json()


def _setup_owner(client, make_user, monkeypatch, email='ai@example.com'):
    monkeypatch.setattr(ai_provider, '_host_is_public', lambda _host: True)
    make_user(email)
    assert login(client, email).status_code == 200
    created = client.post('/api/nodes', json={'title': 'AI Doc', 'type': 'document'})
    assert created.status_code == 201
    node_id = created.get_json()['id']
    _configure(client, monkeypatch)
    return node_id


def test_ai_config_encrypted_meta_only_and_per_user_isolated(app, client, make_user, monkeypatch):
    monkeypatch.setattr(ai_provider, '_host_is_public', lambda _host: True)
    make_user('owner-a@example.com')
    assert login(client, 'owner-a@example.com').status_code == 200

    initial = client.get('/api/ai/config')
    assert initial.status_code == 200
    assert initial.get_json()['configured'] is False

    _configure(client, monkeypatch)
    got = client.get('/api/ai/config')
    assert got.status_code == 200
    body = got.get_json()
    assert body['configured'] is True
    assert body['has_apikey'] is True
    assert body['url'] == 'https://provider.example/v1'
    assert body['model'] == 'test-model'
    assert body['max_tokens'] == 4096
    assert 'sk-test-secret' not in json.dumps(body)

    with app.app_context():
        from ops_wiki.models import AiProviderConfig, User
        from ops_wiki.services.crypto import decrypt_content
        user = User.query.filter_by(email='owner-a@example.com').first()
        row = AiProviderConfig.query.filter_by(user_id=user.id).first()
        assert row is not None
        assert 'sk-test-secret' not in (row.api_key_ciphertext or '')
        assert 'sk-test-secret' not in (row.api_key_wrapped or '')
        plain = decrypt_content(
            row.api_key_ciphertext, row.api_key_wrapped, user.rsa_private_key)
        assert plain == 'sk-test-secret-key-1234567890'
        old_cipher = row.api_key_ciphertext
        old_wrapped = row.api_key_wrapped

    # 更新时留空 apikey 保留原密文
    updated = client.put('/api/ai/config', json={
        'url': 'https://provider2.example/v1',
        'apikey': '',
        'model': 'model-2',
    })
    assert updated.status_code == 200
    with app.app_context():
        from ops_wiki.models import AiProviderConfig
        row = AiProviderConfig.query.first()
        assert row.api_key_ciphertext == old_cipher
        assert row.api_key_wrapped == old_wrapped
        assert row.url == 'https://provider2.example/v1'
        assert row.model == 'model-2'

    # 另一个租户（用户）看不到前一个用户的配置
    make_user('owner-b@example.com')
    other = app.test_client()
    assert login(other, 'owner-b@example.com').status_code == 200
    assert other.get('/api/ai/config').get_json()['configured'] is False


def test_ai_config_validation_and_api_key_rejected(app, client, make_user, monkeypatch):
    make_user('v@example.com')
    assert login(client, 'v@example.com').status_code == 200

    # 首次保存必须提供 apikey
    missing_key = client.put('/api/ai/config', json={
        'url': 'https://provider.example/v1', 'apikey': '', 'model': 'm', 'max_tokens': 100})
    assert missing_key.status_code == 400

    # 内网地址（SSRF 防护）被拒绝
    private_url = client.put('/api/ai/config', json={
        'url': 'http://127.0.0.1:8000/v1', 'apikey': 'k', 'model': 'm', 'max_tokens': 100})
    assert private_url.status_code == 400

    invalid_scheme = client.put('/api/ai/config', json={
        'url': 'ftp://provider.example/v1', 'apikey': 'k', 'model': 'm', 'max_tokens': 100})
    assert invalid_scheme.status_code == 400

    monkeypatch.setattr(ai_provider, '_host_is_public', lambda _host: True)
    empty_model = client.put('/api/ai/config', json={
        'url': 'https://provider.example/v1', 'apikey': 'k', 'model': '  '})
    assert empty_model.status_code == 400
    # max_tokens 不再由界面/请求设置，传了也会被忽略并采用 .env 默认值
    saved = client.put('/api/ai/config', json={
        'url': 'https://provider.example/v1', 'apikey': 'k',
        'model': 'm', 'max_tokens': 0})
    assert saved.status_code == 200
    assert saved.get_json()['max_tokens'] == 4096

    # API Key 鉴权不可访问 AI 配置（GET 也拒绝）
    key = user_api_key(app, 'v@example.com')
    api_client = app.test_client()
    res = api_client.get('/api/ai/config', headers={'X-API-Key': key})
    assert res.status_code == 403
    res = api_client.put('/api/ai/config', json={}, headers={'X-API-Key': key})
    assert res.status_code == 403


def test_ai_polish_blocks_and_permissions(app, client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient([
        json.dumps({'items': [
            {'index': 0, 'revised': '润色第一段。'},
            {'index': 2, 'revised': '润色第三段。'},
        ]}, ensure_ascii=False),
    ])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)

    res = client.post('/api/ai/polish', json={
        'node_id': node_id,
        'blocks': ['第一段。', '', '第三段。'],
    })
    assert res.status_code == 200
    data = res.get_json()
    assert [item['index'] for item in data['items']] == [0, 2]
    assert data['items'][0]['original'] == '第一段。'
    assert data['items'][0]['revised'] == '润色第一段。'
    assert data['items'][1]['revised'] == '润色第三段。'

    call = fake.chat.completions.calls[0]
    assert call['model'] == 'test-model'
    assert call['max_tokens'] == 4096
    assert any('第一段' in str(m.get('content')) for m in call['messages'])

    # API Key 不可调用 AI 动作
    owner_key = user_api_key(app, 'ai@example.com')
    api_client = app.test_client()
    assert api_client.post(
        '/api/ai/polish',
        json={'node_id': node_id, 'blocks': ['x']},
        headers={'X-API-Key': owner_key},
    ).status_code == 403

    # 非所有者不可调用
    make_user('intruder@example.com')
    other = app.test_client()
    assert login(other, 'intruder@example.com').status_code == 200
    assert other.post(
        '/api/ai/polish', json={'node_id': node_id, 'blocks': ['x']}
    ).status_code == 403


def test_ai_locked_article_rejected(client, make_user, monkeypatch):
    monkeypatch.setattr(ai_provider, '_host_is_public', lambda _host: True)
    make_user('lock-ai@example.com')
    assert login(client, 'lock-ai@example.com').status_code == 200
    parent = client.post('/api/nodes', json={'title': 'Parent', 'type': 'document'})
    parent_id = parent.get_json()['id']
    locked = client.post('/api/nodes', json={
        'title': 'Locked AI', 'type': 'article', 'parent_id': parent_id,
        'is_locked': True, 'lock_password': 'lock-secret-1234',
    })
    assert locked.status_code == 201
    article_id = locked.get_json()['id']
    _configure(client, monkeypatch)

    res = client.post('/api/ai/polish', json={
        'node_id': article_id, 'blocks': ['内容']})
    assert res.status_code == 403
    res = client.post('/api/ai/polish-selection', json={
        'node_id': article_id, 'text': '内容'})
    assert res.status_code == 403


def test_ai_verify_citations_reordered_and_evidence(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient([
        json.dumps({'queries': ['Python 语言', '水分']}, ensure_ascii=False),
        json.dumps({'items': [
            {'index': 0, 'revised': '事实A[[S2]]与事实B[[S1]][[S2]]。'},
        ]}, ensure_ascii=False),
    ])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)

    calls = []

    def fake_search(query, limit=3):
        calls.append((query, limit))
        return [
            {'title': 'Source One', 'url': 'https://source.example/1', 'snippet': 's1'},
            {'title': 'Source Two', 'url': 'https://source.example/2', 'snippet': 's2'},
        ]

    monkeypatch.setattr(ai_provider.web_search, 'search_web', fake_search)

    res = client.post('/api/ai/verify', json={
        'node_id': node_id, 'blocks': ['原文内容。']})
    assert res.status_code == 200
    body = res.get_json()
    assert body['items'][0]['revised'] == '事实A[E1]与事实B[E2][E1]。'
    evidence = body['evidence']
    assert [e['code'] for e in evidence] == ['E1', 'E2']
    assert evidence[0]['title'] == 'Source Two'
    assert evidence[0]['url'] == 'https://source.example/2'
    assert evidence[1]['title'] == 'Source One'
    assert '[E1]' in body['evidence_markdown']
    assert 'https://source.example/2' in body['evidence_markdown']
    assert len(calls) >= 1


def test_ai_verify_search_failure_returns_error(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient([json.dumps({'queries': ['q1']})])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)
    monkeypatch.setattr(
        ai_provider.web_search, 'search_web',
        lambda _query, limit=3: [],
    )
    res = client.post('/api/ai/verify', json={
        'node_id': node_id, 'blocks': ['原文内容。']})
    assert res.status_code == 502


def test_ai_polish_selection_and_validation(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient([json.dumps({'revised': '润色后的文字'}, ensure_ascii=False)])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)

    res = client.post('/api/ai/polish-selection', json={
        'node_id': node_id, 'text': '原始文字'})
    assert res.status_code == 200
    assert res.get_json()['text'] == '润色后的文字'
    assert fake.chat.completions.calls[0]['max_tokens'] == 4096

    empty = client.post('/api/ai/polish-selection', json={
        'node_id': node_id, 'text': '   '})
    assert empty.status_code == 400
    too_long = client.post('/api/ai/polish-selection', json={
        'node_id': node_id, 'text': 'x' * 4001})
    assert too_long.status_code == 400


def test_ai_rate_limit(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient([
        json.dumps({'revised': 'ok'}, ensure_ascii=False) for _ in range(12)
    ])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)
    for _ in range(10):
        res = client.post('/api/ai/polish-selection', json={
            'node_id': node_id, 'text': '原文'})
        assert res.status_code == 200
    limited = client.post('/api/ai/polish-selection', json={
        'node_id': node_id, 'text': '原文'})
    assert limited.status_code == 429
    assert 'Retry-After' in limited.headers


def test_ai_invalid_json_response_returns_502(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient(['not a json response'])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)
    res = client.post('/api/ai/polish', json={
        'node_id': node_id, 'blocks': ['原文']})
    assert res.status_code == 502


def test_ai_config_env_reasoning_and_context_window(monkeypatch):
    from ops_wiki.core.config import Config

    row = SimpleNamespace(model='m', max_tokens=2048)
    kwargs = ai_provider._chat_kwargs(row, [], False)
    assert kwargs['reasoning_effort'] == 'high'
    assert kwargs['max_tokens'] == 4096
    kwargs_stream = ai_provider._chat_kwargs(row, [], True)
    assert kwargs_stream['stream'] is True
    assert kwargs_stream['reasoning_effort'] == 'high'

    monkeypatch.setattr(Config, 'AI_CONTEXT_WINDOW', 500000)
    monkeypatch.setattr(Config, 'AI_MAX_TOKENS', 200000)
    assert ai_provider._context_window() == 500000
    assert ai_provider._default_max_tokens() == 200000

    # max_tokens 超过上下文窗口时被钳制到上下文窗口
    monkeypatch.setattr(Config, 'AI_MAX_TOKENS', 600000)
    assert ai_provider._default_max_tokens() == 500000

    monkeypatch.setattr(Config, 'AI_REASONING_EFFORT', '')
    kwargs = ai_provider._chat_kwargs(row, [], True)
    assert 'reasoning_effort' not in kwargs
    assert kwargs['stream'] is True


def test_ai_stream_polish_sse(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient(stream_chunks=[
        '<<<BLOCK 0>>>\n润色',
        '后的第一段。\n',
        '<<<END>>>',
    ])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)

    res = client.post('/api/ai/polish', json={
        'node_id': node_id,
        'blocks': ['第一段。'],
        'stream': True,
    })
    assert res.status_code == 200
    assert 'text/event-stream' in res.headers.get('Content-Type', '')
    events = _parse_sse(res.get_data(as_text=True))
    types = [e['type'] for e in events]
    assert 'block_start' in types
    assert 'delta' in types
    assert 'block_end' in types
    assert types[-1] == 'done'
    end = next(e for e in events if e['type'] == 'block_end')
    assert end['index'] == 0
    assert end['revised'] == '润色后的第一段。'
    call = fake.chat.completions.calls[0]
    assert call['stream'] is True
    assert call['reasoning_effort'] == 'high'
    assert call['max_tokens'] == 4096


def test_ai_stream_selection_sse(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient(stream_chunks=['润色', '后的文本'])
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)

    res = client.post('/api/ai/polish-selection', json={
        'node_id': node_id,
        'text': '原始文本',
        'stream': True,
    })
    assert res.status_code == 200
    events = _parse_sse(res.get_data(as_text=True))
    deltas = ''.join(e['text'] for e in events if e['type'] == 'delta')
    assert deltas == '润色后的文本'
    assert events[-1]['type'] == 'done'


def test_ai_stream_verify_sse_with_citations(client, make_user, monkeypatch):
    node_id = _setup_owner(client, make_user, monkeypatch)
    fake = _FakeClient(
        contents=[json.dumps({'queries': ['Python']}, ensure_ascii=False)],
        stream_chunks=[
            '<<<BLOCK 0>>>\n事实A[[S2]]',
            '与事实B[[S1]]。\n<<<END>>>',
        ],
    )
    monkeypatch.setattr(ai_provider, '_get_client', lambda _user, _row: fake)
    monkeypatch.setattr(
        ai_provider.web_search, 'search_web',
        lambda _query, limit=3: [
            {'title': 'Source One', 'url': 'https://source.example/1', 'snippet': 's1'},
            {'title': 'Source Two', 'url': 'https://source.example/2', 'snippet': 's2'},
        ],
    )
    res = client.post('/api/ai/verify', json={
        'node_id': node_id,
        'blocks': ['原文内容。'],
        'stream': True,
    })
    assert res.status_code == 200
    events = _parse_sse(res.get_data(as_text=True))
    assert any(e['type'] == 'status' and e.get('stage') == 'searching' for e in events)
    end = next(e for e in events if e['type'] == 'block_end')
    assert end['revised'] == '事实A[E1]与事实B[E2]。'
    evidence_event = next(e for e in events if e['type'] == 'evidence')
    assert [item['code'] for item in evidence_event['evidence']] == ['E1', 'E2']
    assert evidence_event['evidence'][0]['title'] == 'Source Two'
    assert events[-1]['type'] == 'done'
