'''
AI 路由蓝图：用户级 AI 供应商配置、全文润色、全文校验、选中文字润色。
AI blueprint: per-user AI provider settings, full-article polish / verify and
selected-text polish.

安全约束 / Security constraints:
    - 仅 Web 会话可用；API Key 一律拒绝（GET 配置也拒绝）；
    - 仅节点所有者、未锁定文章可使用；
    - 按用户限流；
    - API Key 明文不返回 / 不落日志。
'''
from __future__ import annotations

import json
import logging

from flask import Blueprint, Response, jsonify, request, stream_with_context
from flask_login import current_user, login_required

from ..models import Node
from ..services import ai_provider, api_key
from ..services.ai_provider import AiProviderError
from ..services.i18n import translate
from ..services.security import SlidingWindowLimiter

ai_bp = Blueprint('ai', __name__)
logger = logging.getLogger(__name__)

# 单进程内存限流：每用户每分钟最多 10 次 AI 动作
# In-process rate limit: at most 10 AI actions per user per minute
_AI_LIMITER = SlidingWindowLimiter(10, 60)


def _reject_api_key():
    if api_key.is_api_request():
        return jsonify({'error': 'API 密钥无法使用 AI 功能'}), 403
    return None


def _rate_limit():
    allowed, retry_after = _AI_LIMITER.allow(f'ai:{current_user.id}')
    if not allowed:
        resp = jsonify({'error': '尝试过于频繁，请稍后再试'})
        resp.headers['Retry-After'] = str(retry_after)
        return resp, 429
    return None


def _json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _sse_response(events) -> Response:
    '''把事件生成器包装为 SSE 响应；异常转为可翻译的 error 事件。'''
    def generate():
        try:
            for event in events:
                yield 'data: ' + json.dumps(event, ensure_ascii=False) + '\n\n'
        except AiProviderError as exc:
            payload = {'type': 'error', 'error': translate(str(exc))}
            yield 'data: ' + json.dumps(payload, ensure_ascii=False) + '\n\n'
        except Exception:
            logger.exception('AI stream failed')
            payload = {'type': 'error', 'error': translate('AI 服务请求失败')}
            yield 'data: ' + json.dumps(payload, ensure_ascii=False) + '\n\n'

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
        },
    )


def _owned_unlocked_node(raw_id):
    if raw_id is None or isinstance(raw_id, bool):
        return None, (jsonify({'error': '节点不存在'}), 404)
    try:
        node_id = int(raw_id)
    except (TypeError, ValueError):
        return None, (jsonify({'error': '节点不存在'}), 404)
    node = Node.query.get(node_id)
    if node is None:
        return None, (jsonify({'error': '节点不存在'}), 404)
    if node.owner_id != current_user.id:
        return None, (jsonify({'error': '只有所有者才能使用 AI 功能'}), 403)
    if node.is_locked:
        return None, (jsonify({'error': '锁定文章无法使用 AI 功能'}), 403)
    return node, None


@ai_bp.route('/config', methods=['GET'])
@login_required
def get_ai_config():
    blocked = _reject_api_key()
    if blocked:
        return blocked
    return jsonify(ai_provider.public_config(current_user)), 200


@ai_bp.route('/config', methods=['PUT'])
@login_required
def save_ai_config():
    blocked = _reject_api_key()
    if blocked:
        return blocked
    data = _json_body()
    try:
        ai_provider.save_config(current_user, data)
    except AiProviderError as exc:
        return jsonify({'error': str(exc)}), exc.status_code
    result = ai_provider.public_config(current_user)
    result['message'] = 'AI 配置已保存'
    logger.info('ai.config saved user_id=%s model=%s', current_user.id, result.get('model'))
    return jsonify(result), 200


@ai_bp.route('/polish', methods=['POST'])
@login_required
def polish_article():
    blocked = _reject_api_key()
    if blocked:
        return blocked
    limited = _rate_limit()
    if limited:
        return limited
    data = _json_body()
    _node, error = _owned_unlocked_node(data.get('node_id'))
    if error:
        return error
    if data.get('stream'):
        try:
            client, row_info, items = ai_provider.prepare_polish_stream(
                current_user, data.get('blocks'))
        except AiProviderError as exc:
            return jsonify({'error': str(exc)}), exc.status_code
        return _sse_response(ai_provider.iter_polish_stream(client, row_info, items))
    try:
        result = ai_provider.polish_blocks(current_user, data.get('blocks'))
    except AiProviderError as exc:
        return jsonify({'error': str(exc)}), exc.status_code
    return jsonify(result), 200


@ai_bp.route('/verify', methods=['POST'])
@login_required
def verify_article():
    blocked = _reject_api_key()
    if blocked:
        return blocked
    limited = _rate_limit()
    if limited:
        return limited
    data = _json_body()
    _node, error = _owned_unlocked_node(data.get('node_id'))
    if error:
        return error
    if data.get('stream'):
        try:
            client, row_info, items = ai_provider.prepare_verify_stream(
                current_user, data.get('blocks'))
        except AiProviderError as exc:
            return jsonify({'error': str(exc)}), exc.status_code
        return _sse_response(ai_provider.iter_verify_stream(client, row_info, items))
    try:
        result = ai_provider.verify_blocks(current_user, data.get('blocks'))
    except AiProviderError as exc:
        return jsonify({'error': str(exc)}), exc.status_code
    return jsonify(result), 200


@ai_bp.route('/polish-selection', methods=['POST'])
@login_required
def polish_selected_text():
    blocked = _reject_api_key()
    if blocked:
        return blocked
    limited = _rate_limit()
    if limited:
        return limited
    data = _json_body()
    _node, error = _owned_unlocked_node(data.get('node_id'))
    if error:
        return error
    if data.get('stream'):
        try:
            client, row_info, raw = ai_provider.prepare_selection_stream(
                current_user, data.get('text'))
        except AiProviderError as exc:
            return jsonify({'error': str(exc)}), exc.status_code
        return _sse_response(ai_provider.iter_selection_stream(client, row_info, raw))
    try:
        result = ai_provider.polish_selection(current_user, data.get('text'))
    except AiProviderError as exc:
        return jsonify({'error': str(exc)}), exc.status_code
    return jsonify(result), 200
