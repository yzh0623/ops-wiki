'''
应用配置：密钥、数据库、邮件、图片目录与语义检索参数。
Application configuration: secret key, database, mail, image directory and
semantic-search options.

数据资产（数据库、图片）统一存放在用户个人目录，不随代码仓库提交。
Data assets (database, images) live in the user's personal directory and are
never committed to the repository.
'''
import os
from datetime import timedelta

# 项目根目录（本文件位于 src/ops_wiki/core/，向上三级即项目根）
# Project root (this file sits at src/ops_wiki/core/, so go up three levels)
_PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..'))


# 读取项目 .env（不依赖 python-dotenv；可用 OPS_WIKI_ENV_FILE 指向测试配置）
# Load the project .env without python-dotenv; OPS_WIKI_ENV_FILE can point at a test file
def _load_env_file(path):
    if not path or not os.path.isfile(path):
        return
    with open(path, 'r', encoding='utf-8') as handle:
        for raw in handle:
            line = raw.strip()
            if not line or line.startswith('#'):
                continue
            if line.startswith('export '):
                line = line[7:].strip()
            if '=' not in line:
                continue
            key, value = line.split('=', 1)
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            if key:
                os.environ.setdefault(key, value)


_load_env_file(os.environ.get('OPS_WIKI_ENV_FILE', os.path.join(_PROJECT_ROOT, '.env')))

# 个人数据资产根目录（不进 git，避免私人数据上传到第三方代码仓库）
# Personal asset root (outside git, so private data is never pushed to a remote)
_ASSET_ROOT = "/home/ubuntu/prod/data/ops-wiki/"
# 数据库目录与文件完整路径（语义检索脚本与 Web 共用同一份）
# Database directory and full file path, shared by the web app and the scripts
_DB_DIR = os.path.join(_ASSET_ROOT, 'db')
DB_PATH = os.path.join(_DB_DIR, "wiki.sqlite")
# 上传 / 导入图片的存放目录
# Directory for uploaded and imported images
_IMAGES_DIR = os.path.join(_ASSET_ROOT, 'imgs')
os.makedirs(_DB_DIR, exist_ok=True)
os.makedirs(_IMAGES_DIR, exist_ok=True)


class Config:
    # 会话签名密钥：必须由 .env / 环境变量提供，源码不再保留固定兜底值
    # Session signing secret: must come from .env/env; no static fallback in source
    SECRET_KEY = os.environ.get('OPS_WIKI_SECRET_KEY', '').strip()
    if not SECRET_KEY:
        raise RuntimeError(
            'OPS_WIKI_SECRET_KEY is not set; run scripts/init_security_env.py first'
        )

    # 会话 Cookie：HTTPS 隧道下强制 Secure；HttpOnly + SameSite 防脚本/跨站读取
    # Session cookie: Secure behind the HTTPS tunnel, HttpOnly and SameSite=Lax
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SECURE = os.environ.get('OPS_WIKI_COOKIE_SECURE', '1') == '1'
    SESSION_COOKIE_SAMESITE = 'Lax'
    PERMANENT_SESSION_LIFETIME = timedelta(
        hours=int(os.environ.get('OPS_WIKI_SESSION_HOURS', '12'))
    )

    # 请求体上限（上传/导入），以及反向代理信任开关
    # Request body limit (uploads/imports) and reverse-proxy trust switch
    MAX_CONTENT_LENGTH = int(os.environ.get('OPS_WIKI_MAX_UPLOAD_MB', '64')) * 1024 * 1024
    TRUST_PROXY = os.environ.get('OPS_WIKI_TRUST_PROXY', '1') == '1'
    ALLOWED_ORIGINS = [
        origin.strip().rstrip('/')
        for origin in os.environ.get('OPS_WIKI_ALLOWED_ORIGINS', '').split(',')
        if origin.strip()
    ]
    ENABLE_HSTS = os.environ.get('OPS_WIKI_HSTS', '0') == '1'

    # 注册与两步验证：默认关闭公开注册；TOTP 密钥为空时自动禁用 2FA
    # Registration and 2FA: public registration is off by default; empty TOTP secret disables 2FA
    ALLOW_REGISTRATION = os.environ.get('OPS_WIKI_ALLOW_REGISTRATION', '0') == '1'
    SETUP_TOKEN = os.environ.get('OPS_WIKI_SETUP_TOKEN', '')
    TOTP_SECRET = os.environ.get('OPS_WIKI_TOTP_SECRET', '').strip()
    TOTP_ISSUER = os.environ.get('OPS_WIKI_TOTP_ISSUER', 'OpsWiki')
    MIN_PASSWORD_LENGTH = int(os.environ.get('OPS_WIKI_MIN_PASSWORD_LENGTH', '12'))

    # 数据库文件路径（模块级常量同值，供脚本直接引用）
    # Database file path (mirrors the module-level constant for scripts)
    DB_PATH = DB_PATH
    # 与个人知识库数据放一起，开启 WAL 以支持并发读写
    # Kept next to the personal knowledge base; WAL enables concurrent access
    SQLALCHEMY_DATABASE_URI = f'sqlite:///{DB_PATH}?journal_mode=WAL'
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        # SQLite 写锁等待 5 秒，避免并发写直接报错
        # Wait up to 5s for the SQLite write lock instead of failing immediately
        "connect_args": {"timeout": 5}
    }

    # 图片存储目录（docx 导入提取的图片、Markdown 上传的图片都放这里）
    # Image directory for pictures extracted from docx and uploaded from Markdown
    IMAGES_DIR = _IMAGES_DIR

    # 前端资源目录（templates、static）
    # Front-end assets directory (templates, static)
    WEB_DIR = os.path.join(_PROJECT_ROOT, 'web')

    # ---- 语义检索（sqlite-vec + 本地 embedding，BGE / Qwen3 均可）----
    # ---- Semantic search (sqlite-vec + local embedding, BGE or Qwen3) ----
    # 本地 embedding 模型目录
    # Local embedding model directory
    EMBED_MODEL_PATH = os.environ.get(
        'OPS_WIKI_EMBED_MODEL',
        os.path.expanduser('~/Documents/modelscope/qwen/embedding'),
    )
    # 推理设备：本机固定 CPU（无显卡）；笔记本副本可设 OPS_WIKI_EMBED_DEVICE=gpu
    # 走 CUDA；gpu/auto 映射 CUDA，不可用时自动回退 CPU
    # Inference device: CPU on this host (no GPU); the laptop copy can set
    # OPS_WIKI_EMBED_DEVICE=gpu for CUDA; gpu/auto falls back to CPU if unavailable
    EMBED_DEVICE = os.environ.get('OPS_WIKI_EMBED_DEVICE', 'cpu')
    # 权重精度：fp32（默认）或 bf16 / fp16（内存更省，GPU 上常用 fp16）
    # Weight precision: fp32 by default; bf16/fp16 save memory (fp16 on GPU)
    EMBED_DTYPE = os.environ.get('OPS_WIKI_EMBED_DTYPE', 'fp32')
    # 向量维度，需与模型 hidden_size 及 vec0 虚拟表声明一致
    # Vector dimension; must match the model hidden_size and the vec0 table
    EMBED_DIM = 1024
    # 单次编码的批大小（实测 16 在 CPU 上吞吐最佳）
    # Encoding batch size (16 measured fastest on CPU)
    EMBED_BATCH_SIZE = int(os.environ.get('OPS_WIKI_EMBED_BATCH', '16'))
    # CPU 推理线程数（实测 4 最好，线程过多会互相争抢反而变慢）
    # CPU inference threads (4 measured best; more threads contend and slow down)
    EMBED_THREADS = int(os.environ.get('OPS_WIKI_EMBED_THREADS', '4'))
    # 启动时后台预加载模型使其常驻；设为 false 则改为首次使用时加载
    # Preload the model in the background at startup; false defers it to first use
    EMBED_WARMUP = os.environ.get('OPS_WIKI_EMBED_WARMUP', 'true').lower() == 'true'
    # 分块目标 token 数与相邻块重叠比例
    # Target token count per chunk and the overlap ratio between neighbours
    EMBED_CHUNK_TOKENS = 450
    EMBED_CHUNK_OVERLAP = 0.15
    # 单个分块的 token 上限，超出部分截断
    # Hard token cap per chunk; anything longer is truncated
    EMBED_MAX_TOKENS = 512
