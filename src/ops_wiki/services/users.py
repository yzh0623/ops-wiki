'''
用户开通服务：统一各入口（引导 admin、管理员新建用户、CLI）的建号逻辑。
User provisioning: one shared path for every account-creation entry point
(bootstrapped admin, users created by an admin in the web UI, and the CLI).

设计要点 / Design notes:
    - 初始密码固定为 DEFAULT_PASSWORD，且建号时置 must_change_password=True，
      首次登录会被强制改密（见 routes/auth.py 的 change-password）
      The initial password is fixed; must_change_password=True forces a change
      at first login (see change-password in routes/auth.py)
    - 引导 admin 是唯一允许 email 为空字符串的账号：在绑定真实邮箱前，
      只能用固定别名 "admin" 登录（见 routes/auth.py 的 login）
      The bootstrapped admin is the only account allowed an empty email;
      until a real email is bound it logs in via the fixed alias "admin"
    - 每个账号创建时同步预置一条只读 API Key（owk_…，库存哈希）
      Every account is provisioned with a read-only API key at creation
'''
from __future__ import annotations

import re

from ..core.extensions import db
from ..models import User
from .api_key import ensure_default_key
from .crypto import generate_key_pair

# 初始密码：仅用于引导 admin / 管理员新建账号 / 管理员重置密码，
# 登录成功后必须立即修改（强度校验只在“设置新密码”时执行）
# The initial password; it must be changed right after the first login
# (strength checks apply only when setting a NEW password)
DEFAULT_PASSWORD = '123456'

# 引导 admin 的登录别名与昵称
# Login alias and nickname for the bootstrapped admin
ADMIN_ALIAS = 'admin'
ADMIN_NICKNAME = '管理员'

# 邮箱格式校验：与注册接口同一标准，够用即可
# Pragmatic email validation, shared with the register endpoint
_EMAIL_RE = re.compile(r'.+@.+\..+')


def email_error(email: str) -> str | None:
    '''返回中文校验错误（交由 i18n 翻译），合格时返回 None。
    Return a Chinese validation error (translated by i18n), or None when valid.'''
    email = (email or '').strip()
    if not email:
        return '邮箱不能为空'
    if not _EMAIL_RE.match(email):
        return '邮箱格式不正确'
    return None


def provision_user(
    *,
    email: str,
    password: str,
    nickname: str = '',
    is_admin: bool = False,
    is_active: bool = True,
    must_change_password: bool = False,
    with_api_key: bool = True,
) -> User:
    '''
    创建用户：密码哈希、RSA 密钥对、初始密码标记与 API Key 预置一次完成。
    Create a user: password hash, RSA key pair, initial-password flag and API
    key provisioning in one place. flush() 后 user.id 可用，提交由调用方负责。
    '''
    user = User(email=(email or '').strip(), nickname=(nickname or '').strip())
    user.set_password(password)
    user.is_admin = bool(is_admin)
    user.is_active = bool(is_active)
    user.must_change_password = bool(must_change_password)
    private_pem, public_pem = generate_key_pair()
    user.rsa_public_key = public_pem
    user.rsa_private_key = private_pem
    db.session.add(user)
    db.session.flush()
    if with_api_key:
        ensure_default_key(user)
    return user
