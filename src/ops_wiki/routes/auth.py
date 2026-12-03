'''
认证蓝图：注册（含 RSA 密钥生成）、登录、登出、session 检查。
Auth blueprint: register (with RSA key generation), login, logout, session check.
'''
import hmac
import logging
import re

from flask import Blueprint, current_app, jsonify, request, session
from flask_login import current_user, login_user, logout_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..core.extensions import db
from ..models import User
from ..services.crypto import generate_key_pair
from ..services.security import (
    SlidingWindowLimiter,
    client_ip,
    password_error,
    verify_totp,
)

auth_bp = Blueprint('auth', __name__)
logger = logging.getLogger(__name__)

# 邮箱格式校验：够用即可，不追求完整 RFC
# Pragmatic email validation; full RFC correctness is not the goal
_EMAIL_RE = re.compile(r'.+@.+\..+')

# 未知邮箱也跑一次 scrypt，降低登录时序枚举
# Run one scrypt hash for unknown emails to reduce timing-based enumeration
_DUMMY_PASSWORD_HASH = generate_password_hash('ops-wiki-dummy-password')

# 登录失败限流：同一 IP 20 次/5 分钟，同一邮箱 10 次/15 分钟
# Login failure limits: 20 per IP / 5 min, 10 per email / 15 min
_LOGIN_IP_LIMITER = SlidingWindowLimiter(20, 300)
_LOGIN_EMAIL_LIMITER = SlidingWindowLimiter(10, 900)
_REGISTER_IP_LIMITER = SlidingWindowLimiter(5, 3600)


# 把 user 对象转成字典，统一接口返回格式
# Serialise a user into the shared response shape
def _user_dict(user: User) -> dict:
    return {
        'id': user.id,
        'email': user.email,
        'nickname': user.nickname,
        'is_admin': user.is_admin,
        'is_active': user.is_active,
    }


def _too_many(retry_after: int):
    resp = jsonify({'error': '尝试过于频繁，请稍后再试'})
    resp.headers['Retry-After'] = str(retry_after)
    return resp, 429


# 公开的登录页配置（不含任何秘密）
# Public login-page config (no secrets)
@auth_bp.route('/config', methods=['GET'])
def auth_config():
    return jsonify({
        'registration_enabled': bool(current_app.config.get('ALLOW_REGISTRATION')),
        'totp_required': bool(current_app.config.get('TOTP_SECRET')),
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


# 用户登录（密码 + 可选 TOTP；账号需已激活）
# Log in (password + optional TOTP; the account must be active)
@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json(silent=True) or {}
    email = (data.get('email') or '').strip()
    password = data.get('password') or ''
    code = (data.get('totp') or '').strip()

    ip = client_ip()
    email_key = f'login:email:{email.lower()}'
    ip_blocked = _LOGIN_IP_LIMITER.retry_after(f'login:ip:{ip}')
    email_blocked = _LOGIN_EMAIL_LIMITER.retry_after(email_key)
    if ip_blocked or email_blocked:
        logger.warning('auth.login rate_limited ip=%s email=%s', ip, email)
        return _too_many(max(ip_blocked, email_blocked))

    user = User.query.filter_by(email=email).first()
    # 邮箱不存在与密码错误返回同一条提示，避免暴露账号是否注册
    # Same message for unknown email and wrong password, to avoid account probing
    if not user:
        # 仍然执行一次 scrypt，避免通过响应时间判断邮箱是否存在
        # Still run one scrypt so response timing does not reveal whether the email exists
        check_password_hash(_DUMMY_PASSWORD_HASH, password)
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(email_key)
        logger.info('auth.login failed ip=%s email=%s reason=unknown_user', ip, email)
        return jsonify({'error': '邮箱或密码错误'}), 401

    if not user.check_password(password):
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(email_key)
        logger.info('auth.login failed ip=%s email=%s reason=bad_password', ip, email)
        return jsonify({'error': '邮箱或密码错误'}), 401

    if not user.is_active:
        logger.info('auth.login rejected ip=%s email=%s reason=inactive', ip, email)
        return jsonify({'error': '账户待审批，请联系管理员'}), 403

    totp_secret = current_app.config.get('TOTP_SECRET') or ''
    if totp_secret and not verify_totp(totp_secret, code):
        _LOGIN_IP_LIMITER.hit(f'login:ip:{ip}')
        _LOGIN_EMAIL_LIMITER.hit(email_key)
        logger.info('auth.login failed ip=%s email=%s reason=bad_totp', ip, email)
        return jsonify({'error': '两步验证码错误'}), 401

    # 登录成功：清掉旧 session 数据并开启 12 小时持久会话
    # On success: clear stale session data and start a 12-hour permanent session
    session.clear()
    login_user(user, remember=False)
    session.permanent = True
    _LOGIN_EMAIL_LIMITER.reset(email_key)
    logger.info('auth.login success ip=%s email=%s', ip, email)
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
