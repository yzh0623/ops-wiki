"""pytest 测试夹具：使用临时数据目录与测试密钥，禁止读取 .env / 生产数据。"""
from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

# 必须在导入 ops_wiki.core.config 之前设置环境（Config 在导入时读取）
_TMP_DIR = Path(tempfile.mkdtemp(prefix='ops-wiki-tests-'))
atexit.register(shutil.rmtree, _TMP_DIR, ignore_errors=True)

os.environ['OPS_WIKI_ENV_FILE'] = str(_TMP_DIR / 'nonexistent.env')
os.environ['OPS_WIKI_DATA_DIR'] = str(_TMP_DIR / 'data')
os.environ['OPS_WIKI_SECRET_KEY'] = 'test-secret-key-ops-wiki-0123456789abcdef'
os.environ['OPS_WIKI_COOKIE_SECURE'] = '0'
os.environ['OPS_WIKI_EMBED_WARMUP'] = 'false'
os.environ['OPS_WIKI_ALLOW_REGISTRATION'] = '0'
os.environ['OPS_WIKI_TRUST_PROXY'] = '0'
os.environ['OPS_WIKI_AI_REASONING_EFFORT'] = 'high'
os.environ['OPS_WIKI_AI_CONTEXT_WINDOW'] = '1000000'
os.environ['OPS_WIKI_AI_MAX_TOKENS'] = '4096'
os.environ.pop('OPS_WIKI_SETUP_TOKEN', None)


@pytest.fixture(scope='session')
def app():
    from ops_wiki.core.app import create_app

    application = create_app()
    application.config.update(TESTING=True)
    return application


def _reset_limiters() -> None:
    from ops_wiki.routes import ai as ai_routes
    from ops_wiki.routes import auth as auth_routes
    from ops_wiki.routes import views as views_routes

    for limiter in (
        auth_routes._LOGIN_IP_LIMITER,
        auth_routes._LOGIN_EMAIL_LIMITER,
        auth_routes._REGISTER_IP_LIMITER,
        auth_routes._PASSWORD_LIMITER,
        auth_routes._KEY_ROTATE_LIMITER,
        views_routes._UNLOCK_LIMITER,
        views_routes._SEMANTIC_LIMITER,
        ai_routes._AI_LIMITER,
    ):
        limiter.reset_all()


@pytest.fixture(autouse=True)
def reset_db(app):
    """每个测试前清空业务表并重新引导管理员，保证互相隔离。"""
    from ops_wiki.core.app import _bootstrap_admin
    from ops_wiki.core.extensions import db

    with app.app_context():
        db.session.remove()
        db.session.execute(db.text('DELETE FROM reading_position'))
        db.session.execute(db.text('DELETE FROM node_permission'))
        db.session.execute(db.text('DELETE FROM ai_provider_config'))
        db.session.execute(db.text('DELETE FROM api_key'))
        db.session.execute(db.text('DELETE FROM node'))
        db.session.execute(db.text('DELETE FROM user'))
        db.session.commit()
        _bootstrap_admin()
    _reset_limiters()
    yield


@pytest.fixture()
def client(app, reset_db):
    return app.test_client()


@pytest.fixture()
def admin_key(app, reset_db):
    """轮换引导管理员的默认 Key 并返回一次性明文（仅测试内存使用）。"""
    from ops_wiki.models import User
    from ops_wiki.services.api_key import rotate_default_key

    with app.app_context():
        admin = User.query.filter_by(is_admin=True).first()
        plain, _row = rotate_default_key(admin)
        return plain


@pytest.fixture()
def make_user(app, reset_db):
    """通过唯一建号路径 provision_user 创建测试用户，返回 user_id。"""
    def _make(email: str, password: str = 'TestPassword-1234',
              nickname: str = 'Test User', is_admin: bool = False,
              must_change_password: bool = False) -> int:
        from ops_wiki.core.extensions import db
        from ops_wiki.services.users import provision_user

        with app.app_context():
            user = provision_user(
                email=email,
                password=password,
                nickname=nickname,
                is_admin=is_admin,
                is_active=True,
                must_change_password=must_change_password,
            )
            db.session.commit()
            return user.id

    return _make


def login(client, email: str, password: str = 'TestPassword-1234'):
    return client.post('/api/auth/login', json={'email': email, 'password': password})


def user_api_key(app, email: str) -> str:
    """轮换指定用户的默认 Key，返回明文供测试请求使用。"""
    from ops_wiki.models import User
    from ops_wiki.services.api_key import rotate_default_key

    with app.app_context():
        user = User.query.filter_by(email=email).first()
        plain, _row = rotate_default_key(user)
        return plain
