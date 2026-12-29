'''
文档保护（最高保密）辅助：受保护子树判定与授权记录清理。
Document-protection (top-secret) helpers: protected-subtree detection and grant cleanup.

规则 / Rules:
    - 节点自身或任一祖先开启 api_hidden，即属于受保护子树
      A node is protected when it or any ancestor has api_hidden enabled
    - 受保护子树只允许所有者在 Web 界面访问，API 不可读
    - 受保护子树不能分享 / 批量授权 / 转让；开启保护时自动收回已有授权
      Protected subtrees are owner-only in the web UI, unreadable via the API,
      cannot be shared / granted / transferred, and lose existing grants when
      protection is enabled
'''
from __future__ import annotations

from ..core.extensions import db
from ..models import Node, NodePermission


# 判断节点是否位于已开启文档保护的子树内（含自身）
# Whether the node sits inside a protected subtree (including itself)
def in_protected_subtree(node: Node | None) -> bool:
    current = node
    seen: set[int] = set()
    while current is not None:
        if current.id in seen:
            break
        seen.add(current.id)
        if current.api_hidden:
            return True
        current = current.parent
    return False


# 收集节点的全部后代 ID（不含自身）
# Collect every descendant id of a node (excluding the node itself)
def collect_subtree_ids(root_id: int) -> list[int]:
    ids: list[int] = []
    seen: set[int] = {root_id}
    stack = [root_id]
    while stack:
        parent_id = stack.pop()
        child_ids = [
            row[0]
            for row in Node.query.with_entities(Node.id)
            .filter_by(parent_id=parent_id)
            .all()
        ]
        for child_id in child_ids:
            if child_id in seen:
                continue
            seen.add(child_id)
            ids.append(child_id)
            stack.append(child_id)
    return ids


# 收回节点及其整棵子树上的有效授权（不提交事务，由调用方决定）
# Revoke active grants on a node and its whole subtree (caller commits)
def revoke_subtree_grants(root_id: int) -> int:
    node_ids = [root_id] + collect_subtree_ids(root_id)
    return NodePermission.query.filter(
        NodePermission.node_id.in_(node_ids),
        NodePermission.is_active.is_(True),
    ).update({'is_active': False}, synchronize_session=False)


# 启动时清理历史数据：受保护子树（含祖先受保护的子节点）不得保留有效授权
# Startup cleanup: protected subtrees (including children of protected ancestors)
# must not keep active grants
def revoke_grants_in_protected_subtrees() -> int:
    roots = Node.query.filter(Node.api_hidden.is_(True)).all()
    if not roots:
        return 0
    node_ids: set[int] = set()
    for root in roots:
        node_ids.add(root.id)
        node_ids.update(collect_subtree_ids(root.id))
    if not node_ids:
        return 0
    revoked = NodePermission.query.filter(
        NodePermission.node_id.in_(node_ids),
        NodePermission.is_active.is_(True),
    ).update({'is_active': False}, synchronize_session=False)
    if revoked:
        db.session.commit()
    return revoked
