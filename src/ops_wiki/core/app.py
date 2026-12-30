'''
应用入口：组装 Flask 应用、注册蓝图、挂载图片路由、初始化数据库与向量表。
Application entry point: assemble the Flask app, register blueprints, mount the
image route, and initialise the database plus the vector tables.

项目按用途划分 / The project is organised by purpose:
    src/ops_wiki/
        core/      应用装配、配置、扩展实例 (app wiring, config, extensions)
        models/    数据模型 (data models)
        routes/    蓝图路由 auth / views / admin (HTTP blueprints)
        services/  加密、检索、邮件等横切能力 (crypto, retrieval, mail, ...)
    web/           前端资源 templates、static (front-end assets)
'''
import os
import logging

from flask import Flask, Response, g, jsonify, request, send_from_directory
from flask_login import current_user, login_required
from werkzeug.middleware.proxy_fix import ProxyFix

from .extensions import db, login_manager
from .config import Config
from ..services.security import client_ip, request_origin_allowed

logger = logging.getLogger(__name__)

# 全局 CSP：没有内联 <script>，所以 script-src 只允许同源；
# KaTeX/Mermaid 的内联样式需要 style-src 'unsafe-inline'。
# Global CSP: there are no inline <script> blocks, so scripts stay same-origin;
# KaTeX/Mermaid need inline styles.
# 说明：Vditor（富文本编辑器）用「XHR 取内容 + 内联 <script> 注入」加载图标与语言包，
# 因此 script-src 额外放行这几个 vendor 文件的 sha256 哈希（固定版本，哈希稳定）。
# 不使用 'unsafe-inline'，也不允许任何非白名单内联脚本执行。
# Note: Vditor loads its icon pack and i18n bundle by injecting inline <script>
# elements. Only the sha256 hashes of those pinned vendor files are whitelisted;
# 'unsafe-inline' is deliberately not used.
_APP_CSP = (
    "default-src 'self'; "
    "script-src 'self' "
    "'sha256-kLMTdbP3pLQRHzI4AYMXim60x6usVWoGAc2ydjKVFcc=' "  # 图标包 / icon pack: icons/ant.js
    "'sha256-P3x3+5ZZ+a0Jm6wMRWn9tUY96AbOthF7BWTsryY1SA4=' "  # 中文语言包 / zh bundle: i18n/zh_CN.js
    "'sha256-QjQzPOH1fvSc/65ML5nIC/Jn2kC6DHQNkaNDFeSQMhQ='; "  # 英文语言包 / en bundle: i18n/en_US.js
    "style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; "
    "img-src 'self' data: https:; "
    "connect-src 'self'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


def create_app() -> Flask:
    app = Flask(
        __name__,
        template_folder=os.path.join(Config.WEB_DIR, 'templates'),
        static_folder=os.path.join(Config.WEB_DIR, 'static'),
    )
    app.config.from_object(Config)

    # 在受控反向代理后面时信任 X-Forwarded-*（默认开启，可由 OPS_WIKI_TRUST_PROXY 关闭）
    # Trust X-Forwarded-* behind a controlled reverse proxy (on by default; OPS_WIKI_TRUST_PROXY can disable)
    if app.config.get('TRUST_PROXY'):
        app.wsgi_app = ProxyFix(
            app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=0
        )

    # 健康检查与 robots：供就绪探测 / 禁止搜索引擎索引
    # Health check and robots: readiness probe / block search indexing
    @app.route('/api/health', methods=['GET'])
    def health():
        return jsonify({'status': 'ok'}), 200

    @app.route('/robots.txt', methods=['GET'])
    def robots():
        return Response('User-agent: *\nDisallow: /\n', mimetype='text/plain')

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify({'error': '文件过大'}), 413

    # 响应 JSON 时按请求语言翻译 error / message（默认英文）
    # Translate error/message fields when serialising JSON (English by default)
    from ..services.i18n import I18nJSONProvider
    app.json = I18nJSONProvider(app)

    # 挂载图片目录，通过 /images/ 访问（统一存到个人数据资产的 imgs 目录）
    # Serve the image directory over /images/ (assets stored outside the repo)
    images_dir = app.config['IMAGES_DIR']
    os.makedirs(images_dir, exist_ok=True)

    @app.route('/images/<path:filename>')
    @login_required
    def serve_image(filename):
        # 图片只服务于 Web 界面；API Key 是只读文档接口，不提供图片读取
        # Images are for the web UI only; API keys are for document reads, not images
        if getattr(g, 'auth_via_api_key', False):
            return jsonify({'error': 'API 密钥无法读取图片'}), 403
        # 图片可能含文章私密内容，未登录一律不可访问（<img> 会自动携带会话 Cookie）
        # Article images can be private; require a session (the <img> tag sends cookies)
        resp = send_from_directory(images_dir, filename)
        # SVG 可能来自第三方下载：直接打开时用 CSP 沙箱禁止脚本，避免存储型 XSS；
        # <img> 引用本身不会执行 SVG 脚本，这里防的是在地址栏直接访问文件。
        # Downloaded SVGs may come from third parties: sandbox them so a direct
        # visit cannot run scripts (an <img> reference never executes them).
        if filename.lower().endswith('.svg'):
            resp.headers['Content-Security-Policy'] = (
                "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
            )
            resp.headers['X-Content-Type-Options'] = 'nosniff'
        return resp

    db.init_app(app)
    login_manager.init_app(app)
    # 纯 JSON API，关掉 Flask-Login 默认的登录页跳转
    # JSON-only API, so disable the default login-page redirect
    login_manager.login_view = None

    @login_manager.user_loader
    def load_user(user_id):
        from ..models import User
        user = User.query.get(int(user_id))
        # 停用账号的现有 session 立即失效，而不是等到 cookie 过期
        # Deactivated accounts lose their live sessions immediately
        return user if user and user.is_active else None

    # API Key 鉴权（X-API-Key / Bearer）：仅读取场景的机器对接
    # API key auth (X-API-Key / Bearer) for read-only machine integration
    @login_manager.request_loader
    def load_user_from_request(req):
        from ..services.api_key import authenticate
        result = authenticate()
        return result[0] if result else None

    # 全局只读守卫：API Key 一律禁止写方法，写入只能由用户经 Web 界面完成
    # Global read-only guard: API keys can never write; writes go through the web UI
    @app.before_request
    def _enforce_api_key_read_only():
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return None
        # 访问方法以强制完成鉴权解析（session 或 API Key），再判断来源
        # Call a method to force auth resolution (session or API key);
        # get_id() works for both UserMixin and AnonymousUserMixin
        _ = current_user.get_id()
        if getattr(g, 'auth_via_api_key', False):
            return jsonify({'error': 'API 密钥仅有只读权限'}), 403
        return None

    # 初始密码账号只允许改密/登出等必要写操作：防止持有默认密码的脚本绕过前端的强制改密
    # Accounts still on the initial password may only change it or log out; this
    # stops scripted clients from bypassing the forced-change dialog
    @app.before_request
    def _enforce_initial_password_change():
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return None
        _ = current_user.get_id()
        if getattr(g, 'auth_via_api_key', False):
            return None
        if not getattr(current_user, 'must_change_password', False):
            return None
        # 改密、登出、重新登录本身必须放行（重新认证不产生额外权限）
        # Allow change-password, logout and re-login (re-auth grants nothing extra)
        if request.endpoint in ('auth.change_password', 'auth.logout', 'auth.login'):
            return None
        return jsonify({'error': '请先修改初始密码'}), 403

    # 全局 CSRF 防线：所有非安全方法必须来自同源（浏览器跨站 POST 会带 Origin）
    # Global CSRF defense: every unsafe method must be same-origin (browsers send Origin)
    @app.before_request
    def _enforce_same_origin():
        if request.method in ('GET', 'HEAD', 'OPTIONS'):
            return None
        # 强制解析 session / API Key；API Key 写请求已在上一个守卫被拒绝
        # Force auth resolution; API-key writes were already rejected above
        _ = current_user.get_id()
        if getattr(g, 'auth_via_api_key', False):
            return None
        if not request_origin_allowed(app.config.get('ALLOWED_ORIGINS')):
            logger.warning(
                'csrf rejected ip=%s method=%s path=%s origin=%s referer=%s',
                client_ip(), request.method, request.path,
                request.headers.get('Origin'), request.headers.get('Referer'),
            )
            return jsonify({'error': '请求来源不合法'}), 403
        return None

    @app.after_request
    def _add_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'DENY')
        response.headers.setdefault('Referrer-Policy', 'no-referrer')
        response.headers.setdefault(
            'Permissions-Policy', 'camera=(), microphone=(), geolocation=()'
        )
        response.headers.setdefault('X-Robots-Tag', 'noindex, nofollow')
        # 不覆盖 /images/*.svg 路由已经设置的更严格 sandbox CSP
        # Do not overwrite the stricter sandbox CSP already set by the SVG route
        if 'Content-Security-Policy' not in response.headers:
            response.headers['Content-Security-Policy'] = _APP_CSP
        if app.config.get('ENABLE_HSTS') and request.is_secure:
            response.headers.setdefault(
                'Strict-Transport-Security', 'max-age=31536000'
            )
        if (
            request.path == '/'
            or request.path.startswith('/api/')
            or request.path.startswith('/images/')
        ):
            response.headers['Cache-Control'] = 'no-store'
        return response

    # SQLite 默认不开外键约束，手动打开；同时在每个连接上加载 sqlite-vec 扩展
    # SQLite does not enforce foreign keys by default; also load sqlite-vec per connection
    with app.app_context():
        from sqlalchemy import event

        @event.listens_for(db.engine, 'connect')
        def _set_sqlite_pragma(dbapi_conn, _):
            dbapi_conn.execute('PRAGMA foreign_keys=ON')
            _load_sqlite_vec(dbapi_conn)

    from ..routes.auth import auth_bp
    from ..routes.views import views_bp
    from ..routes.admin import admin_bp
    from ..routes.ai import ai_bp

    app.register_blueprint(auth_bp, url_prefix='/api/auth')
    app.register_blueprint(views_bp, url_prefix='/api')
    app.register_blueprint(admin_bp, url_prefix='/api/admin')
    app.register_blueprint(ai_bp, url_prefix='/api/ai')

    with app.app_context():
        db.create_all()
        # 兼容旧库：逐列补齐缺失字段（SQLite 不支持一次 ALTER 多列）
        # Backfill missing columns on old databases (one ALTER per column)
        _migrate_schema()
        # 启动时清理历史数据：受保护子树仅所有者可见，不得保留有效授权
        # Startup cleanup: protected subtrees are owner-only and must hold no active grants
        from ..services.protection import revoke_grants_in_protected_subtrees
        revoked_protected = revoke_grants_in_protected_subtrees()
        if revoked_protected:
            logger.warning(
                '已收回受文档保护子树的 %d 条历史授权 / revoked %d protected-subtree grant(s)',
                revoked_protected, revoked_protected,
            )
        # 空库自动引导管理员；已有管理员则不做任何处理（幂等）
        # Bootstrap the admin on an empty DB; no-op when an admin already exists
        _bootstrap_admin()
        # 语义检索相关表（与业务表同库）
        # Semantic-search tables, stored in the same database as the business data
        _init_vector_schema()

    # 后台预加载 embedding 模型使其常驻（保存后异步重建向量时即可用）
    # Preload the embedding model in the background so async re-indexing is instant
    if app.config.get('EMBED_WARMUP'):
        try:
            from ..services.index_queue import warmup
            warmup()
        except Exception:
            logger.warning('embedding 模型预加载启动失败 / model preload failed', exc_info=True)

    return app


# 在 sqlite3 连接上加载 sqlite-vec 扩展；失败只告警，不影响其他功能
# Load the sqlite-vec extension on a sqlite3 connection; failure only warns
def _load_sqlite_vec(dbapi_conn) -> None:
    try:
        import sqlite_vec
        dbapi_conn.enable_load_extension(True)
        try:
            sqlite_vec.load(dbapi_conn)
        finally:
            dbapi_conn.enable_load_extension(False)
    except Exception:
        logger.warning('sqlite-vec 扩展加载失败，语义检索将不可用 / '
                       'sqlite-vec failed to load, semantic search disabled',
                       exc_info=True)


# 幂等创建向量检索相关表：node_chunk / vec_index_state / vec_meta / vec0 虚拟表
# Idempotently create the vector tables: node_chunk, vec_index_state, vec_meta, vec0
def _init_vector_schema() -> None:
    try:
        from ..services import vector_store as vs
        raw = db.engine.raw_connection()
        try:
            vs.ensure_schema(raw.driver_connection)
        finally:
            raw.close()
    except Exception:
        logger.warning('向量检索表初始化失败，语义检索将不可用 / '
                       'vector table init failed, semantic search disabled',
                       exc_info=True)


# 旧库迁移：为已存在的表逐列补齐缺失字段
# Migrate old databases: add missing columns to existing tables one by one
def _migrate_schema() -> None:
    from sqlalchemy import inspect as sa_inspect
    inspector = sa_inspect(db.engine)
    table_names = set(inspector.get_table_names())
    migrations = {
        'node': {
            'is_locked': 'BOOLEAN NOT NULL DEFAULT 0',
            'lock_password_hash': 'TEXT',
            'api_hidden': 'BOOLEAN NOT NULL DEFAULT 0',
        },
        'user': {
            'must_change_password': 'BOOLEAN NOT NULL DEFAULT 0',
            'last_login_at': 'DATETIME',
        },
    }
    for table, columns in migrations.items():
        if table not in table_names:
            continue
        existing = {c['name'] for c in inspector.get_columns(table)}
        for col, ddl in columns.items():
            if col not in existing:
                with db.engine.begin() as conn:
                    conn.execute(db.text(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}'))


# 空库引导：不存在管理员时自动创建 admin 账号（初始密码 123456，首次登录强制修改），
# 并为所有用户幂等预置只读 API Key；已有管理员时只补齐缺失的 API Key
# Bootstrap: when no admin exists, create one (initial password, forced change at
# first login) and idempotently provision a read-only API key for every user
def _bootstrap_admin() -> None:
    from ..models import User
    from ..services.api_key import ensure_default_key
    from ..services.users import (
        ADMIN_ALIAS,
        ADMIN_NICKNAME,
        DEFAULT_PASSWORD,
        provision_user,
    )

    admin = User.query.filter_by(is_admin=True).first()
    if admin is None:
        admin = provision_user(
            email='',
            password=DEFAULT_PASSWORD,
            nickname=ADMIN_NICKNAME,
            is_admin=True,
            is_active=True,
            must_change_password=True,
        )
        db.session.commit()
        logger.warning(
            '已自动创建引导管理员（%s / %s），请尽快登录并修改密码 / '
            'bootstrapped admin account created; log in and change the password ASAP',
            ADMIN_ALIAS, DEFAULT_PASSWORD,
        )
    # 存量用户可能还没有 API Key（旧版本注册的账号）：逐个幂等补齐
    # Users from older versions may not have a key yet; backfill idempotently
    for user in User.query.all():
        ensure_default_key(user)


# 生产环境请用 gunicorn/uWSGI，不要把 debug 开在 0.0.0.0 上
# Use gunicorn/uWSGI in production; never expose debug mode on 0.0.0.0
if __name__ == '__main__':
    app = create_app()
    debug_mode = os.environ.get('FLASK_DEBUG', 'false').lower() == 'true'
    app.run(debug=debug_mode, host='0.0.0.0', port=5100)
