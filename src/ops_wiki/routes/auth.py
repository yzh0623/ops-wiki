'''
认证蓝图：注册（含 RSA 密钥生成）、登录、登出、session 检查、
强制改密与 API Key 自助管理。
Auth blueprint: register (with RSA key generation), login, logout, session
check, forced password change and self-service API key management.
'''
import hmac
import logging
import re
from datetime import datetime

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..core.extensions import db
from ..models import User
from ..services.api_key import get_default_key, rotate_default_key
from ..services.crypto import generate_key_pair
from ..services.security import (
    SlidingWindowLimiter,
    client_ip,
    password_error,
    verify_totp,
)
from ..services.users import ADMIN_ALIAS, DEFAULT_PASSWORD

auth_bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

# 邮箱格式校验：够用即可，不追求完整 RFC
# Pragmatic email validation; full RFC correctness is not the goal
_EMAIL_RE = re.compile(r'.+@.+\..+')

# 未知账号也跑一次 scrypt，降低登录时序枚举
# Run one scrypt hash for unknown accounts to reduce timing-based enumeration
_DUMMY_PASSWORD_HASH = generate_password_hash('ops-wiki-dummy-password')

# 登录失败限流：同一 IP 20 次/5 分钟，同一账号 10 次/15 分钟
# Login failure limits: 20 per IP / 5 min, 10 per account / 15 min
_LOGIN_IP_LIMITER = SlidingWindowLimiter(20, 300)
_LOGIN_EMAIL_LIMITER = SlidingWindowLimiter(10, 900)
_REGISTER_IP_LIMITER = SlidingWindowLimiter(5, 3600)
# 改密失败限流：同一账号 10 次/15 分钟（防止会话被盗后爆破旧密码）
# Password-change failure limit: 10 per account / 15 min
_PASSWORD_LIMITER = SlidingWindowLimiter(10, 900)
# API Key 轮换限流：同一账号每小时 5 次
# API key rotation limit: 5 per account per hour
_KEY_ROTATE_LIMITER = SlidingWindowLimiter(5, 3600)


# 把 user 对象转成字典，统一接口返回格式
# Serialise a user into the shared response shape
def _user_dict(user: User) -> dict:
    return {
        'id': user.id,
        'email': user.email,
        'nickname': user.nickname,
        'is_admin': user.is_admin,
        'is_active': user.is_active,
        'must_change_password': bool(user.must_change_password),
    }


def _too_many(retry_after: int):
    resp = jsonify({'error': '尝试过于频繁，请稍后再试'})
    resp.headers['Retry-After'] = str(retry_after)
    return resp, 429


# 公开的登录页配置（不含任何秘密；bootstrap 仅在“管理员从未登录且仍为初始密码”时返回）
# Public login-page config (no secrets); bootstrap details are returned only while
# the bootstrapped admin has never logged in and still has the initial password
@auth_bp.route('/config', methods=['GET'])
def auth_config():
    admin = User.query.filter(User.is_admin.is_(True), User.email == '').first()
    bootstrap_pending = bool(
        admin and admin.must_change_password and admin.last_login_at is None
    )
    return jsonify({
        'registration_enabled': bool(current_app.config.get('ALLOW_REGISTRATION')),
        'totp_required': bool(current_app.config.get('TOTP_SECRET')),
        'bootstrap': {
            'show': bootstrap_pending,
            'username': ADMIN_ALIAS,
            'password': DEFAULT_PASSWORD,
        },
    }), 200


# 新用户注册；公开注册默认关闭，首个用户需 setup token 且自动成为管理员
# Register a user; public registration is off by default and the first user needs a setup token
@auth_bp.route('/register', methods=['POST'])
def register():
    if not current_app.config.get('ALLOW_REGISTRATION'):
        return jsonify({'error': '注册已关闭'}), 403

    allowed, retry_after = _REGISTER_IP_LIMITER.allow(f'register:ip:{client_ip()}')
    if not allowed:
        logger.warning('auth.register rate_limited ip=%s', client_ip())
        return _too_many(retry_after)

    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip()
    password = data.get('password') or ''
    nickname = (data.get('nickname') or '').strip()

    # 累积所有校验错误，一次性返回（前端按 '; ' 拆分展示）
    # Collect every validation error and return them at once for the client
    errors = []
    if not email:
        errors.append('邮箱不能为空')
    elif not _EMAIL_RE.match(email):
        errors.append('邮箱格式不正确')
    error = password_error(
        password,
        int(current_app.config.get('MIN_PASSWORD_LENGTH', 12)),
    )
    if error:
        errors.append(error)
    if errors:
        return jsonify({'error': '; '.join(errors)}), 400

    if User.query.filter_by(email=email).first():
        return jsonify({'error': '该邮箱已被注册'}), 409

    is_first_user = User.query.count() == 0
    if is_first_user:
        # 空库时绝不允许公网陌生人直接成为 admin：必须提供本机 setup token
        # Never let a public stranger become admin on an empty DB: require a local setup token
        setup_token = (data.get('setup_token') or '').strip()
        expected = current_app.config.get('SETUP_TOKEN') or ''
        if not expected or not hmac.compare_digest(setup_token, expected):
            logger.warning('auth.register first_user_rejected ip=%s', client_ip())
            return jsonify({'error': '初始化令牌错误'}), 403

    user = User(email=email, nickname=nickname)
    user.set_password(password)
    # 首个用户直接可用；后续用户需管理员审批
    # The first user is usable immediately; others wait for admin approval
    user.is_active = True if is_first_user else False
    user.is_admin = True if is_first_user else False

    # 为新用户生成 RSA 密钥对（私钥只存在服务端）
    # Generate the RSA key pair; the private key never leaves the server
    private_pem, public_pem = generate_key_pair()
    user.rsa_public_key = public_pem
    user.rsa_private_key = private_pem

    db.session.add(user)
    db.session.commit()
    logger.info(
        'auth.register success ip=%s email=%s admin=%s active=%s',
        client_ip(), email, user.is_admin, user.is_active,
    )

    return jsonify({**_user_dict(user), 'message': '注册成功'}), 201


# 解析登录标识：邮箱直接按邮箱查；固定别名 “admin” 只对尚未绑定邮箱的管理员生效
# Resolve the login identifier: emails match by email; the fixed alias “admin”
# only resolves to an administrator that has not bound an email yet
def _resolve_login_user(identifier: str) -> User | None:
    if not identifier:
        return None
    if '@' in identifier:
        # 邮箱查找不区分大小写（新建用户统一小写存储，老用户保持原样也能命中）
        # Case-insensitive email lookup; newly created users are lowercased
        return User.query.filter(
            db.func.lower(User.email) == identifier.lower()
        ).first()
    if identifier.lower() == ADMIN_ALIAS:
        return User.query.filter(
            User.is_admin.is_(True), User.email == ''
        ).first()
    return None


# 用户登录（账号 = 邮箱，或未绑定邮箱管理员的 “admin” 别名；密码 + 可选 TOTP；账号需已激活）
# Log in (account = email, or the “admin” alias for an admin without a bound
# email; password + optional TOTP; the account must be active)
@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get('email') or data.get('account') or '').strip()
    password = data.get('password') or ''
    code = (data.get('totp') or '').strip()

    ip = client_ip()
    ident_key = f'login:id:{identifier.lower()}'
    ip_blocked = _LOGIN_IP_LIMITER.retry_after(f'login:ip:{ip}')
    ident_blocked = _LOGIN_EMAIL_LIMITER.retry_after(ident_key)
    if ip_blocked or ident_blocked:
        logger.warning('auth.login rate_limited ip=%s account=%s', ip, identifier)
        return _too_many(max(ip_blocked, ident_blocked))

    user = _resolve_login_user(identifier)
    # 账号不存在与密码错误返回同一条提示，避免暴露账号是否注册
    # Same message for unknown account and wrong password, to avoid account probing
    if not user:
        # 仍然执行一次 scrypt，避免通过响应时间判断账号是否存在
        # Still run one scrypt so response timing does not reveal whether the account exists
        check_password_hash(_DUMMY_PASSWORD_HASH, password)
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(ident_key)
        logger.info('auth.login failed ip=%s account=%s reason=unknown_user', ip, identifier)
        return jsonify({'error': '账号或密码错误'}), 401

    if not user.check_password(password):
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(ident_key)
        logger.info('auth.login failed ip=%s account=%s reason=bad_password', ip, identifier)
        return jsonify({'error': '账号或密码错误'}), 401

    if not user.is_active:
        logger.info('auth.login rejected ip=%s account=%s reason=inactive', ip, identifier)
        return jsonify({'error': '账户待审批，请联系管理员'}), 403

    totp_secret = current_app.config.get('TOTP_SECRET') or ''
    if totp_secret and not verify_totp(totp_secret, code):
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(ident_key)
        logger.info('auth.login failed ip=%s account=%s reason=bad_totp', ip, identifier)
        return jsonify({'error': '两步验证码错误'}), 401

    # 登录成功：清掉旧 session 数据并开启 12 小时持久会话
    # On success: clear stale session data and start a 12-hour permanent session
    session.clear()
    login_user(user, remember=False)
    session.permanent = True
    # 记录最近登录时间（管理面板展示；引导提示在首次登录后永久消失）
    # Record the last login time (admin panel display; the bootstrap hint
    # disappears permanently after the first login)
    user.last_login_at = datetime.utcnow()
    db.session.commit()
    _LOGIN_EMAIL_LIMITER.reset(ident_key)
    logger.info('auth.login success ip=%s account=%s user_id=%s', ip, identifier, user.id)
    return jsonify(_user_dict(user)), 200


# 登出：清空 session 与 cookie
# Log out: clear the session and the cookie
@auth_bp.route('/logout', methods=['POST'])
def logout():
    user_id = getattr(current_user, 'id', None)
    session.clear()
    logout_user()
    logger.info('auth.logout ip=%s user_id=%s', client_ip(), user_id)
    resp = jsonify({'message': '已登出'})
    resp.set_cookie('session', '', expires=0, max_age=0)
    return resp, 200


# 获取当前登录用户信息
# Return the currently logged-in user
@auth_bp.route('/me', methods=['GET'])
def me():
    if not current_user.is_authenticated:
        return jsonify({'error': '未登录'}), 401
    return jsonify(_user_dict(current_user)), 200


# 修改自己的密码：验证当前密码；新密码须满足强度且不得等于初始密码/当前密码/账号
# Change one's own password: verify the current one; the new password must meet
# the strength policy and differ from the default/current password and the account
@auth_bp.route('/change-password', methods=['POST'])
def change_password():
    if not current_user.is_authenticated:
        return jsonify({'error': '未登录'}), 401

    limit_key = f'pwd:{current_user.id}'
    blocked = _PASSWORD_LIMITER.retry_after(limit_key)
    if blocked:
        return _too_many(blocked)

    data = request.get_json(silent=True) or {}
    current_password = data.get('current_password') or ''
    new_password = data.get('new_password') or ''

    if not current_user.check_password(current_password):
        _PASSWORD_LIMITER.hit(limit_key)
        logger.info('auth.change_password failed user_id=%s reason=bad_current', current_user.id)
        return jsonify({'error': '当前密码不正确'}), 400

    errors = []
    error = password_error(
        new_password,
        int(current_app.config.get('MIN_PASSWORD_LENGTH', 12)),
    )
    if error:
        errors.append(error)
    if new_password == DEFAULT_PASSWORD:
        errors.append('新密码不能与初始密码相同')
    if new_password and new_password == current_password:
        errors.append('新密码不能与当前密码相同')
    if new_password and (current_user.email or ADMIN_ALIAS):
        ident = (current_user.email or ADMIN_ALIAS).lower()
        if new_password.lower() == ident:
            errors.append('新密码不能与账号或邮箱相同')
    if errors:
        _PASSWORD_LIMITER.hit(limit_key)
        return jsonify({'error': '; '.join(errors)}), 400

    current_user.set_password(new_password)
    current_user.must_change_password = False
    db.session.commit()
    _PASSWORD_LIMITER.reset(limit_key)
    logger.info('auth.change_password success user_id=%s', current_user.id)
    return jsonify({'message': '密码已更新', 'must_change_password': False}), 200


# 修改自己的昵称（邮箱只能在管理员“用户管理”中变更，此处不开放）
# Update one's own nickname (email changes live in the admin user management only)
@auth_bp.route('/profile', methods=['PUT'])
def update_profile():
    if not current_user.is_authenticated:
        return jsonify({'error': '未登录'}), 401
    data = request.get_json(silent=True) or {}
    if 'nickname' in data:
        nickname = (data.get('nickname') or '').strip()
        if len(nickname) > 80:
            return jsonify({'error': '昵称过长'}), 400
        current_user.nickname = nickname
    db.session.commit()
    return jsonify({**_user_dict(current_user), 'message': '已保存'}), 200


# 查看自己的 API Key（只返回前缀等非敏感信息；明文只在轮换时返回一次）
# View one's own API key (metadata only; the plaintext is returned once on rotation)
@auth_bp.route('/api-key', methods=['GET'])
def my_api_key():
    if not current_user.is_authenticated:
        return jsonify({'error': '未登录'}), 401
    # 所有账号（含管理员）都可自助管理自己的 Key；但任何人都看不到别人的 Key
    # Every account, admins included, manages its own key; nobody sees other users' keys
    row = get_default_key(current_user)
    if row is None:
        return jsonify({'has_key': False}), 200
    return jsonify({
        'has_key': True,
        'key_prefix': row.key_prefix,
        'created_at': row.created_at.isoformat() if row.created_at else None,
        'last_used_at': row.last_used_at.isoformat() if row.last_used_at else None,
    }), 200


# 轮换自己的 API Key：旧 Key 立即失效，新明文仅在本次响应中出现一次
# Rotate one's own API key: the old one is revoked immediately and the new
# plaintext appears exactly once, in this response
@auth_bp.route('/api-key/regenerate', methods=['POST'])
def regenerate_api_key():
    if not current_user.is_authenticated:
        return jsonify({'error': '未登录'}), 401

    limit_key = f'keyrot:{current_user.id}'
    blocked = _KEY_ROTATE_LIMITER.retry_after(limit_key)
    if blocked:
        return _too_many(blocked)
    _KEY_ROTATE_LIMITER.hit(limit_key)

    plain, row = rotate_default_key(current_user)
    # 日志只记录前缀，绝不落明文
    # Log the prefix only; never log the plaintext
    logger.info('auth.api_key rotated user_id=%s prefix=%s', current_user.id, row.key_prefix)
    return jsonify({
        'key': plain,
        'key_prefix': row.key_prefix,
        'created_at': row.created_at.isoformat() if row.created_at else None,
    }), 200
