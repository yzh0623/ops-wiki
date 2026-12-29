'''
主要 API 视图：文档节点 CRUD、树、搜索（标题 / 语义）、文件导入、分享、转让、批量授权。
Main API views: node CRUD, tree, search (title/semantic), file import, share,
transfer and batch authorization.

写文案约定 / Convention: handlers keep writing Chinese messages; the shared
i18n layer translates them to English on the way out (see services/i18n.py).
'''
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

from flask import Blueprint, request, jsonify, render_template, current_app
from flask_login import login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

from ..core.extensions import db
from ..models import Node, User, NodePermission as NodePerm, ReadingPosition
from ..services import api_key
from ..services.crypto import encrypt_content, decrypt_content
from ..services.email_utils import send_notification
from ..services import vector_store as vs
from ..services.embedding import embed_query, embedding_available
from ..services.remote_images import localize_markdown, localize_one, _sniff_image_ext
from ..services.security import SlidingWindowLimiter, client_ip
from ..services.protection import in_protected_subtree, revoke_subtree_grants

import secrets
import time

logger = logging.getLogger(__name__)

views_bp = Blueprint('views', __name__)

# 文章解锁与语义检索的频率限制（单进程内存；worker 固定为 1）
# Rate limits for article unlock and semantic search (in-process; single worker)
_UNLOCK_LIMITER = SlidingWindowLimiter(10, 600)
_SEMANTIC_LIMITER = SlidingWindowLimiter(30, 60)


# 图片统一存储目录（来自配置，指向个人数据资产的 imgs 目录）
# Image directory from the config, pointing at the personal asset folder
def get_images_dir() -> str:
    images_dir = current_app.config.get('IMAGES_DIR')
    if not images_dir:
        images_dir = os.path.join(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..')), 'images')
    os.makedirs(images_dir, exist_ok=True)
    return images_dir


# 生成统一命名的图片文件名：img_<毫秒时间戳>_<12位随机>.ext
# Build a uniform image filename: img_<ms timestamp>_<12 random chars>.ext
def _gen_image_filename(ext: str) -> str:
    rand = secrets.token_hex(6)
    ts = int(time.time() * 1000)
    ext = (ext or '').lower()
    if not ext.startswith('.'):
        ext = '.' + ext
    return f'img_{ts}_{rand}{ext}'


# 把图片字节保存到统一图片目录并返回 (存储文件名, 访问URL)
# Save image bytes into the shared image directory, returning (filename, url)
def _save_image_bytes(img_bytes: bytes, ext: str) -> tuple[str, str]:
    images_dir = get_images_dir()
    fname = _gen_image_filename(ext)
    with open(os.path.join(images_dir, fname), 'wb') as f:
        f.write(img_bytes)
    return fname, f'images/{fname}'


# 导入 Markdown 时把外链图片抓到本地；失败时保留原始外链，不阻断导入
# Localise remote images during Markdown import; failures keep the original URL
def _localize_markdown_images(content: str) -> str:
    if not content:
        return content
    try:
        new_content, report = localize_markdown(content, _save_image_bytes)
    except Exception:
        logger.exception('外链图片本地化异常，保留原始内容')
        return content
    if report.images:
        logger.info('导入外链图片：识别 %d，成功 %d，失败 %d',
                    report.images, report.saved, report.failed)
    return new_content


@views_bp.record_once
# 注册 SPA 根路由
# Register the SPA root route
def _register_root_route(state):
    @state.app.route('/')
    def spa_index():
        return render_template('index.html')


# 把 Node 对象转成字典格式
# Serialise a Node into a plain dictionary
def _node_dict(node: Node) -> dict:
    return {
        'id': node.id,
        'parent_id': node.parent_id,
        'title': node.title,
        'type': node.type,
        'owner_id': node.owner_id,
        'sort_order': node.sort_order,
        'is_locked': bool(node.is_locked),
        'api_hidden': bool(node.api_hidden),
        'created_at': node.created_at.isoformat() if node.created_at else None,
        'updated_at': node.updated_at.isoformat() if node.updated_at else None,
    }


# 生成检索结果摘要：去掉分块时加的标题前缀，压缩空白并截断
# Build a result snippet: drop the title prefix, collapse whitespace, truncate
def _make_snippet(text: str, limit: int = 160) -> str:
    body = text or ''
    if body.startswith('#'):
        body = body.split('\n', 1)[1] if '\n' in body else ''
    body = ' '.join(body.split())
    return body[:limit] + ('…' if len(body) > limit else '')


# 保存后触发异步向量重建（后台线程，不阻塞当前请求；失败不影响保存结果）
# Queue an async vector rebuild after saving (non-blocking, never fails the request)
def _schedule_embedding(node_id: int) -> None:
    try:
        from ..services.index_queue import submit
        submit(node_id, current_user.id)
    except Exception:
        logger.warning('提交向量重建任务失败 node=%s', node_id, exc_info=True)


# 删除节点时同步移除其向量索引（只删数据库行，不需要加载模型）
# Drop a node's vector index (row deletes only, no model needed)
def _drop_embedding(node_ids) -> None:
    try:
        from ..services.indexer import remove_node_index
        for nid in node_ids:
            remove_node_index(nid)
    except Exception:
        logger.warning('移除向量索引失败 %s', list(node_ids), exc_info=True)


# 递归构建树形结构
# Recursively build the nested tree structure
def _build_tree(nodes: list[Node], parent_id: int | None = None) -> list[dict]:
    # 先按 parent_id 分组再递归，避免每个节点都全表扫描一次（O(n²) → O(n)）
    # Group children by parent first, then recurse (O(n²) → O(n))
    by_parent: dict = {}
    for node in nodes:
        by_parent.setdefault(node.parent_id, []).append(node)

    def build(pid):
        result = []
        for node in by_parent.get(pid, []):
            entry = _node_dict(node)
            entry['children'] = build(node.id)
            result.append(entry)
        return result

    return build(parent_id)


# 递归收集所有后代节点 ID
# Recursively collect every descendant node id
def _get_subtree_ids(parent_id: int) -> list[int]:
    ids: list[int] = []
    children = Node.query.filter_by(parent_id=parent_id).all()
    for child in children:
        ids.append(child.id)
        ids.extend(_get_subtree_ids(child.id))
    return ids


@views_bp.route('/nodes', methods=['POST'])
@login_required
# 创建新节点（文档或文章）
# Create a node (document folder or article)
def create_node():
    data = request.get_json(force=True)
    title = (data.get('title') or '').strip()
    parent_id = data.get('parent_id')
    type_ = data.get('type', 'document')

    if parent_id is not None:
        parent = Node.query.get(parent_id)
        if not parent:
            return jsonify({'error': '父节点不存在'}), 404
        # 只能在自己拥有的节点下创建，防止跨用户挂载/探测
        # Only create under your own nodes, preventing cross-user attachment/probing
        if parent.owner_id != current_user.id:
            return jsonify({'error': '只能在自己的节点下创建'}), 403

    if not title:
        return jsonify({'error': '标题不能为空'}), 400
    if type_ not in ('document', 'article'):
        return jsonify({'error': '类型无效，必须为 document 或 article'}), 400
    if parent_id is None and type_ != 'document':
        return jsonify({'error': '根节点必须为文档类型'}), 400

    existing = Node.query.filter_by(parent_id=parent_id, title=title).first()
    if existing:
        return jsonify({'error': '同级已存在相同标题'}), 409

    max_order = db.session.query(db.func.max(Node.sort_order)).filter(
        Node.parent_id == parent_id
    ).scalar() or 0

    content = data.get('content', '')

    # 创建时可选启用密码锁定（article 类型才允许）
    # Optionally enable the password lock at creation (articles only)
    want_lock = bool(data.get('is_locked')) and type_ == 'article'
    lock_pwd = (data.get('lock_password') or '').strip() if want_lock else ''

    node = Node(
        title=title,
        parent_id=parent_id,
        type=type_,
        sort_order=max_order + 1,
        content=content,
        owner_id=current_user.id,
    )

    # 启用锁定必须设置密码
    # Enabling the lock requires a passphrase
    if want_lock:
        if not lock_pwd:
            return jsonify({'error': '启用锁定必须设置密码'}), 400
        node.is_locked = True
        node.lock_password_hash = generate_password_hash(lock_pwd)

    # article 类型的内容用 RSA 混合加密存储
    # Article content is stored with RSA hybrid encryption
    if type_ == 'article' and content and current_user.rsa_public_key:
        enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
        node.content = enc_content
        node.encrypted_key = enc_key

    db.session.add(node)
    db.session.commit()
    if content:
        _schedule_embedding(node.id)
    return jsonify(_node_dict(node)), 201


# 判断用户是否有权限访问该节点
# Check whether a user may access a node
def _can_access(node: Node, user: User) -> bool:
    if node.owner_id == user.id:
        return True
    # 文档保护（最高保密）：受保护子树仅所有者可在 Web 界面访问
    # Document protection (top secret): protected subtrees are owner-only in the web UI
    if in_protected_subtree(node):
        return False
    if node.owner_id is None:
        # 无主历史节点只允许管理员访问，避免任意登录用户按 ID 读取
        # Legacy unowned nodes are admin-only so arbitrary users cannot read by id
        return bool(user.is_admin)
    perm = NodePerm.query.filter_by(
        node_id=node.id, grantee_id=user.id
    ).order_by(NodePerm.created_at.desc()).first()
    return perm is not None and perm.is_active


@views_bp.route('/nodes/<int:node_id>', methods=['GET'])
@login_required
# 获取单个节点的详细信息
# Return the details of a single node
def get_node(node_id):
    node = Node.query.get_or_404(node_id)
    data = _node_dict(node)

    if not _can_access(node, current_user):
        return jsonify({'error': '无权访问此节点'}), 404

    # API 只读对接：受保护子树与锁定文章一律不可读
    # API-key access: protected subtrees and locked articles are unreadable
    if api_key.is_api_request():
        if _in_api_hidden_subtree(node):
            return jsonify({'error': '该文档已开启文档保护，API 无法读取'}), 403
        if node.type == 'article' and node.is_locked:
            return jsonify({'error': '锁定文章无法通过 API 读取'}), 403

    read_pos = ReadingPosition.query.filter_by(
        user_id=current_user.id, node_id=node.id
    ).first()
    data['read_position'] = int(read_pos.scroll_top) if read_pos else 0

    data['owner_id'] = node.owner_id
    data['is_owner'] = (node.owner_id == current_user.id)
    data['locked'] = bool(node.is_locked)
    # 锁定严格生效，每次打开都需输入密码；解锁仅用于本次响应，不跨请求保留
    # Locks are strict: every open asks for the password; an unlock covers this response only
    data['unlocked'] = False

    # 锁定状态的文章一律不返回明文内容，前端展示密码解锁遮罩
    # A locked article never returns plaintext; the UI shows the password overlay
    if node.is_locked:
        data['content'] = ''
        grantee_list = _grantee_list(node)
        data['grantees'] = grantee_list
        return jsonify(data), 200

    # 加密内容需要用所有者的私钥解密
    # Encrypted content is decrypted with the owner's private key
    if node.encrypted_key:
        try:
            owner = User.query.get(node.owner_id) if node.owner_id else current_user
            plaintext = decrypt_content(node.content, node.encrypted_key, owner.rsa_private_key)
            data['content'] = plaintext
        except Exception:
            logger.exception('Decryption failed for node %d', node.id)
            data['content'] = '(decryption failed)'
    else:
        data['content'] = node.content

    data['grantees'] = _grantee_list(node)

    return jsonify(data), 200


# 判断节点是否位于已开启文档保护的子树内（含自身）
# Whether the node sits inside an API-protected subtree (including itself)
def _in_api_hidden_subtree(node: Node) -> bool:
    return in_protected_subtree(node)


# API 视角下过滤受保护子树（祖先目录链保留，保证树仍能渲染）
# Filter protected subtrees from the API's view (keep the ancestor chain so trees still render)
def _filter_api_hidden(all_nodes: list[Node]) -> list[Node]:
    roots = [n for n in all_nodes if n.api_hidden]
    if not roots:
        return all_nodes
    hidden: set[int] = set()
    stack = [n.id for n in roots]
    while stack:
        nid = stack.pop()
        if nid in hidden:
            continue
        hidden.add(nid)
        child_ids = Node.query.with_entities(Node.id).filter(Node.parent_id == nid).all()
        stack.extend(c[0] for c in child_ids)
    return [n for n in all_nodes if n.id not in hidden]


# 收集有访问权限的用户列表（被分享者）
# Collect the users a node is shared with
def _grantee_list(node: Node) -> list[dict]:
    grantees = NodePerm.query.filter_by(node_id=node.id, is_active=True).all()
    # 一次性批量取用户，避免每个被分享者各发一条查询
    # Fetch all users in one batched query instead of one query per grantee
    ids = [g.grantee_id for g in grantees]
    if not ids:
        return []
    users = User.query.filter(User.id.in_(ids)).all()
    by_id = {u.id: u for u in users}
    return [
        {'id': u.id, 'nickname': u.nickname or u.email}
        for u in (by_id.get(gid) for gid in ids)
        if u is not None
    ]


@views_bp.route('/nodes/<int:node_id>/read-position', methods=['PUT'])
@login_required
# 保存当前用户在该文章中的阅读位置（编辑区滚动高度）；仅 Web 会话可写
# Save the caller's reading position (editor scroll offset) for a node; web session only
def update_read_position(node_id):
    node = Node.query.get_or_404(node_id)
    if not _can_access(node, current_user):
        return jsonify({'error': '无权访问此节点'}), 404

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({'error': '阅读位置无效'}), 400
    raw = data.get('scroll_top')
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return jsonify({'error': '阅读位置无效'}), 400
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return jsonify({'error': '阅读位置无效'}), 400
    if value != value or value in (float('inf'), float('-inf')):
        return jsonify({'error': '阅读位置无效'}), 400
    value = max(0, min(int(round(value)), 10_000_000))

    row = ReadingPosition.query.filter_by(
        user_id=current_user.id, node_id=node.id
    ).first()
    if row is None:
        row = ReadingPosition(
            user_id=current_user.id, node_id=node.id, scroll_top=value
        )
        db.session.add(row)
    else:
        row.scroll_top = value
    db.session.commit()
    return jsonify({
        'scroll_top': value,
        'updated_at': row.updated_at.isoformat() if row.updated_at else None,
    }), 200


@views_bp.route('/nodes/<int:node_id>/unlock', methods=['POST'])
@login_required
# 校验锁定密码，正确则返回明文内容并将会话标记为已解锁
# Verify the lock password; on success return plaintext for this response only
def unlock_node(node_id):
    node = Node.query.get_or_404(node_id)
    if not _can_access(node, current_user):
        return jsonify({'error': '无权访问此节点'}), 404
    if not node.is_locked:
        return jsonify({'error': '此文章未锁定'}), 400

    unlock_key = f'unlock:{current_user.id}:{client_ip()}'
    retry_after = _UNLOCK_LIMITER.retry_after(unlock_key)
    if retry_after:
        resp = jsonify({'error': '尝试过于频繁，请稍后再试'})
        resp.headers['Retry-After'] = str(retry_after)
        return resp, 429

    data = request.get_json(force=True)
    password = data.get('password', '')

    if not node.lock_password_hash or not check_password_hash(node.lock_password_hash, password):
        _UNLOCK_LIMITER.hit(unlock_key)
        return jsonify({'error': '密码错误'}), 401

    # 校验通过：清掉该用户的失败计数
    # Password accepted: clear this user's failure counter
    _UNLOCK_LIMITER.reset(unlock_key)

    # 校验通过：解密返回内容；本次响应有效，下次 GET 仍会被锁定
    # Password accepted: decrypt for this response only; the next GET is locked again
    content = node.content
    if node.encrypted_key and node.owner_id:
        owner = User.query.get(node.owner_id)
        if owner:
            try:
                content = decrypt_content(node.content, node.encrypted_key, owner.rsa_private_key)
            except Exception:
                logger.exception('Decryption failed for node %d during unlock', node.id)
                content = node.content

    return jsonify({
        'content': content,
        'locked': True,
        'unlocked': True,
        'is_owner': node.owner_id == current_user.id,
        'grantees': _grantee_list(node),
    }), 200


@views_bp.route('/nodes/<int:node_id>', methods=['PUT'])
@login_required
# 更新节点标题或内容
# Update a node's title or content
def update_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '只有所有者才能编辑此节点'}), 403

    data = request.get_json(force=True)

    if 'title' in data:
        title = (data['title'] or '').strip()
        if not title:
            return jsonify({'error': '标题不能为空'}), 400
        node.title = title
    if 'content' in data:
        plaintext = data['content'] or ''
        # 有公钥的文章内容先加密再存
        # Article content is encrypted before saving when a key exists
        if node.type == 'article' and plaintext and current_user.rsa_public_key:
            enc_content, enc_key = encrypt_content(plaintext, current_user.rsa_public_key)
            node.content = enc_content
            node.encrypted_key = enc_key
        else:
            node.content = plaintext

    # 锁定设置：仅文章类型，且只有所有者可操作
    # Lock settings: articles only, and only the owner may change them
    if 'is_locked' in data:
        if node.type != 'article':
            return jsonify({'error': '只有文章支持密码锁定'}), 400
        want_lock = bool(data['is_locked'])
        lock_pwd = (data.get('lock_password') or '').strip()
        if want_lock:
            # 启用或改密码：若提供了新密码则更新；否则沿用旧哈希（已锁定时）
            # Enable or rotate the passphrase: update when given, otherwise keep the old hash
            if lock_pwd:
                node.lock_password_hash = generate_password_hash(lock_pwd)
            elif not node.lock_password_hash:
                return jsonify({'error': '启用锁定必须设置密码'}), 400
            node.is_locked = True
        else:
            node.is_locked = False
            node.lock_password_hash = None

    # 文档保护开关：仅所有者可改；API 请求已在全局守卫中被 403 拒绝
    # Document protection toggle: owner only; API requests are already rejected by the guard
    if 'api_hidden' in data:
        value = data['api_hidden']
        if not isinstance(value, bool):
            return jsonify({'error': 'api_hidden 必须为布尔值'}), 400
        node.api_hidden = value
        if value:
            # 最高保密：开启保护时收回该节点及整棵子树已有授权
            # Top secret: enabling protection revokes existing grants in the subtree
            revoke_subtree_grants(node.id)

    db.session.commit()
    # 内容或标题变化会影响分块与向量，异步整篇重建
    # Content or title changes affect chunks and vectors, so rebuild asynchronously
    if 'content' in data or 'title' in data:
        _schedule_embedding(node.id)
    result = _node_dict(node)
    if node.encrypted_key:
        try:
            result['content'] = decrypt_content(node.content, node.encrypted_key, current_user.rsa_private_key)
        except Exception:
            logger.exception('Decryption failed for node %d during update', node.id)
            result['content'] = node.content
    else:
        result['content'] = node.content
    return jsonify(result), 200


@views_bp.route('/nodes', methods=['GET'])
@login_required
# 返回节点树或平铺列表
# Return the node tree, or a flat list when requested
def list_nodes():
    flat = request.args.get('flat', '').lower() == 'true'

    # 只查自己拥有的 + 被授权访问的节点
    # Only fetch nodes you own or were granted
    authorized_ids = set(
        r[0] for r in
        NodePerm.query.filter_by(grantee_id=current_user.id, is_active=True)
        .with_entities(NodePerm.node_id)
        .all()
    )
    # 自己的节点 + 被授权的节点
    # Your own nodes plus the ones granted to you
    all_nodes = Node.query.filter(
        db.or_(Node.owner_id == current_user.id, Node.id.in_(authorized_ids))
    ).order_by(Node.sort_order, Node.created_at).all()

    # 把授权节点的父级链也补上，保证树能正常展示
    # 一次性取全量 id→node 映射后在内存里回溯祖先，避免逐个 Node.query.get()
    # Add the ancestor chain of granted nodes so the tree renders correctly;
    # load a full id→node map once and walk ancestors in memory
    existing_ids = {n.id for n in all_nodes}
    if all_nodes:
        all_rows = Node.query.with_entities(
            Node.id, Node.parent_id
        ).all()
        parent_of = {rid: rpid for rid, rpid in all_rows}
        missing_parent_ids = set()
        for node in all_nodes:
            pid = node.parent_id
            while pid is not None and pid not in existing_ids:
                missing_parent_ids.add(pid)
                pid = parent_of.get(pid)
        if missing_parent_ids:
            chain_nodes = Node.query.filter(
                Node.id.in_(missing_parent_ids)
            ).order_by(Node.sort_order, Node.created_at).all()
            all_nodes.extend(chain_nodes)

    # API 只读对接：隐藏已开启文档保护的节点及其整棵子树
    # API-key access: hide nodes with document protection on, plus their subtrees
    if api_key.is_api_request():
        all_nodes = _filter_api_hidden(all_nodes)
    else:
        # Web 会话：受保护子树仅所有者可见（防止历史遗留授权泄漏）
        # Web sessions: protected subtrees are owner-only (block stale grants too)
        all_nodes = [
            n for n in all_nodes
            if n.owner_id == current_user.id or not _in_api_hidden_subtree(n)
        ]

    if flat:
        return jsonify({'nodes': [_node_dict(n) for n in all_nodes]}), 200

    root_nodes = [n for n in all_nodes if n.parent_id is None]
    tree = _build_tree(root_nodes)
    return jsonify({'nodes': tree}), 200


@views_bp.route('/nodes/<int:node_id>', methods=['DELETE'])
@login_required
# 删除节点及其所有子节点
# Delete a node together with its descendants
def delete_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '无权删除此节点'}), 403

    # 如果节点是根级别的 article 类型，需要特殊处理（防止所有根节点都是 article）
    # Special-case root-level articles so the root level does not become all articles
    if node.parent_id is None and node.type == 'article':
        if node.type != 'document':
            node.type = 'document'

    # 找到所有子节点并按 sort_order 排序
    # Collect children ordered by sort_order
    children = Node.query.filter_by(parent_id=node.parent_id).order_by(Node.sort_order).all()
    sibling_count = 0
    for child in children:
        if child.parent_id == node.parent_id:
            sibling_count += 1

    # 收集所有后代节点 ID
    # Collect every descendant node id
    subtree_ids = _get_subtree_ids(node.id)

    # 子树里若有别人的节点，拒绝删除，避免跨用户连带删除
    # Refuse the delete when the subtree contains nodes owned by someone else
    if subtree_ids:
        foreign = Node.query.filter(
            Node.id.in_(subtree_ids),
            db.or_(Node.owner_id != current_user.id, Node.owner_id.is_(None)),
        ).first()
        if foreign is not None:
            return jsonify({'error': '存在不属于你的子节点，无法删除'}), 403

    # 删除节点及其所有子节点的权限记录与阅读位置
    # Delete permission rows and reading positions for the node and its descendants
    all_ids = [node.id] + subtree_ids
    NodePerm.query.filter(NodePerm.node_id.in_(all_ids)).delete(synchronize_session=False)
    ReadingPosition.query.filter(ReadingPosition.node_id.in_(all_ids)).delete(synchronize_session=False)

    # 删除所有子节点
    # Delete all descendant nodes
    Node.query.filter(Node.id.in_(subtree_ids)).delete(synchronize_session=False)

    # 更新兄弟节点的 sort_order（把后面的节点往前移）
    # Shift the following siblings' sort_order forward
    if node.parent_id is not None:
        siblings = Node.query.filter(
            Node.parent_id == node.parent_id,
            Node.sort_order > node.sort_order
        ).order_by(Node.sort_order).all()
        for sibling in siblings:
            sibling.sort_order -= 1

    db.session.delete(node)
    db.session.commit()

    # 清掉被删除节点及其后代的向量索引
    # Drop the vector index of the deleted node and its descendants
    _drop_embedding(all_ids)

    return jsonify({'message': f'节点已删除，{sibling_count} 个子节点已上移'}), 200


@views_bp.route('/nodes/<int:node_id>/move', methods=['PUT'])
@login_required
# 移动节点到新的父节点下
# Move a node under a new parent
def move_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '无权操作此节点'}), 403

    data = request.get_json(force=True)
    new_parent_id = data.get('parent_id')
    if new_parent_id is not None:
        try:
            new_parent_id = int(new_parent_id)
        except (TypeError, ValueError):
            return jsonify({'error': '目标节点不存在'}), 404
        parent = Node.query.get(new_parent_id)
        if not parent:
            return jsonify({'error': '目标节点不存在'}), 404
        # 与创建/批量移动一致：目标父节点必须属于当前用户
        # Same as create/batch-move: the target parent must belong to the caller
        if parent.owner_id != current_user.id:
            return jsonify({'error': '只能移动到自己的节点下'}), 403

    # 检查是否形成循环引用
    # Reject moves that would create a cycle
    if new_parent_id == node.id:
        return jsonify({'error': '不能移动到自身'}), 400
    if new_parent_id is not None:
        subtree_ids = _get_subtree_ids(node.id)
        if new_parent_id in subtree_ids:
            return jsonify({'error': '不能移动到子节点下'}), 400
        # 移入受保护子树后节点自动转为最高保密，需收回已有授权
        # Moving under a protected parent makes the subtree protected; drop old grants
        if in_protected_subtree(parent):
            revoke_subtree_grants(node.id)

    node.parent_id = new_parent_id
    db.session.commit()
    return jsonify(_node_dict(node)), 200


@views_bp.route('/nodes/batch-move', methods=['POST'])
@login_required
# 批量移动节点到同一个新父节点下（左侧树多选拖拽使用）
# Move several nodes under the same new parent (used by multi-select tree drag)
def batch_move_nodes():
    data = request.get_json(silent=True) or {}
    raw_ids = data.get('node_ids')
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({'error': '请选择要移动的节点'}), 400
    if len(raw_ids) > 500:
        return jsonify({'error': '一次最多移动 500 个节点'}), 400

    node_ids = []
    for value in raw_ids:
        try:
            nid = int(value)
        except (TypeError, ValueError):
            return jsonify({'error': '节点参数无效'}), 400
        if nid not in node_ids:
            node_ids.append(nid)

    parent_id = data.get('parent_id')
    if parent_id is not None:
        try:
            parent_id = int(parent_id)
        except (TypeError, ValueError):
            return jsonify({'error': '目标节点不存在'}), 404
        parent = Node.query.get(parent_id)
        if not parent:
            return jsonify({'error': '目标节点不存在'}), 404
        if parent.owner_id != current_user.id:
            return jsonify({'error': '只能移动到自己的节点下'}), 403

    nodes = Node.query.filter(Node.id.in_(node_ids)).all()
    node_by_id = {n.id: n for n in nodes}
    if len(node_by_id) != len(node_ids):
        return jsonify({'error': '部分节点不存在'}), 404
    for node in nodes:
        if node.owner_id != current_user.id:
            return jsonify({'error': '无权操作此节点'}), 403

    # 同时选中祖先和后代时只移动祖先，后代随祖先一起走；与操作顺序无关
    # When both an ancestor and its descendant are selected, move the ancestor only
    selected = set(node_ids)
    parent_of = dict(db.session.query(Node.id, Node.parent_id).all())

    def has_selected_ancestor(nid):
        cur = parent_of.get(nid)
        seen = set()
        while cur is not None and cur not in seen:
            if cur in selected:
                return True
            seen.add(cur)
            cur = parent_of.get(cur)
        return False

    effective_ids = [nid for nid in node_ids if not has_selected_ancestor(nid)]

    # 目标不能是自身，也不能落在任一被移动节点的子树内
    # The target cannot be the node itself or any descendant of a moved node
    if parent_id in effective_ids:
        return jsonify({'error': '不能移动到自身'}), 400
    if parent_id is not None:
        ancestors = set()
        cur = parent_id
        seen = set()
        while cur is not None and cur not in seen:
            ancestors.add(cur)
            seen.add(cur)
            cur = parent_of.get(cur)
        if any(nid in ancestors for nid in effective_ids):
            return jsonify({'error': '不能移动到子节点下'}), 400

    # 目标下同名节点会让 UNIQUE(parent_id, title) 直接 500，这里提前返回 409
    # A duplicate title under the target would violate UNIQUE(parent_id, title)
    target_children = Node.query.filter_by(parent_id=parent_id).all()
    effective_set = set(effective_ids)
    existing_titles = {c.title for c in target_children if c.id not in effective_set}
    moving_titles = set()
    for nid in effective_ids:
        title = node_by_id[nid].title
        if title in existing_titles or title in moving_titles:
            return jsonify({'error': '目标节点下已存在同名节点'}), 409
        moving_titles.add(title)

    # 追加到目标末尾，避免沿用旧父节点下的 sort_order 造成顺序错乱
    # Append to the target's end so old sibling order does not leak in
    base_order = max(
        ((c.sort_order or 0) for c in target_children if c.id not in effective_set),
        default=0,
    )
    moving_into_protected = parent_id is not None and in_protected_subtree(parent)
    for offset, nid in enumerate(effective_ids, start=1):
        node = node_by_id[nid]
        node.parent_id = parent_id
        node.sort_order = base_order + offset
        # 移入受保护子树后节点自动转为最高保密，需收回已有授权
        # Moving under a protected parent makes the subtree protected; drop old grants
        if moving_into_protected:
            revoke_subtree_grants(nid)

    try:
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception('批量移动节点失败')
        return jsonify({'error': '移动节点失败'}), 500

    return jsonify({
        'moved': len(effective_ids),
        'ids': effective_ids,
        'message': f'已移动 {len(effective_ids)} 个节点',
    }), 200


@views_bp.route('/nodes/<int:node_id>/rename', methods=['PUT'])
@login_required
# 重命名节点标题
# Rename a node's title
def rename_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '无权操作此节点'}), 403

    data = request.get_json(force=True)
    new_title = (data.get('title') or '').strip()
    if not new_title:
        return jsonify({'error': '标题不能为空'}), 400
    if new_title == node.title:
        return jsonify(_node_dict(node)), 200

    node.title = new_title
    db.session.commit()
    # 标题会作为分块前缀参与编码，改名后需要重建
    # The title is part of every chunk prefix, so a rename needs a rebuild
    _schedule_embedding(node.id)
    return jsonify(_node_dict(node)), 200


@views_bp.route('/nodes/search', methods=['GET'])
@login_required
# 按标题关键词搜索节点
# Search nodes by title keyword
def search_nodes():
    q = (request.args.get('q') or '').strip()
    type_filter = (request.args.get('type') or '').strip()
    if not q:
        return jsonify({'nodes': []}), 200

    # 只搜索用户有权限访问的节点
    # Only search nodes the user may access
    authorized_ids = set(
        r[0] for r in
        NodePerm.query.filter_by(grantee_id=current_user.id, is_active=True)
        .with_entities(NodePerm.node_id)
        .all()
    )
    query = Node.query.filter(
        db.or_(Node.owner_id == current_user.id, Node.id.in_(authorized_ids)),
        Node.title.contains(q),
    )
    if type_filter in ('document', 'article'):
        query = query.filter(Node.type == type_filter)
    # API 只读对接：排除受保护节点与锁定文章
    # API-key access: exclude protected nodes and locked articles
    if api_key.is_api_request():
        query = query.filter(Node.api_hidden == False, Node.is_locked == False)  # noqa: E712

    nodes = query.order_by(Node.sort_order, Node.created_at).all()
    # API Key 还必须排除“祖先开启文档保护”的子节点；仅看自身 api_hidden 不够
    # API keys must also exclude children of protected ancestors, not just self flags
    if api_key.is_api_request():
        nodes = [n for n in nodes if not _in_api_hidden_subtree(n)]
    else:
        # Web 会话：受保护子树仅所有者可见
        # Web sessions: protected subtrees are owner-only
        nodes = [
            n for n in nodes
            if n.owner_id == current_user.id or not _in_api_hidden_subtree(n)
        ]
    return jsonify({'nodes': [_node_dict(n) for n in nodes]}), 200


@views_bp.route('/nodes/semantic-search', methods=['GET'])
@login_required
# 语义检索：按向量相似度召回，只返回有权限且未锁定的文章
# Semantic search: recall by vector similarity, filtered by permission and lock
def semantic_search_nodes():
    q = (request.args.get('q') or '').strip()
    if not q:
        return jsonify({'results': []}), 200

    allowed, retry_after = _SEMANTIC_LIMITER.allow(f'semantic:{current_user.id}')
    if not allowed:
        resp = jsonify({'error': '尝试过于频繁，请稍后再试'})
        resp.headers['Retry-After'] = str(retry_after)
        return resp, 429

    try:
        limit = int(request.args.get('limit', 10))
    except (TypeError, ValueError):
        limit = 10
    limit = max(1, min(limit, 30))

    if not embedding_available():
        return jsonify({'error': '语义检索不可用：缺少 embedding 依赖或模型文件'}), 503

    try:
        query_vec = embed_query(q)
        conn = vs.connect()
    except Exception:
        logger.exception('语义检索初始化失败')
        return jsonify({'error': '语义检索初始化失败，请查看服务日志'}), 503

    try:
        hits = vs.search(
            conn, query_vec, current_user.id, limit=limit,
            exclude_api_hidden=api_key.is_api_request(),
        )
    except Exception:
        logger.exception('语义检索查询失败')
        return jsonify({'error': '语义检索查询失败'}), 500
    finally:
        conn.close()

    # 批量取节点，避免逐条查询
    # Fetch nodes in one query instead of one by one
    node_ids = [h['node_id'] for h in hits]
    nodes = {}
    if node_ids:
        nodes = {n.id: n for n in Node.query.filter(Node.id.in_(node_ids)).all()}
    # API Key 的语义检索同样按祖先链排除受保护子树
    # Semantic-search API keys must also exclude protected ancestor subtrees
    if api_key.is_api_request():
        nodes = {
            nid: node for nid, node in nodes.items()
            if not _in_api_hidden_subtree(node)
        }
    else:
        # Web 会话：受保护子树仅所有者可见
        # Web sessions: protected subtrees are owner-only
        nodes = {
            nid: node for nid, node in nodes.items()
            if node.owner_id == current_user.id or not _in_api_hidden_subtree(node)
        }

    results = []
    for hit in hits:
        node = nodes.get(hit['node_id'])
        if not node:
            continue
        # 向量已归一化，距离 d 与余弦相似度的关系为 cos = 1 - d^2/2
        # Vectors are normalised, so cosine similarity is 1 - d^2/2
        distance = float(hit['distance'])
        score = max(0.0, min(1.0, 1.0 - (distance * distance) / 2.0))
        results.append({
            'node': _node_dict(node),
            'chunk_index': hit['chunk_index'],
            'snippet': _make_snippet(hit['text']),
            'distance': distance,
            'score': score,
        })

    return jsonify({'results': results}), 200


@views_bp.route('/nodes/index-events', methods=['GET'])
@login_required
# 轮询向量转换事件：把后台异步重建的结果告诉前端做 toast 提示
# Poll vector conversion events so the page can show a toast
def index_events():
    from ..services.index_queue import events_after, latest_seq

    after_raw = request.args.get('after')
    # 首次调用不带 after：只返回游标，避免把历史事件当新事件重复提示
    # Called without `after`: return only the cursor so old events are not replayed
    if after_raw is None:
        return jsonify({'events': [], 'latest': latest_seq()}), 200

    try:
        after = int(after_raw)
    except (TypeError, ValueError):
        after = 0

    events = events_after(after, current_user.id)
    if api_key.is_api_request() and events:
        # API Key 不可看到受保护节点的转换事件标题
        # API keys must not see conversion-event titles of protected nodes
        node_ids = {e['node_id'] for e in events}
        nodes_by_id = {
            n.id: n for n in Node.query.filter(Node.id.in_(node_ids)).all()
        }
        events = [
            e for e in events
            if e['node_id'] in nodes_by_id
            and not _in_api_hidden_subtree(nodes_by_id[e['node_id']])
        ]
    return jsonify({
        'events': events,
        'latest': latest_seq(),
    }), 200


@views_bp.route('/nodes/<int:node_id>/share', methods=['POST'])
@login_required
# 把节点分享给其他用户
# Share a node with another user
def share_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '只有所有者才能分享此节点'}), 403
    if _in_api_hidden_subtree(node):
        return jsonify({'error': '受文档保护的节点不能分享或授权'}), 403

    data = request.get_json(force=True)
    grantee_id = data.get('grantee_id')

    grantee = User.query.get(grantee_id)
    if not grantee or not grantee.is_active:
        return jsonify({'error': '用户不存在或未激活'}), 404

    # 检查是否已有活跃的分享记录
    # Check for an existing active grant
    existing = NodePerm.query.filter_by(
        node_id=node.id, grantee_id=grantee_id
    ).first()

    if existing and existing.is_active:
        return jsonify({'error': '该用户已有访问权限'}), 409

    if not grantee.rsa_public_key:
        return jsonify({'error': '该用户暂未生成加密密钥'}), 400

    if existing:
        existing.is_active = True
        db.session.commit()
    else:
        perm = NodePerm(node_id=node.id, grantor_id=current_user.id, grantee_id=grantee_id)
        db.session.add(perm)
        db.session.commit()

    # 发送邮件通知被分享者（按分享者当前语言生成中/英邮件）
    # Notify the recipient by email, written in the sharer's current language
    from ..services.i18n import t as _t
    send_notification(
        to_email=grantee.email,
        subject=_t('email.share.subject', nickname=current_user.nickname, title=node.title),
        body=_t('email.share.body', nickname=current_user.nickname, title=node.title),
    )

    return jsonify({'message': f'已将「{node.title}」分享给 {grantee.nickname}！'}), 200


@views_bp.route('/nodes/<int:node_id>/share/<int:grantee_id>', methods=['DELETE'])
@login_required
# 取消分享，收回访问权限
# Revoke a share and take the access away
def revoke_share(node_id, grantee_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '只有所有者才能取消分享'}), 403

    perm = NodePerm.query.filter_by(
        node_id=node.id, grantee_id=grantee_id
    ).first()
    if not perm or not perm.is_active:
        return jsonify({'error': '该用户没有访问权限'}), 404

    perm.is_active = False
    db.session.commit()
    return jsonify({'message': '已取消分享'}), 200


@views_bp.route('/nodes/import/batch', methods=['POST'])
@login_required
# 批量导入 JSON 格式的节点数据
# Import nodes from a JSON payload
def batch_import():
    data = request.get_json(force=True)
    nodes_data = data.get('nodes', [])
    if not nodes_data:
        return jsonify({'error': '没有可导入的数据'}), 400
    if len(nodes_data) > 500:
        return jsonify({'error': '一次最多导入 500 个节点'}), 400

    # 先统一校验所有 parent_id：必须存在且属于当前用户
    # Validate every parent_id first: it must exist and belong to the caller
    parent_ids = set()
    for item in nodes_data:
        raw_parent_id = item.get('parent_id')
        if not raw_parent_id:
            continue
        try:
            parent_ids.add(int(raw_parent_id))
        except (TypeError, ValueError):
            return jsonify({'error': '父节点不存在'}), 404
    if parent_ids:
        parents = {
            p.id: p for p in Node.query.filter(Node.id.in_(parent_ids)).all()
        }
        if len(parents) != len(parent_ids):
            return jsonify({'error': '父节点不存在'}), 404
        for parent in parents.values():
            if parent.owner_id != current_user.id:
                return jsonify({'error': '只能导入到自己的节点下'}), 403

    created = 0
    created_nodes = []
    for item in nodes_data:
        title = item.get('title', '').strip()
        parent_id = item.get('parent_id')
        type_ = item.get('type', 'document')
        content = item.get('content', '')

        if not title:
            continue
        if parent_id:
            parent_id = int(parent_id)

        node = Node(
            title=title,
            parent_id=parent_id if parent_id else None,
            type=type_,
            content=content,
            owner_id=current_user.id,
        )
        # 导入时如果有公钥也做加密
        # Encrypt on import as well when a public key exists
        if content and current_user.rsa_public_key:
            enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
            node.content = enc_content
            node.encrypted_key = enc_key

        db.session.add(node)
        created += 1
        created_nodes.append(node)

    db.session.commit()
    # 导入的内容也要进向量库
    # Imported content is indexed too
    for n in created_nodes:
        if n.content:
            _schedule_embedding(n.id)
    return jsonify({'message': f'成功导入 {created} 个节点'}), 201


@views_bp.route('/nodes/import/file', methods=['POST'])
@login_required
# 上传文件并导入为新节点
# Upload a file and import it as a new node
def import_file():
    parent_id = request.form.get('parent_id', type=int)
    parent = None
    if parent_id:
        parent = Node.query.get(parent_id)
        if not parent:
            return jsonify({'error': '目标节点不存在'}), 404
        if parent.owner_id != current_user.id:
            return jsonify({'error': '只能导入到自己的节点下'}), 403
    elif parent_id == 0:
        parent_id = None

    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请选择文件'}), 400

    filename = (file.filename or 'unnamed').strip()
    ext = os.path.splitext(filename)[1].lower()

    # 处理纯文本文件
    # Plain text and source files
    if ext in ('.txt', '.md', '.markdown', '.py', '.js', '.html', '.css', '.json', '.xml', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.log', '.csv', '.tsv', '.sql', '.sh', '.bat', '.rst', '.tex'):
        try:
            content = file.read().decode('utf-8')
        except UnicodeDecodeError:
            content = file.read().decode('latin-1')
        title = filename.rsplit('.', 1)[0]
        file.seek(0)

        # Markdown 导入时把外部图片抓到本地，避免正文外链失效后一片空白
        # Localise remote images on Markdown import so the article stays readable
        if ext in ('.md', '.markdown'):
            content = _localize_markdown_images(content)

        node = Node(
            title=title,
            parent_id=parent_id,
            type='article',
            content=content,
            owner_id=current_user.id,
        )
        if content and current_user.rsa_public_key:
            enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
            node.content = enc_content
            node.encrypted_key = enc_key

        db.session.add(node)
        db.session.commit()
        if node.content:
            _schedule_embedding(node.id)
        return jsonify(_node_dict(node)), 201

    # 处理 Word 文档（.docx 与旧版 .doc）
    # Word documents (.docx and legacy .doc)
    if ext in ('.docx', '.doc'):
        return _import_word(file, parent_id if parent else None, filename)

    # 处理 Excel 文件
    # Excel workbooks
    if ext in ('.xlsx', '.xlsm'):
        return _import_excel(file, parent_id if parent else None)

    return jsonify({'error': f'不支持的文件格式: {ext}'}), 400


# 导入 Word 文档并转成 Markdown（.docx 直接解析，旧版 .doc 先转换）
# Import a Word document as Markdown (.docx is parsed directly, legacy .doc is converted first)
def _import_word(file, parent_id, original_filename=None):
    try:
        import docx  # type: ignore
    except ImportError:
        return jsonify({'error': '服务器未安装 python-docx'}), 500

    filename = (original_filename or getattr(file, 'filename', '') or 'unnamed').strip()
    title = filename.rsplit('.', 1)[0] if '.' in filename else filename

    work_dir = tempfile.mkdtemp(prefix='ops-wiki-word-')
    try:
        try:
            source = _prepare_word_source(file, work_dir)
        except _WordInvalidFormat:
            return jsonify({'error': '无法解析该 Word 文档'}), 400
        except _WordConverterUnavailable:
            return jsonify({'error': '导入 .doc 需要安装 LibreOffice'}), 500
        except _WordConversionFailed:
            return jsonify({'error': 'Word 文档转换失败'}), 400

        try:
            doc = docx.Document(source)
        except Exception:
            return jsonify({'error': '无法解析该 Word 文档'}), 400
        content = _docx_to_markdown(doc)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)

    node = Node(
        title=title,
        parent_id=parent_id,
        type='article',
        content=content,
        owner_id=current_user.id,
    )
    if content and current_user.rsa_public_key:
        enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
        node.content = enc_content
        node.encrypted_key = enc_key

    db.session.add(node)
    db.session.commit()
    if content:
        _schedule_embedding(node.id)
    return jsonify(_node_dict(node)), 201


class _WordConverterUnavailable(Exception):
    '''系统里没有安装 LibreOffice。/ LibreOffice is not installed.'''


class _WordConversionFailed(Exception):
    '''转换工具存在，但没有产出可用文件。/ Converter exists but produced no usable file.'''


class _WordInvalidFormat(Exception):
    '''文件头和扩展名都不像 Word 文档。/ Header and extension do not look like a Word file.'''


_OLE_SIGNATURE = b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1'


# 准备 Word 源文件：ZIP（docx）直接解析；旧版 .doc（OLE/RTF）用 LibreOffice 转 docx
# Prepare the Word source: ZIP/.docx is parsed directly; legacy .doc (OLE/RTF) is
# converted to docx with LibreOffice
def _prepare_word_source(file, work_dir):
    file.seek(0)
    signature = file.read(8)
    file.seek(0)

    # ZIP 头：标准 .docx（也兼容把 .doc 误命名成 zip 容器的情况）
    if signature[:4] == b'PK\x03\x04':
        return file

    # 旧版 Word 97-2003 是 OLE 复合文档；RTF 也常被保存成 .doc
    is_ole = signature == _OLE_SIGNATURE
    is_rtf = signature.lstrip().lower().startswith(b'{\\rtf')
    if not (is_ole or is_rtf):
        raise _WordInvalidFormat()

    src_path = os.path.join(work_dir, 'input.doc')
    file.save(src_path)

    converted = _convert_with_libreoffice(src_path, work_dir)
    if converted:
        return converted

    if not _find_soffice():
        raise _WordConverterUnavailable()
    raise _WordConversionFailed()


# 查找 LibreOffice 命令：PATH 优先，其次 macOS 默认安装位置
# Locate LibreOffice: PATH first, then the default macOS install location
def _find_soffice():
    found = shutil.which('soffice') or shutil.which('libreoffice')
    if found:
        return found
    mac_path = '/Applications/LibreOffice.app/Contents/MacOS/soffice'
    return mac_path if os.path.isfile(mac_path) else None


# LibreOffice 无头转换（跨平台；未安装时返回 None）
# LibreOffice headless conversion (cross-platform; returns None when unavailable)
def _convert_with_libreoffice(src_path, work_dir):
    soffice = _find_soffice()
    if not soffice:
        return None

    out_path = os.path.join(work_dir, 'input.docx')
    profile_dir = os.path.abspath(os.path.join(work_dir, 'lo-profile'))
    cmd = [
        soffice,
        '--headless',
        '--norestore',
        f'-env:UserInstallation=file://{profile_dir}',
        '--convert-to', 'docx',
        '--outdir', work_dir,
        src_path,
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=120)
    except Exception:
        logger.warning('LibreOffice Word 转换失败', exc_info=True)
        return None
    if proc.returncode == 0 and os.path.isfile(out_path):
        return out_path
    logger.warning('LibreOffice Word 转换未产出文件: %s', (proc.stderr or b'')[:500])
    return None


# 把 python-docx 文档转成 Markdown：段落/图片/链接块之间统一空一行
# Convert a python-docx document to Markdown with a blank line between blocks
def _docx_to_markdown(doc):
    from docx.oxml.ns import qn  # type: ignore

    image_rels = _collect_docx_images(doc)
    blocks = []
    for para in doc.paragraphs:
        style = para.style.name if para.style else ''
        blocks.extend(_docx_paragraph_blocks(para, style, image_rels, qn))
    return _join_markdown_blocks(blocks)


# 预提取 Word 内嵌/外链图片，建立 rId → Markdown 图片引用的映射
# Pre-extract embedded/linked Word images and map each rId to a Markdown reference
def _collect_docx_images(doc):
    image_rels = {}
    for rel_id, rel in doc.part.rels.items():
        if 'image' not in rel.reltype:
            continue
        try:
            if rel.is_external:
                # 外链图片（Word 里「链接到文件」）：下载后与内嵌图片同样处理
                # Linked images: download them like embedded ones
                local_url = localize_one(rel.target_ref, _save_image_bytes)
                if local_url:
                    image_rels[rel_id] = f'![image]({local_url})'
                continue

            img = rel.target_part
            ext = os.path.splitext(img.partname)[1] or '.png'
            _fname, url = _save_image_bytes(img.blob, ext)
            image_rels[rel_id] = f'![image]({url})'
        except Exception:
            logger.warning('Word 图片导入失败 rel=%s', rel_id, exc_info=True)
    return image_rels


# 把一个 Word 段落拆成 Markdown block：文本、超链接、图片按原始顺序保留
# Split one Word paragraph into Markdown blocks, preserving text/link/image order
def _docx_paragraph_blocks(para, style, image_rels, qn):
    from docx.text.hyperlink import Hyperlink as DocxHyperlink  # type: ignore
    from docx.text.run import Run as DocxRun  # type: ignore

    heading_prefix = _heading_prefix(style)
    blocks = []
    text_buf = []
    heading_applied = False
    seen_rids = set()

    def flush_text():
        nonlocal text_buf, heading_applied
        text = ''.join(text_buf).strip()
        text_buf = []
        if not text:
            return
        if heading_prefix and not heading_applied:
            blocks.append(f'{heading_prefix}{text}')
            heading_applied = True
        else:
            blocks.append(text)

    def add_images(element):
        for rid in _element_image_rids(element, qn):
            if rid in image_rels and rid not in seen_rids:
                seen_rids.add(rid)
                flush_text()
                blocks.append(image_rels[rid])

    for item in para.iter_inner_content():
        if isinstance(item, DocxHyperlink):
            text = (item.text or '').strip()
            if text:
                url = _safe_md_url(item.url or '')
                if url:
                    text_buf.append(f'[{_escape_md_text(text)}]({_escape_md_url(url)})')
                else:
                    text_buf.append(text)
            add_images(item._element)
            continue

        if not isinstance(item, DocxRun):
            continue
        for child in item._element:
            if child.tag == qn('w:t'):
                if child.text:
                    text_buf.append(child.text)
            elif child.tag == qn('w:tab'):
                text_buf.append('\t')
            elif child.tag in (qn('w:br'), qn('w:cr')):
                text_buf.append(' ')
            else:
                # 图片可能包在 mc:AlternateContent 等容器里
                # Images may be wrapped in containers such as mc:AlternateContent
                add_images(child)

    flush_text()
    return blocks


# 从 XML 元素里收集图片关系 id（DrawingML + 旧版 VML）
# Collect image relationship ids from an XML element (DrawingML + legacy VML)
def _element_image_rids(element, qn):
    rids = []
    for blip in element.iter(qn('a:blip')):
        rid = blip.get(qn('r:embed')) or blip.get(qn('r:link'))
        if rid:
            rids.append(rid)
    for imagedata in element.iter('{urn:schemas-microsoft-com:vml}imagedata'):
        rid = imagedata.get(qn('r:id'))
        if rid:
            rids.append(rid)
    return rids


# Heading 样式 → Markdown 标题前缀（Title / Heading 1-6）
# Heading style to Markdown prefix (Title / Heading 1-6)
def _heading_prefix(style_name):
    if not style_name:
        return ''
    style_name = style_name.strip()
    if style_name.lower() == 'title':
        return '# '
    match = re.match(r'^Heading ([1-6])\b', style_name)
    return ('#' * int(match.group(1)) + ' ') if match else ''


# 只放行安全链接，避免把 javascript:/data: 写进 Markdown
# Allow only safe link schemes so javascript:/data: never reaches Markdown
def _safe_md_url(url):
    url = (url or '').strip()
    if not url:
        return ''
    url = url.split()[0]
    scheme = urlparse(url).scheme.lower()
    if scheme and scheme not in ('http', 'https', 'mailto'):
        return ''
    return url


def _escape_md_text(text):
    return text.replace('\\', '\\\\').replace('[', '\\[').replace(']', '\\]')


def _escape_md_url(url):
    return url.replace(' ', '%20').replace('(', '%28').replace(')', '%29')


# Markdown block 之间统一空一行；收敛多余空行
# Join Markdown blocks with exactly one blank line and collapse extra blank lines
def _join_markdown_blocks(blocks):
    cleaned = [b.strip() for b in blocks if b and b.strip()]
    if not cleaned:
        return ''
    return re.sub(r'\n{3,}', '\n\n', '\n\n'.join(cleaned)).strip()


# 导入 Excel 文件并转成 Markdown 表格
# Import an Excel workbook as Markdown tables
def _import_excel(file, parent_id):
    try:
        import openpyxl  # type: ignore
    except ImportError:
        return jsonify({'error': '服务器未安装 openpyxl'}), 500

    try:
        wb = openpyxl.load_workbook(file, read_only=True, data_only=True)
    except Exception:
        return jsonify({'error': '无法解析该 Excel 文件'}), 400

    md_parts = []
    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]
        md_parts.append(f'## {sheet_name}\n')

        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            md_parts.append('*(空表格)*\n')
            continue

        # 第一行作为表头
        # Use the first row as the header
        header = rows[0]
        md_parts.append('| ' + ' | '.join(str(c or '') for c in header) + ' |')
        md_parts.append('| ' + ' | '.join('---' for _ in header) + ' |')

        # 数据行
        # Data rows
        for row in rows[1:]:
            # 行列对齐，补足长度
            # Pad rows so every row has the header's column count
            cells = list(row) + [None] * (len(header) - len(row))
            md_parts.append('| ' + ' | '.join(str(c or '') for c in cells[:len(header)]) + ' |')

        md_parts.append('')

    wb.close()
    content = '\n'.join(md_parts)
    title = file.filename.rsplit('.', 1)[0]

    node = Node(
        title=title,
        parent_id=parent_id,
        type='article',
        content=content,
        owner_id=current_user.id,
    )

    if content and current_user.rsa_public_key:
        enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
        node.content = enc_content
        node.encrypted_key = enc_key

    db.session.add(node)
    db.session.commit()
    _schedule_embedding(node.id)
    return jsonify(_node_dict(node)), 201


# 校验目标父节点是否属于当前用户
# Verify the target parent node belongs to the caller
def _check_parent_owner(parent_id):
    if parent_id:
        parent = Node.query.get(parent_id)
        if not parent:
            return None, (jsonify({'error': '目标节点不存在'}), 404)
        if parent.owner_id != current_user.id:
            return None, (jsonify({'error': '只能导入到自己的节点下'}), 403)
    return parent_id, None


@views_bp.route('/nodes/<int:parent_id>/import', methods=['POST'])
@login_required
# 导入 Markdown/纯文本文件到指定父节点下
# Import a Markdown or plain text file under the given parent
def import_to_node(parent_id):
    real_parent_id, err = _check_parent_owner(parent_id)
    if err:
        return err

    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请选择文件'}), 400

    filename = (file.filename or 'unnamed').strip()
    ext = os.path.splitext(filename)[1].lower()

    if ext not in ('.txt', '.md', '.markdown', '.py', '.js', '.html', '.css', '.json',
                   '.xml', '.yaml', '.yml', '.toml', '.ini', '.cfg', '.conf', '.log',
                   '.csv', '.tsv', '.sql', '.sh', '.bat', '.rst', '.tex'):
        return jsonify({'error': f'不支持的文件格式: {ext}，请使用 Markdown 导入'}), 400

    try:
        content = file.read().decode('utf-8')
    except UnicodeDecodeError:
        content = file.read().decode('latin-1')
    title = filename.rsplit('.', 1)[0]

    # Markdown 导入时把外部图片抓到本地（其它源码文件按纯文本处理）
    # Localise remote images for Markdown input only
    if ext in ('.md', '.markdown'):
        content = _localize_markdown_images(content)

    node = Node(
        title=title,
        parent_id=real_parent_id,
        type='article',
        content=content,
        owner_id=current_user.id,
    )
    if content and current_user.rsa_public_key:
        enc_content, enc_key = encrypt_content(content, current_user.rsa_public_key)
        node.content = enc_content
        node.encrypted_key = enc_key

    db.session.add(node)
    db.session.commit()
    _schedule_embedding(node.id)
    return jsonify(_node_dict(node)), 201


@views_bp.route('/nodes/<int:parent_id>/import-word', methods=['POST'])
@login_required
# 导入 Word 文档到指定父节点下
# Import a Word document under the given parent
def import_word_to_node(parent_id):
    real_parent_id, err = _check_parent_owner(parent_id)
    if err:
        return err

    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请选择文件'}), 400

    filename = (file.filename or 'unnamed').strip()
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.docx', '.doc'):
        return jsonify({'error': '仅支持 .doc/.docx 格式'}), 400

    return _import_word(file, real_parent_id, filename)


@views_bp.route('/nodes/<int:parent_id>/import-excel', methods=['POST'])
@login_required
# 导入 Excel 文件到指定父节点下
# Import an Excel workbook under the given parent
def import_excel_to_node(parent_id):
    real_parent_id, err = _check_parent_owner(parent_id)
    if err:
        return err

    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请选择文件'}), 400

    filename = (file.filename or 'unnamed').strip()
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ('.xlsx', '.xlsm', '.xls'):
        return jsonify({'error': '仅支持 .xlsx/.xls 格式'}), 400

    return _import_excel(file, real_parent_id)


@views_bp.route('/nodes/batch-authorize', methods=['POST'])
@login_required
# 批量授权或撤销节点权限
# Grant or revoke node permissions in bulk
def batch_authorize():
    data = request.get_json(force=True)
    node_ids = data.get('node_ids', [])
    user_ids = data.get('user_ids', [])
    is_active = data.get('is_active', True)
    recursive = data.get('recursive', False)

    if not node_ids or not user_ids:
        return jsonify({'error': '节点和用户不能为空'}), 400

    # 收集需要操作的节点 ID（含子节点）
    # Collect the target node ids, optionally including descendants
    target_node_ids = set(node_ids)
    if recursive:
        for nid in node_ids:
            target_node_ids.update(_get_subtree_ids(nid))

    # 校验所有节点都属于当前用户
    # Verify every node belongs to the caller
    nodes = Node.query.filter(Node.id.in_(target_node_ids)).all()
    for n in nodes:
        if n.owner_id != current_user.id:
            return jsonify({'error': f'无权操作节点 {n.id}'}), 403
    # 受保护子树不能授权给他人；撤销仍放行以便清理历史授权
    # Protected subtrees cannot be granted; revoke stays allowed for cleanup
    if is_active and any(_in_api_hidden_subtree(n) for n in nodes):
        return jsonify({'error': '受文档保护的节点不能分享或授权'}), 403

    # 校验所有目标用户
    # Verify every target user exists
    grantees = User.query.filter(User.id.in_(user_ids)).all()
    if len(grantees) != len(user_ids):
        return jsonify({'error': '部分用户不存在'}), 404

    granted, revoked = 0, 0
    for node_id in target_node_ids:
        for grantee_id in user_ids:
            perm = NodePerm.query.filter_by(
                node_id=node_id, grantee_id=grantee_id
            ).first()

            if is_active:
                # 授权
                # Grant
                if perm and perm.is_active:
                    continue
                if perm:
                    perm.is_active = True
                else:
                    db.session.add(NodePerm(
                        node_id=node_id,
                        grantor_id=current_user.id,
                        grantee_id=grantee_id,
                    ))
                granted += 1
            else:
                # 撤销
                # Revoke
                if perm and perm.is_active:
                    perm.is_active = False
                    revoked += 1

    db.session.commit()

    msg = f'已授权 {granted} 条' if is_active else f'已撤销 {revoked} 条'
    return jsonify({'message': msg}), 200


@views_bp.route('/nodes/<int:node_id>/transfer', methods=['POST'])
@login_required
# 转让节点所有权给其他用户
# Transfer node ownership to another user
def transfer_node(node_id):
    node = Node.query.get_or_404(node_id)
    if node.owner_id != current_user.id:
        return jsonify({'error': '只有所有者才能转让'}), 403

    data = request.get_json(force=True)
    new_owner_id = data.get('new_owner_id')
    recursive = data.get('recursive', False)

    new_owner = User.query.get(new_owner_id)
    if not new_owner or not new_owner.is_active:
        return jsonify({'error': '目标用户不存在或未激活'}), 404

    # 受保护子树（含开启保护的祖先）禁止转让；递归转让不得带走受保护子节点
    # Protected subtrees (including protected ancestors) cannot be transferred;
    # recursive transfers must not include any protected descendant
    if _in_api_hidden_subtree(node):
        return jsonify({'error': '受文档保护的节点不能转让'}), 403
    subtree_ids = _get_subtree_ids(node_id) if recursive else []
    if subtree_ids:
        descendants = Node.query.filter(Node.id.in_(subtree_ids)).all()
        if any(_in_api_hidden_subtree(child) for child in descendants):
            return jsonify({'error': '受文档保护的节点不能转让'}), 403

    # 如果文章内容加密，需要用当前所有者私钥解密，再用新所有者公钥重新加密
    # When encrypted, decrypt with the current owner's key and re-encrypt for the new owner
    if node.encrypted_key and node.content:
        try:
            plaintext = decrypt_content(node.content, node.encrypted_key, current_user.rsa_private_key)
        except Exception:
            logger.exception('Decryption failed for node %d during transfer', node.id)
            return jsonify({'error': '解密内容失败，无法转让'}), 500

        if new_owner.rsa_public_key:
            enc_content, enc_key = encrypt_content(plaintext, new_owner.rsa_public_key)
            node.content = enc_content
            node.encrypted_key = enc_key
        else:
            node.content = plaintext
            node.encrypted_key = None

    node.owner_id = new_owner_id
    transferred = 1

    # 递归转让子节点
    # Transfer descendants recursively
    if recursive:
        for sid in subtree_ids:
            child = Node.query.get(sid)
            if child and child.owner_id == current_user.id:
                if child.encrypted_key and child.content:
                    try:
                        plaintext = decrypt_content(child.content, child.encrypted_key, current_user.rsa_private_key)
                        if new_owner.rsa_public_key:
                            enc_content, enc_key = encrypt_content(plaintext, new_owner.rsa_public_key)
                            child.content = enc_content
                            child.encrypted_key = enc_key
                        else:
                            child.content = plaintext
                            child.encrypted_key = None
                    except Exception:
                        logger.exception('Decryption failed for child node %d during transfer', child.id)
                        continue
                child.owner_id = new_owner_id
                transferred += 1

    db.session.commit()
    return jsonify({'message': f'已转让 {transferred} 个节点给 {new_owner.nickname or new_owner.email}'}), 200


@views_bp.route('/images/upload', methods=['POST'])
@login_required
# 上传本地图片（markdown 写作用），统一重命名后存入 imgs 目录，返回可插入的访问 URL
# Upload an editor image, rename it into the image directory, return its URL
def upload_image():
    file = request.files.get('file')
    if not file:
        return jsonify({'error': '请选择图片文件'}), 400

    filename = (file.filename or 'unnamed').strip()
    ext = os.path.splitext(filename)[1].lower()
    # 仅允许常见图片格式
    # Only allow common image formats
    allowed = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg')
    if ext not in allowed:
        return jsonify({'error': f'不支持的图片格式: {ext}'}), 400

    max_bytes = 20 * 1024 * 1024
    if file.content_length and file.content_length > max_bytes:
        return jsonify({'error': '图片超过 20MB'}), 400

    try:
        img_bytes = file.read()
    except Exception:
        return jsonify({'error': '读取图片失败'}), 400
    if len(img_bytes) > max_bytes:
        return jsonify({'error': '图片超过 20MB'}), 400

    # 按魔数识别真实格式，拒绝把 HTML/脚本改名成 .png 上传
    # Sniff the real format and reject HTML/scripts renamed to .png
    ext = _sniff_image_ext(img_bytes)
    if not ext:
        return jsonify({'error': '图片内容无效'}), 400

    try:
        fname, url = _save_image_bytes(img_bytes, ext)
    except Exception:
        logger.exception('保存上传图片失败')
        return jsonify({'error': '保存图片失败'}), 500

    return jsonify({'url': f'/{url}', 'filename': fname}), 201


@views_bp.route('/images/localize-external', methods=['POST'])
@login_required
# 启动「全库外链图片转本地」后台任务（仅登录用户；API Key 被只读守卫拦截）
# Start the background job that localises every remote image in your articles
def start_external_image_localization():
    from ..services.image_jobs import start as start_job

    started, status_code, snapshot = start_job(
        current_user.id,
        current_app._get_current_object(),
        _save_image_bytes,
    )
    message = '外链图片转换任务已开始' if started else '已有转换任务在进行中'
    return jsonify({'message': message, 'job': snapshot}), status_code


@views_bp.route('/images/localize-external/status', methods=['GET'])
@login_required
# 查询后台任务进度 / Poll the background job progress
def external_image_localization_status():
    from ..services.image_jobs import get_status

    return jsonify({'job': get_status(current_user.id)}), 200


@views_bp.route('/users', methods=['GET'])
@login_required
# 列出可分享的用户（排除自己）
# List users available for sharing, excluding yourself
def list_users():
    users = User.query.filter(
        User.is_active.is_(True), User.id != current_user.id
    ).order_by(User.nickname).all()
    return jsonify({
        'users': [{
            'id': u.id,
            'nickname': u.nickname,
            'email': u.email,
            'is_active': u.is_active,
        } for u in users]
    }), 200
