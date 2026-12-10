'''
管理员蓝图：用户列表、新建、编辑、重置密码、审批与停用。
Admin blueprint: list, create, edit, reset-password, approve and deactivate users.
'''
import logging

from flask import Blueprint, current_app, jsonify, request
from flask_login import current_user

from ..core.extensions import db
from ..models import User
from ..services.decorators import admin_required
from ..services.users import DEFAULT_PASSWORD, email_error, provision_user

admin_bp = Blueprint('admin', __name__)
logger = logging.getLogger(__name__)

# 昵称长度上限，与 User.nickname 的 String(80) 一致
# Nickname limit, matching User.nickname String(80)
_NICKNAME_MAX = 80


# 把用户对象转成字典（供管理面板展示；绝不包含密码与 API Key 明文/哈希）
# Serialise a user for the admin panel; never include passwords or key material
def _user_dict(user: User) -> dict:
    return {
        'id': user.id,
        'email': user.email,
        'nickname': user.nickname,
        'is_active': user.is_active,
        'is_admin': user.is_admin,
        'created_at': user.created_at.isoformat() if user.created_at else None,
        'last_login_at': user.last_login_at.isoformat() if user.last_login_at else None,
        'must_change_password': bool(user.must_change_password),
        'has_api_key': any(k.is_active for k in user.api_keys),
    }


def _nickname_error(nickname: str) -> str | None:
    if len(nickname) > _NICKNAME_MAX:
        return '昵称过长'
    return None


# 管理员查看所有用户列表（按注册时间倒序）
# List every user, newest first
@admin_bp.route('/users', methods=['GET'])
@admin_required
def list_users():
    users = User.query.order_by(User.created_at.desc()).all()
    return jsonify({'users': [_user_dict(u) for u in users]}), 200


# 管理员新建用户：初始密码固定，首次登录强制修改；邮箱必填且唯一
# Create a user: fixed initial password with a forced change at first login;
# the email is required and unique
@admin_bp.route('/users', methods=['POST'])
@admin_required
def create_user():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip().lower()
    nickname = (data.get('nickname') or '').strip()

    error = email_error(email)
    if error:
        return jsonify({'error': error}), 400
    if not nickname:
        nickname = email.split('@')[0][: _NICKNAME_MAX]
    error = _nickname_error(nickname)
    if error:
        return jsonify({'error': error}), 400
    if User.query.filter(db.func.lower(User.email) == email).first():
        return jsonify({'error': '该邮箱已被注册'}), 409

    user = provision_user(
        email=email,
        password=DEFAULT_PASSWORD,
        nickname=nickname,
        is_admin=False,
        is_active=True,
        must_change_password=True,
    )
    db.session.commit()
    logger.info('admin.create_user id=%s email=%s by=%s', user.id, email, current_user.id)
    return jsonify({**_user_dict(user), 'message': '用户已创建'}), 201


# 管理员编辑用户资料（昵称、邮箱）。邮箱一经绑定不能解绑；可以换绑但不能清空
# Edit a user's profile (nickname, email). A bound email can be replaced but
# never cleared
@admin_bp.route('/users/<int:user_id>', methods=['PUT'])
@admin_required
def update_user(user_id):
    user = User.query.get_or_404(user_id)
    data = request.get_json(silent=True) or {}

    if 'nickname' in data:
        nickname = (data.get('nickname') or '').strip()
        error = _nickname_error(nickname)
        if error:
            return jsonify({'error': error}), 400
        user.nickname = nickname

    if 'email' in data:
        email = (data.get('email') or '').strip().lower()
        if not email:
            # 绑定过的邮箱不允许清空；本就未绑定的账号也不允许在此置空
            # A bound email cannot be unbound; an empty value is never accepted
            if user.email:
                return jsonify({'error': '邮箱绑定后不能解绑'}), 400
            return jsonify({'error': '邮箱不能为空'}), 400
        error = email_error(email)
        if error:
            return jsonify({'error': error}), 400
        duplicate = User.query.filter(
            db.func.lower(User.email) == email,
            User.id != user.id,
        ).first()
        if duplicate:
            return jsonify({'error': '该邮箱已被注册'}), 409
        user.email = email

    # 管理员角色指派 / 收回（离职移交场景）：不能取消自己，避免把自己锁在门外
    # Grant or revoke the admin role (handover); never allow self-revocation
    if 'is_admin' in data:
        desired = bool(data.get('is_admin'))
        if not desired and user.id == current_user.id:
            return jsonify({'error': '不能取消自己的管理员权限'}), 400
        if not desired and not (user.email or '').strip():
            # 未绑定邮箱的管理员只能用 “admin” 别名登录，取消角色后会彻底无法登录
            # An admin without a bound email can only log in via the alias; it would lock out
            return jsonify({'error': '该账号未绑定邮箱，取消管理员后将无法登录'}), 400
        if desired != bool(user.is_admin):
            user.is_admin = desired
            logger.warning(
                'admin.change_role id=%s is_admin=%s by=%s',
                user.id, desired, current_user.id,
            )

    db.session.commit()
    logger.info('admin.update_user id=%s by=%s', user.id, current_user.id)
    return jsonify({**_user_dict(user), 'message': '已保存'}), 200


# 管理员重置用户密码为初始密码，并要求用户下次登录时强制修改（不能重置自己）
# Reset a user's password to the default and force a change at next login
# (an admin cannot reset their own password)
@admin_bp.route('/users/<int:user_id>/reset-password', methods=['POST'])
@admin_required
def reset_password(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        return jsonify({'error': '不能重置自己的密码'}), 400
    user.set_password(DEFAULT_PASSWORD)
    user.must_change_password = True
    db.session.commit()
    logger.warning(
        'admin.reset_password id=%s by=%s min_len=%s',
        user_id, current_user.id,
        current_app.config.get('MIN_PASSWORD_LENGTH'),
    )
    return jsonify({**_user_dict(user), 'message': '密码已重置'}), 200


# 管理员审批通过用户注册
# Approve a pending registration
@admin_bp.route('/users/<int:user_id>/approve', methods=['POST'])
@admin_required
def approve_user(user_id):
    user = User.query.get_or_404(user_id)
    user.is_active = True
    db.session.commit()
    return jsonify({**_user_dict(user), 'message': '用户已激活'}), 200


# 管理员停用用户（不能停用自己）
# Deactivate a user (an admin cannot deactivate themselves)
@admin_bp.route('/users/<int:user_id>/deactivate', methods=['POST'])
@admin_required
def deactivate_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        return jsonify({'error': '不能停用自己的账户'}), 400
    user.is_active = False
    db.session.commit()
    return jsonify({**_user_dict(user), 'message': '用户已停用'}), 200
