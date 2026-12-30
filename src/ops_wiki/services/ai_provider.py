'''
AI 供应商服务：按用户保存加密配置，并通过 OpenAI SDK 调用推理接口。
AI provider service: per-user encrypted configuration and inference via the
OpenAI SDK.

支持能力 / Capabilities:
    - 配置加密存取：url / apikey / model / max_tokens（apikey 用用户 RSA 公钥加密）
    - 全文润色：按块润色并返回原文块索引映射（支持流式）
    - 全文校验：LLM 拆解检索词 → Bing 网页搜索 → LLM 修订并内联引用编码（支持流式）
    - 选中文字润色（支持流式）
    - reasoning_effort 与 context window 由 .env 配置
'''
from __future__ import annotations

import json
import logging
import re
from types import SimpleNamespace
from urllib.parse import urlparse

from ..core.config import Config
from ..core.extensions import db
from ..models import AiProviderConfig
from . import web_search
from .crypto import decrypt_content, encrypt_content
from .i18n import lang
from .remote_images import _host_is_public as _remote_host_is_public

logger = logging.getLogger(__name__)

DEFAULT_MAX_TOKENS = 131072
MIN_CONTEXT_WINDOW = 4096
REQUEST_TIMEOUT = 90
MAX_BLOCKS = 2000
MAX_SELECTION_CHARS = 4000
MAX_SEARCH_QUERIES = 8
MAX_SEARCH_SOURCES = 12
MAX_QUERY_LENGTH = 200

_TOKEN_RE = re.compile(r'\[\[\s*(S\d+)\s*\]\]', re.I)
_MARKER_RE = re.compile(r'<<<\s*BLOCK\s+(\d+)\s*>>>|<<<\s*END\s*>>>', re.I)


class AiProviderError(Exception):
    '''AI 功能错误（中文消息，交给 i18n 出口翻译）。'''

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


def _host_is_public(hostname: str) -> bool:
    '''可替换的 SSRF 校验包装（便于测试 mock）。'''
    return _remote_host_is_public(hostname)


def _context_window() -> int:
    try:
        value = int(getattr(Config, 'AI_CONTEXT_WINDOW', 1000000))
    except (TypeError, ValueError):
        value = 1000000
    return max(MIN_CONTEXT_WINDOW, value)


def _reasoning_effort() -> str:
    return str(getattr(Config, 'AI_REASONING_EFFORT', '') or '').strip()


def _default_max_tokens() -> int:
    '''最大输出 token 仅由 .env 配置，并受上下文窗口约束。'''
    try:
        value = int(getattr(Config, 'AI_MAX_TOKENS', DEFAULT_MAX_TOKENS))
    except (TypeError, ValueError):
        value = DEFAULT_MAX_TOKENS
    value = max(1, value)
    return min(value, _context_window())


def _row_info(row: AiProviderConfig) -> SimpleNamespace:
    '''流式响应期间使用的纯数据对象，避免依赖请求结束后的 DB session。'''
    return SimpleNamespace(
        model=row.model,
        max_tokens=_default_max_tokens(),
    )


def _validate_url(url: str) -> str:
    value = (url or '').strip()
    if not value:
        raise AiProviderError('AI URL 不能为空')
    if len(value) > 500:
        raise AiProviderError('AI 地址不合法')
    try:
        parsed = urlparse(value)
    except Exception:
        raise AiProviderError('AI 地址不合法')
    if parsed.scheme not in ('http', 'https'):
        raise AiProviderError('AI 地址不合法')
    if not parsed.netloc or not parsed.hostname:
        raise AiProviderError('AI 地址不合法')
    if parsed.username or parsed.password:
        raise AiProviderError('AI 地址不合法')
    # 安全基线：禁止用户把服务端请求指向内网 / 本机（SSRF 防护）
    # Safety baseline: never let a user point server-side requests at private/local hosts
    if not _host_is_public(parsed.hostname):
        raise AiProviderError('AI 地址不能指向内网或本机地址')
    return value.rstrip('/')


def _estimate_tokens(text: str) -> int:
    '''保守估算 token：CJK 字符按 1 token/字，其它按 4 chars/token。'''
    cjk = 0
    for ch in text:
        code = ord(ch)
        if (0x2E80 <= code <= 0x9FFF or 0xAC00 <= code <= 0xD7AF
                or 0xF900 <= code <= 0xFAFF or 0xFF00 <= code <= 0xFFEF):
            cjk += 1
    other = len(text) - cjk
    return cjk + (other + 3) // 4


def get_config(user) -> AiProviderConfig | None:
    return AiProviderConfig.query.filter_by(user_id=user.id).first()


def public_config(user) -> dict:
    row = get_config(user)
    if row is None:
        return {
            'configured': False,
            'url': '',
            'model': '',
            'max_tokens': _default_max_tokens(),
            'has_apikey': False,
            'updated_at': None,
            'context_window': _context_window(),
        }
    has_key = bool(row.api_key_ciphertext and row.api_key_wrapped)
    return {
        'configured': bool(row.url and row.model and has_key),
        'url': row.url or '',
        'model': row.model or '',
        'max_tokens': _default_max_tokens(),
        'has_apikey': has_key,
        'updated_at': row.updated_at.isoformat() if row.updated_at else None,
        'context_window': _context_window(),
    }


def save_config(user, payload: dict) -> AiProviderConfig:
    if not isinstance(payload, dict):
        raise AiProviderError('AI 配置无效')
    url = _validate_url(payload.get('url'))
    model = str(payload.get('model') or '').strip()
    if not model:
        raise AiProviderError('请填写模型名称')
    if len(model) > 200:
        raise AiProviderError('模型名称过长')
    apikey = str(payload.get('apikey') or '').strip()
    if len(apikey) > 8192:
        raise AiProviderError('API Key 过长')

    existing = get_config(user)
    cipher = existing.api_key_ciphertext if existing else ''
    wrapped = existing.api_key_wrapped if existing else ''
    if apikey:
        if not user.rsa_public_key:
            raise AiProviderError('当前账号缺少加密密钥，无法保存 AI 配置')
        cipher, wrapped = encrypt_content(apikey, user.rsa_public_key)
    elif not (cipher and wrapped):
        raise AiProviderError('请填写 API Key')

    if existing is None:
        row = AiProviderConfig(user_id=user.id)
        db.session.add(row)
    else:
        row = existing
    row.url = url
    row.model = model
    # 列保留兼容旧库；实际值始终来自 .env 的 OPS_WIKI_AI_MAX_TOKENS
    # Column kept for compatibility; actual value always comes from .env
    row.max_tokens = _default_max_tokens()
    row.api_key_ciphertext = cipher
    row.api_key_wrapped = wrapped
    db.session.commit()
    return row


def _decrypt_api_key(user, row: AiProviderConfig) -> str:
    if not row or not (row.api_key_ciphertext and row.api_key_wrapped):
        raise AiProviderError('AI 服务未配置，请先在账号菜单中配置 AI 供应商')
    if not user.rsa_private_key:
        raise AiProviderError('AI 配置解密失败，请重新保存 AI 配置')
    try:
        plain = decrypt_content(
            row.api_key_ciphertext, row.api_key_wrapped, user.rsa_private_key
        )
    except Exception:
        raise AiProviderError('AI 配置解密失败，请重新保存 AI 配置')
    plain = (plain or '').strip()
    if not plain:
        raise AiProviderError('AI 配置解密失败，请重新保存 AI 配置')
    return plain


def _get_client(user, row: AiProviderConfig):
    '''构造 OpenAI SDK 客户端；测试可替换本函数。'''
    api_key = _decrypt_api_key(user, row)
    try:
        from openai import OpenAI
    except Exception:
        raise AiProviderError('服务器未安装 openai SDK', 503)
    try:
        return OpenAI(
            base_url=row.url,
            api_key=api_key,
            timeout=REQUEST_TIMEOUT,
            max_retries=0,
        )
    except Exception:
        raise AiProviderError('AI 服务请求失败', 502)


def _chat_kwargs(row, messages: list[dict], stream: bool = False) -> dict:
    kwargs = {
        'model': getattr(row, 'model', ''),
        'messages': messages,
        'max_tokens': _default_max_tokens(),
    }
    effort = _reasoning_effort()
    if effort:
        kwargs['reasoning_effort'] = effort
    if stream:
        kwargs['stream'] = True
    return kwargs


def _chat_completion(client, row, messages: list[dict]) -> str:
    try:
        response = client.chat.completions.create(**_chat_kwargs(row, messages))
    except Exception as exc:
        # 不记录请求体 / Key / 完整异常内容，只记录异常类型
        logger.warning('AI provider request failed: %s', type(exc).__name__)
        raise AiProviderError('AI 服务请求失败', 502)

    try:
        content = response.choices[0].message.content
    except Exception:
        content = ''
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get('text') or ''))
            else:
                parts.append(str(item))
        content = ''.join(parts)
    text = (content or '').strip()
    if not text:
        raise AiProviderError('AI 服务返回内容为空', 502)
    return text


def _chunk_text(chunk) -> str:
    try:
        choices = chunk.choices
    except Exception:
        return ''
    if not choices:
        return ''
    try:
        delta = choices[0].delta
    except Exception:
        return ''
    content = getattr(delta, 'content', None)
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get('text') or ''))
            else:
                parts.append(str(item))
        return ''.join(parts)
    if isinstance(content, str):
        return content
    return ''


def _chat_stream(client, row, messages: list[dict]):
    try:
        stream = client.chat.completions.create(
            **_chat_kwargs(row, messages, stream=True)
        )
    except Exception as exc:
        logger.warning('AI provider stream request failed: %s', type(exc).__name__)
        raise AiProviderError('AI 服务请求失败', 502)

    def iterator():
        try:
            for chunk in stream:
                text = _chunk_text(chunk)
                if text:
                    yield text
        except Exception as exc:
            logger.warning('AI provider stream failed: %s', type(exc).__name__)
            raise AiProviderError('AI 服务请求失败', 502)

    return iterator()


def _parse_json_object(text: str) -> dict:
    value = (text or '').strip()
    if value.startswith('```'):
        value = re.sub(r'^```(?:json)?\s*', '', value, flags=re.I)
        value = re.sub(r'\s*```$', '', value)
    try:
        data = json.loads(value)
    except Exception:
        start = value.find('{')
        end = value.rfind('}')
        if start < 0 or end <= start:
            raise AiProviderError('AI 服务返回格式无效', 502)
        try:
            data = json.loads(value[start:end + 1])
        except Exception:
            raise AiProviderError('AI 服务返回格式无效', 502)
    if not isinstance(data, dict):
        raise AiProviderError('AI 服务返回格式无效', 502)
    return data


def _chat_json(client, row, system_prompt: str, user_prompt: str) -> dict:
    messages = [
        {'role': 'system', 'content': system_prompt},
        {'role': 'user', 'content': user_prompt},
    ]
    return _parse_json_object(_chat_completion(client, row, messages))


def _require_config(user) -> AiProviderConfig:
    row = get_config(user)
    if row is None or not (row.url and row.model and row.api_key_ciphertext):
        raise AiProviderError('AI 服务未配置，请先在账号菜单中配置 AI 供应商')
    return row


def _clean_blocks(blocks) -> list[tuple[int, str]]:
    if not isinstance(blocks, list) or not blocks:
        raise AiProviderError('文章分段无效')
    if len(blocks) > MAX_BLOCKS:
        raise AiProviderError('文章分段过多')
    items: list[tuple[int, str]] = []
    for index, raw in enumerate(blocks):
        if not isinstance(raw, str):
            raise AiProviderError('文章分段无效')
        if raw.strip():
            items.append((index, raw))
    if not items:
        raise AiProviderError('文章内容为空')
    return items


def _check_context_budget(items: list[tuple[int, str]], row) -> None:
    input_tokens = sum(_estimate_tokens(text) for _index, text in items)
    max_out = _default_max_tokens()
    if input_tokens + max_out > _context_window():
        raise AiProviderError('文章内容超出上下文窗口', 400)


def _coerce_index(value) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _items_to_revised_map(data: dict) -> dict[int, str]:
    raw_items = data.get('items')
    if not isinstance(raw_items, list):
        raise AiProviderError('AI 服务返回格式无效', 502)
    revised: dict[int, str] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        index = _coerce_index(item.get('index'))
        value = item.get('revised')
        if index is not None and isinstance(value, str):
            revised[index] = value
    return revised


POLISH_JSON_SYSTEM = (
    '你是专业的中文/多语言文章润色编辑。请逐块润色用户提供的 Markdown 文章，'
    '使表达更通顺、准确、自然，修正语病、错别字和标点。'
    '必须严格保持每块原有 Markdown 结构（标题、列表、代码块、公式、表格、链接、图片地址、引用等）'
    '和原意，不得虚构事实。不要合并或拆分块；每个输入 index 必须返回且仅返回一条 revised。'
    '只输出一个 JSON 对象，格式：'
    '{"items":[{"index":0,"revised":"润色后的 Markdown"}]}，不要输出解释或代码围栏。'
)

POLISH_STREAM_SYSTEM = (
    '你是专业的中文/多语言文章润色编辑。请逐块润色用户提供的 Markdown 文章，'
    '使表达更通顺、准确、自然，修正语病、错别字和标点。'
    '必须严格保持每块原有 Markdown 结构（标题、列表、代码块、公式、表格、链接、图片地址、引用等）'
    '和原意，不得虚构事实。不要合并或拆分块；每个输入 index 必须输出且仅输出一次。'
    '输出格式：按输入块顺序，每块以单独一行 <<<BLOCK n>>> 开始（n 为输入 index），'
    '随后是该块的润色后 Markdown；全部块结束后单独一行输出 <<<END>>>。'
    '不要输出 JSON、解释或代码围栏。'
)


def polish_blocks(user, blocks) -> dict:
    row = _require_config(user)
    items = _clean_blocks(blocks)
    _check_context_budget(items, row)
    client = _get_client(user, row)

    user_prompt = json.dumps(
        {'blocks': [{'index': i, 'text': t} for i, t in items]},
        ensure_ascii=False,
    )
    data = _chat_json(client, row, POLISH_JSON_SYSTEM, user_prompt)
    revised_map = _items_to_revised_map(data)

    result_items = []
    for index, original in items:
        revised = revised_map.get(index)
        if not isinstance(revised, str) or not revised.strip():
            revised = original
        result_items.append({
            'index': index,
            'original': original,
            'revised': revised,
        })
    return {'items': result_items, 'model': row.model}


def prepare_polish_stream(user, blocks):
    row = _require_config(user)
    items = _clean_blocks(blocks)
    _check_context_budget(items, row)
    client = _get_client(user, row)
    return client, _row_info(row), items


def _iter_marker_events(deltas, expected_indexes):
    '''解析流式块标记：yield ('start', idx, None) / ('text', idx, chunk) / ('end', idx, full)。'''
    expected = set(expected_indexes)
    seen: set[int] = set()
    buffer = ''
    current: int | None = None
    current_raw = ''
    hold = 24

    for delta in deltas:
        buffer += delta
        while True:
            match = _MARKER_RE.search(buffer)
            if match:
                before = buffer[:match.start()]
                if current is not None and current >= 0 and before:
                    current_raw += before
                    yield ('text', current, before)
                buffer = buffer[match.end():]
                idx_raw = match.group(1)
                if idx_raw is not None:
                    idx = int(idx_raw)
                    if current is not None and current >= 0:
                        yield ('end', current, current_raw)
                    current = None
                    current_raw = ''
                    if idx in expected and idx not in seen:
                        seen.add(idx)
                        current = idx
                        yield ('start', idx, None)
                    else:
                        current = -1
                else:
                    if current is not None and current >= 0:
                        yield ('end', current, current_raw)
                    current = None
                    current_raw = ''
                continue
            if current is None or current < 0:
                keep = max(0, len(buffer) - hold)
                buffer = buffer[keep:]
                break
            safe_len = max(0, len(buffer) - hold)
            if safe_len:
                chunk = buffer[:safe_len]
                buffer = buffer[safe_len:]
                current_raw += chunk
                yield ('text', current, chunk)
            break

    if current is not None and current >= 0:
        if buffer:
            current_raw += buffer
            yield ('text', current, buffer)
        yield ('end', current, current_raw)


def iter_polish_stream(client, row_info, items):
    original_map = {index: text for index, text in items}
    indexes = [index for index, _text in items]
    user_prompt = json.dumps(
        {'blocks': [{'index': i, 'text': t} for i, t in items]},
        ensure_ascii=False,
    )
    messages = [
        {'role': 'system', 'content': POLISH_STREAM_SYSTEM},
        {'role': 'user', 'content': user_prompt},
    ]
    deltas = _chat_stream(client, row_info, messages)
    block_text: dict[int, str] = {}
    seen: set[int] = set()
    for kind, idx, value in _iter_marker_events(deltas, indexes):
        if kind == 'start':
            block_text[idx] = ''
            yield {'type': 'block_start', 'index': idx, 'original': original_map[idx]}
        elif kind == 'text':
            block_text[idx] = block_text.get(idx, '') + value
            yield {'type': 'delta', 'index': idx, 'text': value}
        elif kind == 'end':
            revised = (block_text.get(idx, '') or '').strip()
            if not revised:
                revised = original_map[idx]
            seen.add(idx)
            yield {
                'type': 'block_end',
                'index': idx,
                'revised': revised,
                'original': original_map[idx],
            }
    if not seen:
        raise AiProviderError('AI 服务返回格式无效', 502)
    for index, original in items:
        if index not in seen:
            yield {'type': 'block_start', 'index': index, 'original': original}
            yield {
                'type': 'block_end',
                'index': index,
                'revised': original,
                'original': original,
            }
    yield {'type': 'done', 'model': row_info.model}


def _build_evidence_markdown(evidence: list[dict]) -> str:
    if not evidence:
        return ''
    heading = '### 参考来源' if lang() == 'zh' else '### References'
    lines = [heading, '']
    for item in evidence:
        title = str(item.get('title') or '').replace('[', '\\[').replace(']', '\\]')
        title = re.sub(r'\s+', ' ', title).strip()
        lines.append(f"- [{item['code']}] [{title}]({item['url']})")
    return '\n'.join(lines).strip()


VERIFY_QUERY_SYSTEM = (
    '你是事实核查助手。请把下面按编号切分的文章内容拆解为需要联网核实的检索关键词。'
    '关键词应具体、可搜索，覆盖文章中的事实性陈述、数据、时间、人物、事件与定义；'
    '最多 8 个，每个不超过 120 字符。只输出 JSON 对象：'
    '{"queries":["检索词1","检索词2"]}，不要输出解释或代码围栏。'
)

VERIFY_REVISE_JSON_SYSTEM = (
    '你是严谨的事实核查编辑。请根据提供的联网搜索资料（sources）校验文章 blocks 中的事实性内容：'
    '修正不正确、过时或与资料矛盾之处，保留正确的原文与 Markdown 结构；'
    '不得编造资料中没有的事实或来源，不要合并或拆分块；每个输入 index 必须返回且仅返回一条 revised。'
    '凡依据资料修订或支持的句子，在相应位置插入引用占位符 [[S1]]（可多个；只允许使用给定 sources 的 id）。'
    '只输出 JSON 对象：'
    '{"items":[{"index":0,"revised":"修订后的 Markdown 含 [[S1]] 引用占位符"}]}，'
    '不要输出解释或代码围栏。'
)

VERIFY_REVISE_STREAM_SYSTEM = (
    '你是严谨的事实核查编辑。请根据提供的联网搜索资料（sources）校验文章 blocks 中的事实性内容：'
    '修正不正确、过时或与资料矛盾之处，保留正确的原文与 Markdown 结构；'
    '不得编造资料中没有的事实或来源，不要合并或拆分块；每个输入 index 必须输出且仅输出一次。'
    '凡依据资料修订或支持的句子，在相应位置插入引用占位符 [[S1]]（可多个；只允许使用给定 sources 的 id）。'
    '输出格式：按输入块顺序，每块以单独一行 <<<BLOCK n>>> 开始（n 为输入 index），'
    '随后是该块修订后的 Markdown；全部块结束后单独一行输出 <<<END>>>。'
    '不要输出 JSON、解释或代码围栏。'
)


def _extract_queries(client, row, items) -> list[str]:
    query_user = json.dumps(
        {'blocks': [{'index': i, 'text': t} for i, t in items]},
        ensure_ascii=False,
    )
    query_data = _chat_json(client, row, VERIFY_QUERY_SYSTEM, query_user)
    raw_queries = query_data.get('queries')
    if not isinstance(raw_queries, list):
        raise AiProviderError('AI 未能生成检索关键词', 502)
    queries: list[str] = []
    for raw in raw_queries:
        if not isinstance(raw, str):
            continue
        q = raw.strip()[:MAX_QUERY_LENGTH]
        if q and q not in queries:
            queries.append(q)
        if len(queries) >= MAX_SEARCH_QUERIES:
            break
    if not queries:
        raise AiProviderError('AI 未能生成检索关键词', 502)
    return queries


def _search_sources(queries: list[str]) -> list[dict]:
    sources: list[dict] = []
    seen_urls: set[str] = set()
    for query in queries:
        try:
            results = web_search.search_web(query, limit=3)
        except web_search.SearchError as exc:
            raise AiProviderError(str(exc), exc.status_code)
        except Exception:
            raise AiProviderError('联网搜索失败，请稍后重试', 502)
        for result in results or []:
            if not isinstance(result, dict):
                continue
            url = str(result.get('url') or '').strip()
            title = str(result.get('title') or '').strip()
            if not url or not title or url in seen_urls:
                continue
            seen_urls.add(url)
            sources.append({
                'id': f'S{len(sources) + 1}',
                'title': title[:200],
                'url': url,
                'snippet': str(result.get('snippet') or '')[:400],
            })
            if len(sources) >= MAX_SEARCH_SOURCES:
                break
        if len(sources) >= MAX_SEARCH_SOURCES:
            break
    if not sources:
        raise AiProviderError('联网搜索未返回结果', 502)
    return sources


def _evidence_code_factory(sources: list[dict]):
    source_by_id = {s['id']: s for s in sources}
    code_by_source: dict[str, str] = {}
    evidence: list[dict] = []

    def code_for(source_id: str) -> str | None:
        source_id = source_id.upper()
        if source_id not in source_by_id:
            return None
        if source_id not in code_by_source:
            code = f'E{len(code_by_source) + 1}'
            code_by_source[source_id] = code
            src = source_by_id[source_id]
            evidence.append({
                'code': code,
                'title': src['title'],
                'url': src['url'],
                'snippet': src['snippet'],
            })
        return code_by_source[source_id]

    return code_for, evidence


def _apply_tokens_to_text(text: str, code_for) -> str:
    return _TOKEN_RE.sub(
        lambda m: f'[{code_for(m.group(1))}]' if code_for(m.group(1)) else '',
        text,
    )


def verify_blocks(user, blocks) -> dict:
    row = _require_config(user)
    items = _clean_blocks(blocks)
    _check_context_budget(items, row)
    client = _get_client(user, row)

    queries = _extract_queries(client, row, items)
    sources = _search_sources(queries)

    revise_user = json.dumps(
        {
            'blocks': [{'index': i, 'text': t} for i, t in items],
            'sources': sources,
        },
        ensure_ascii=False,
    )
    data = _chat_json(client, row, VERIFY_REVISE_JSON_SYSTEM, revise_user)
    raw_items = data.get('items')
    if not isinstance(raw_items, list):
        raise AiProviderError('AI 服务返回格式无效', 502)

    item_by_index: dict[int, dict] = {}
    revised_map: dict[int, str] = {}
    for item in raw_items:
        if not isinstance(item, dict):
            continue
        index = _coerce_index(item.get('index'))
        value = item.get('revised')
        if index is None or not isinstance(value, str):
            continue
        revised_map[index] = value
        item_by_index[index] = item

    code_for, evidence = _evidence_code_factory(sources)

    result_items = []
    for index, original in items:
        revised = revised_map.get(index)
        if not isinstance(revised, str) or not revised.strip():
            revised = original

        valid_tokens = [
            match.group(1).upper()
            for match in _TOKEN_RE.finditer(revised)
            if match.group(1).upper() in {s['id'] for s in sources}
        ]
        if valid_tokens:
            revised = _apply_tokens_to_text(revised, code_for)
        else:
            # 兼容模型把资料放在 item.sources 而非内联占位符的情况
            item = item_by_index.get(index) or {}
            raw_sources = item.get('sources')
            codes: list[str] = []
            if isinstance(raw_sources, list):
                for value in raw_sources:
                    if isinstance(value, bool):
                        continue
                    if isinstance(value, int):
                        source_id = f'S{value}'
                    elif isinstance(value, str):
                        token = value.strip()
                        source_id = token.upper() if token.upper().startswith('S') else f'S{token}'
                    else:
                        continue
                    code = code_for(source_id)
                    if code and code not in codes:
                        codes.append(code)
            if codes:
                revised = revised.rstrip() + ' ' + ''.join(f'[{c}]' for c in codes)

        result_items.append({
            'index': index,
            'original': original,
            'revised': revised,
        })

    return {
        'items': result_items,
        'evidence': evidence,
        'evidence_markdown': _build_evidence_markdown(evidence),
        'model': row.model,
    }


def prepare_verify_stream(user, blocks):
    row = _require_config(user)
    items = _clean_blocks(blocks)
    _check_context_budget(items, row)
    client = _get_client(user, row)
    return client, _row_info(row), items


def _process_stream_tokens(pending: str, code_for):
    out: list[str] = []
    buf = pending
    while True:
        match = _TOKEN_RE.search(buf)
        if not match:
            idx = buf.rfind('[[')
            if idx >= 0 and ']]' not in buf[idx:] and len(buf) - idx <= 16:
                out.append(buf[:idx])
                return ''.join(out), buf[idx:]
            out.append(buf)
            return ''.join(out), ''
        out.append(buf[:match.start()])
        code = code_for(match.group(1))
        if code:
            out.append(f'[{code}]')
        buf = buf[match.end():]


def iter_verify_stream(client, row_info, items):
    original_map = {index: text for index, text in items}
    indexes = [index for index, _text in items]
    yield {'type': 'status', 'stage': 'searching'}
    queries = _extract_queries(client, row_info, items)
    sources = _search_sources(queries)
    yield {'type': 'status', 'stage': 'revising'}

    revise_user = json.dumps(
        {
            'blocks': [{'index': i, 'text': t} for i, t in items],
            'sources': sources,
        },
        ensure_ascii=False,
    )
    messages = [
        {'role': 'system', 'content': VERIFY_REVISE_STREAM_SYSTEM},
        {'role': 'user', 'content': revise_user},
    ]
    deltas = _chat_stream(client, row_info, messages)
    code_for, evidence = _evidence_code_factory(sources)
    token_tail: dict[int, str] = {}
    final_text: dict[int, str] = {}
    seen: set[int] = set()

    for kind, idx, value in _iter_marker_events(deltas, indexes):
        if kind == 'start':
            token_tail[idx] = ''
            final_text[idx] = ''
            yield {'type': 'block_start', 'index': idx, 'original': original_map[idx]}
        elif kind == 'text':
            pending = token_tail.get(idx, '') + value
            emitted, tail = _process_stream_tokens(pending, code_for)
            token_tail[idx] = tail
            if emitted:
                final_text[idx] = final_text.get(idx, '') + emitted
                yield {'type': 'delta', 'index': idx, 'text': emitted}
        elif kind == 'end':
            tail = token_tail.get(idx, '')
            if tail:
                emitted, _left = _process_stream_tokens(tail, code_for)
                if emitted:
                    final_text[idx] = final_text.get(idx, '') + emitted
                    yield {'type': 'delta', 'index': idx, 'text': emitted}
            token_tail[idx] = ''
            revised = (final_text.get(idx, '') or '').strip()
            if not revised:
                revised = original_map[idx]
            seen.add(idx)
            yield {
                'type': 'block_end',
                'index': idx,
                'revised': revised,
                'original': original_map[idx],
            }

    if not seen:
        raise AiProviderError('AI 服务返回格式无效', 502)
    for index, original in items:
        if index not in seen:
            yield {'type': 'block_start', 'index': index, 'original': original}
            yield {
                'type': 'block_end',
                'index': index,
                'revised': original,
                'original': original,
            }
    yield {
        'type': 'evidence',
        'evidence': evidence,
        'evidence_markdown': _build_evidence_markdown(evidence),
    }
    yield {'type': 'done', 'model': row_info.model}


def polish_selection(user, text: str) -> dict:
    raw = '' if text is None else str(text)
    if not raw.strip():
        raise AiProviderError('选中文本不能为空')
    if len(raw) > MAX_SELECTION_CHARS:
        raise AiProviderError('选中文本过长')
    row = _require_config(user)
    if _estimate_tokens(raw) + _default_max_tokens() > _context_window():
        raise AiProviderError('选中文本过长')
    client = _get_client(user, row)

    system_prompt = (
        '你是专业文本润色助手。请润色用户选中的 Markdown 文本片段，'
        '使其更通顺、准确、自然，保持原意与 Markdown 结构（代码、公式、链接、图片等）。'
        '只输出 JSON 对象 {"revised":"润色后的文本"}，不要输出解释或代码围栏。'
    )
    user_prompt = json.dumps({'text': raw}, ensure_ascii=False)
    data = _chat_json(client, row, system_prompt, user_prompt)
    revised = data.get('revised')
    if not isinstance(revised, str) or not revised.strip():
        raise AiProviderError('AI 服务返回格式无效', 502)
    return {'text': revised.strip()}


SELECTION_STREAM_SYSTEM = (
    '你是专业文本润色助手。请润色用户选中的 Markdown 文本片段，'
    '使其更通顺、准确、自然，保持原意与 Markdown 结构（代码、公式、链接、图片等）。'
    '只输出润色后的文本本身，不要输出解释、引号、JSON 或代码围栏。'
)


def prepare_selection_stream(user, text: str):
    raw = '' if text is None else str(text)
    if not raw.strip():
        raise AiProviderError('选中文本不能为空')
    if len(raw) > MAX_SELECTION_CHARS:
        raise AiProviderError('选中文本过长')
    row = _require_config(user)
    if _estimate_tokens(raw) + _default_max_tokens() > _context_window():
        raise AiProviderError('选中文本过长')
    client = _get_client(user, row)
    return client, _row_info(row), raw


def iter_selection_stream(client, row_info, raw: str):
    messages = [
        {'role': 'system', 'content': SELECTION_STREAM_SYSTEM},
        {'role': 'user', 'content': raw},
    ]
    deltas = _chat_stream(client, row_info, messages)
    started = False
    for delta in deltas:
        started = True
        yield {'type': 'delta', 'text': delta}
    if not started:
        raise AiProviderError('AI 服务返回内容为空', 502)
    yield {'type': 'done'}
