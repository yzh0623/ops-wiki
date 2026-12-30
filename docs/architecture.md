# ops-wiki 架构说明（Architecture）

> **状态**：现行架构（2026-12-30 更新，基线为 2026-12-11 版代码与 `AGENTS.md`）
> **配套文档**：约束与红线见 [constitution.md](constitution.md)；重大决策背景见 [docs/adr/](adr/)；特性流程见 [specs/README.md](../specs/README.md)；问题观察见 [observations.csv](observations.csv)。
> **证据约定**：本文件中的架构事实均须可追溯到仓库文件（路径 / 符号，如 `src/ops_wiki/core/app.py::create_app`）；没有仓库依据的内容必须明确标注「架构提案 / 待验证」，不得当作既定事实（新项目尤其如此）。
> **维护要求**：任何改变模块职责、数据模型、接口、鉴权 / 权限、编辑器管线或运维方式的变更，必须同步更新本文件对应章节。

---

## 目录

1. [概览与设计目标](#1-概览与设计目标)
2. [技术栈与运行时拓扑](#2-技术栈与运行时拓扑)
3. [代码结构与模块职责](#3-代码结构与模块职责)
4. [启动与请求生命周期](#4-启动与请求生命周期)
5. [数据模型](#5-数据模型)
6. [认证与授权模型](#6-认证与授权模型)
7. [内容加密与锁定](#7-内容加密与锁定)
8. [文档树与节点生命周期](#8-文档树与节点生命周期)
9. [编辑器与渲染管线](#9-编辑器与渲染管线)
10. [语义检索管线](#10-语义检索管线)
11. [文件导入与外链图片](#11-文件导入与外链图片)
12. [前端架构与设计系统](#12-前端架构与设计系统)
13. [接口总览](#13-接口总览)
14. [运维、配置与升级](#14-运维配置与升级)
15. [质量保障与验证](#15-质量保障与验证)
16. [已知边界与非目标](#16-已知边界与非目标)
17. [架构决策记录索引](#17-架构决策记录索引)

---

## 1. 概览与设计目标

ops-wiki 是一个**单进程、零外部服务、本地优先**的个人 / 小团队知识库：

- **文档树**：`document`（目录）与 `article`（文章）无限层级；拖拽 / 批量移动 / 分享 / 转让。
- **内容安全**：文章级 AES-256-GCM + RSA-2048 混合加密；密码锁定；文档保护（最高保密）；分享 / 转让密文重包裹。
- **编辑体验**：所有者在本地化 Vditor IR 中编辑，非所有者看到逐块渲染的只读视图；阅读位置按用户保留。
- **语义检索**：sqlite-vec + 本地 embedding 模型，保存 / 改名 / 导入后异步重建索引。
- **机器只读 API**：每账号预置只读 API Key；全局守卫禁止任何写方法；文档保护子树与锁定文章对 API 不可见。
- **账号闭环**：引导管理员、统一建号、强制改密、邮箱登录 / 边界保护、管理员角色规则、初始密码写拦截。
- **双语界面**：前端静态文案 + 后端 JSON 出口翻译 + 分享邮件模板 + 内置 API 文档。
- **零构建前端**：原生 JS IIFE 模块；依赖全部本地化（vendor），不依赖 CDN。

**非目标**（明确排除，见宪法 §1）：多租户 SaaS、分布式部署、实时协作、语音 / 会话 / 面试记录、外部写 API。

---

## 2. 技术栈与运行时拓扑

| 层 | 选型 | 说明 |
|---|---|---|
| Web 框架 | Flask 3 + Flask-Login + Flask-SQLAlchemy 3 | 纯 JSON API + 单页应用壳 |
| WSGI | gunicorn `-w 1 -k gthread --threads 8` | **必须单 worker**：限流器、索引队列、事件 deque、embedding 单例均在进程内存 |
| 数据库 | SQLite（WAL 模式） | 同库承载业务表 + sqlite-vec 向量表；`foreign_keys=ON` |
| 向量检索 | sqlite-vec（vec0 虚拟表，1024 维 float） | 每个 SQLite 连接加载扩展；失败仅告警降级 |
| Embedding | 本地 Transformer（默认 `Qwen/Qwen3-Embedding-0.6B`） | CPU 默认；支持 BGE / Qwen3 两类池化与指令；懒加载单例 |
| 加密 | `cryptography`：AES-256-GCM + RSA-2048 OAEP-SHA256 | 私钥存库（服务端），公钥用于分享 / 转让重包裹 |
| 文档解析 | `python-docx` / `openpyxl` / LibreOffice（仅 `.doc`） | Word / Excel 导入 |
| 前端 | 原生 JS（无框架 / 无构建）+ 本地 vendor | marked / KaTeX / DOMPurify / Mermaid / Vditor 3.10.8 |
| 入口 | `./run.sh` | `.env` 初始化、环境探测、依赖安装、启停、日志 / PID |
| 配置 | 根目录 `.env`（模板 `.env.example`） | 唯一用户可调配置；`core/config.py` 读取 |

### 运行时拓扑

```text
Browser (SPA: web/templates/index.html + static/js/*)
   │  Session Cookie (HttpOnly/SameSite=Lax) 或 X-API-Key / Bearer
   ▼
gunicorn (1 worker, 8 gthreads, wsgi:app)
   ├── Flask app (create_app)
   │     ├── before_request 全局守卫（只读 / 强制改密 / 同源）
   │     ├── after_request 安全响应头
   │     ├── /api/auth  /api  /api/admin  /api/ai
   │     └── /images/<file>（需登录）
   ├── SQLite WAL: <DATA_DIR>/db/wiki.sqlite
   │     ├── 业务表 (user/node/node_permission/reading_position/api_key)
   │     └── 向量表 (node_chunk/vec_node_chunk/vec_index_state/vec_meta)
   ├── 进程内状态：滑动窗口限流器、索引队列 / 事件 deque、embedding 单例
   └── 文件系统：<DATA_DIR>/imgs/、<DATA_DIR>/models/embedding/
```

### 2.1 本地存储与外部依赖（事实清单）

| 功能 / 数据 | 存储位置或外部目标 | 性质与触发时机 | 证据 |
|---|---|---|---|
| 业务数据（user / node / node_permission / reading_position / api_key） | `<OPS_WIKI_DATA_DIR>/db/wiki.sqlite` | 本地 SQLite（WAL） | `core/config.py`、`models/models.py` |
| 向量表与 KNN | 同库 `node_chunk` / `vec_node_chunk` / `vec_index_state` / `vec_meta` | 本地 sqlite-vec | `services/vector_store.py` |
| 图片 | `<OPS_WIKI_DATA_DIR>/imgs/` | 本地落盘 | `core/config.py::IMAGES_DIR`、`routes/views.py::upload_image` |
| Embedding 模型 | `<OPS_WIKI_DATA_DIR>/models/embedding/` 或 `OPS_WIKI_EMBED_MODEL` | 本地文件；`AutoConfig/Tokenizer/Model.from_pretrained(path)` 只读本地目录 | `core/config.py`、`services/embedding.py::_load` |
| 会话 / 限流 / 索引队列 / 事件 | 浏览器签名 Cookie；单进程内存 | 本地 / 进程内 | `core/config.py`、`services/security.py`、`services/index_queue.py` |
| 日志 / PID | `LOG_DIR`（默认 `./.run/logs/`） | 本地文件 | `run.sh`、`core/config.py` |
| 前端依赖 | `web/static/vendor/`、`web/static/js/marked.min.js` | 本地 vendor，无 CDN | `web/templates/index.html` |
| 字体（思源宋体 Noto Serif SC） | `web/static/vendor/fonts/source-han-serif/`（Regular/Bold woff2 + OFL.txt） | 本地 vendor；`@font-face` 同源加载；运行时无外部字体请求 | `web/static/css/style.css`、`web/static/vendor/fonts/source-han-serif/` |
| 分享邮件 | `smtplib` → `OPS_WIKI_MAIL_*` 外部 SMTP | **可选第三方调用**；未配置降级日志 | `services/email_utils.py`、`core/config.py` |
| 外链图片本地化 | 用户提供的 http/https URL | **用户内容触发的外部请求**；含 SSRF 防护 | `services/remote_images.py`、`services/image_jobs.py` |
| Embedding 模型下载 | Hugging Face（或 `--mirror`） | **仅 `./run.sh model` 初始化阶段**；运行时不再联网 | `scripts/download_model.py` |
| 依赖安装 | PyPI / `download.pytorch.org` | **仅环境初始化阶段** | `requirements.txt`、`run.sh` |
| `.doc` 转换 | 本机 LibreOffice headless | 本地子进程（非网络） | `routes/views.py::_convert_with_libreoffice` |
| AI 供应商（每用户配置） | 用户配置的 OpenAI 兼容 `url`（`ai_provider_config`） | **用户触发的第三方调用**（润色 / 校验 / 选中润色）；Web 会话、所有者未锁定节点、10/min；API Key RSA 加密存储不回显；URL 禁止内网 / 本机 | `services/ai_provider.py`、`routes/ai.py`、`web/static/js/ai.js` |
| 互联网搜索（全文校验） | `https://cn.bing.com/search` | **用户触发的外部请求**：LLM 检索词 → 抓取公开结果（仅标题 / URL / 摘要；超时 (5,15)、响应 ≤1.5MB、公网主机校验） | `services/web_search.py` |
| 支付 / 统计 / 遥测 / 其他 LLM API | 无 | 除已登记的 AI 供应商与 Bing 搜索外不涉及；新增须负责人审批 | — |

### 2.2 运行平台、部署与预算事实

- **平台**：当前主机 Linux x86_64；Python 3.10–3.12（conda `wiki` 或 `.venv`）；本地开发支持 macOS（`requirements-mac-arm.txt`），Windows 建议 WSL2。
- **部署**：单机 host 进程；`./run.sh start` 启动 gunicorn 单 worker + gthread 8 线程；SQLite WAL + 本地图片 / 模型；可选 HTTPS 反向代理。当前生产：`0.0.0.0:5100`、`OPS_WIKI_DATA_DIR=/home/ubuntu/prod/data/ops-wiki`、代码 `/home/ubuntu/prod/inside/ops-wiki`。仓库内无 Docker / systemd 配置。
- **预算**：**暂时没有预算上限**（负责人 2026-12-30 确认）；运行时依赖均为本地 / 开源，主机 / 域名 / SMTP 费用由部署方承担；新增付费资源仍需审批（宪法 §13.4–§13.5）。
- **审批 / 平台**：审批人按根目录 `CODEOWNERS`；**不修改 GitLab 任何配置**（无 GitLab CI / 分支保护 / 部署审批），审批以负责人确认 + spec / PR 模板记录为准。

---

## 3. 代码结构与模块职责

```text
ops-wiki/
├── AGENTS.md                     # AI / 开发者入口：阅读顺序、工作流、红线速查
├── docs/
│   ├── constitution.md           # 项目宪法（最高约束）
│   ├── architecture.md           # 本文档
│   ├── observations.csv          # 脱敏问题观察与规则晋升记录（宪法 §14.4）
│   └── adr/                      # 架构决策记录
├── specs/                        # 特性规格（NNN-slug/{spec,plan,tasks}.md）
├── templates/                    # spec / plan / tasks / adr 模板
├── .codebuddy/rules/             # 模块专用规则（引用宪法正文，不重复）
├── .agents/skills/               # Agent 工作流技能
├── pytest.ini                    # pytest 配置（testpaths=tests / pythonpath=src）
├── tests/                        # pytest 自动化测试（临时数据隔离，覆盖核心安全 / 账号 / 权限 / 字体）
├── scripts/
│   ├── init_security_env.py      # 生成 / 补齐 .env（SECRET_KEY）；仅标准库
│   ├── download_model.py         # 下载 embedding 模型并校验 1024 维
│   ├── build_vectors.py          # 全量 / 增量 / 单节点 / 清理向量索引
│   ├── manage_users.py           # 用户列表 / 创建 / 重置密码 CLI
│   ├── manage_api_key.py         # API Key 创建 / 列表 / 吊销 CLI
│   ├── check_i18n.py             # 中英翻译一致性检查
│   ├── check_docs.py             # 文档体系 / 链接 / ADR / 模板 / 观察 CSV / 占位 Key 检查
│   └── verify.sh                 # 统一验证入口
├── run.sh                        # 一键初始化 / 启动 / 停止 / 状态 / 模型 / 解释器
├── wsgi.py                       # WSGI 入口（gunicorn wsgi:app）
├── .env.example                  # 配置模板
├── requirements.txt / requirements-mac-arm.txt
├── src/ops_wiki/
│   ├── core/
│   │   ├── app.py                # create_app：CSP、路由、守卫、扩展、迁移、引导、向量表
│   │   ├── config.py             # .env 读取、路径解析、Config 默认值
│   │   └── extensions.py         # db、login_manager
│   ├── models/
│   │   ├── __init__.py           # 导出 User / Node / NodePermission / ReadingPosition / ApiKey / AiProviderConfig
│   │   └── models.py             # SQLAlchemy 模型
│   ├── routes/
│   │   ├── auth.py               # /api/auth：登录/注册/改密/资料/API Key 自助
│   │   ├── admin.py              # /api/admin：用户管理
│   │   ├── ai.py                 # /api/ai：AI 配置 / 润色 / 校验 / 选中润色
│   │   └── views.py              # /api：节点/检索/导入/分享/转让/图片/任务
│   └── services/
│       ├── ai_provider.py        # 用户 AI 配置加密存取、OpenAI SDK 调用、引用重排
│       ├── web_search.py         # Bing 网页搜索（超时/大小/公网校验/解析）
│       ├── api_key.py            # Key 生成/提取/校验、默认 Key、轮换
│       ├── crypto.py             # RSA-2048 + AES-256-GCM / RSA-OAEP 混合加密
│       ├── users.py              # provision_user、DEFAULT_PASSWORD、邮箱校验
│       ├── security.py           # 滑动窗口限流、客户端 IP、同源校验、密码强度
│       ├── protection.py         # 受保护子树判定、授权清理
│       ├── decorators.py         # @admin_required
│       ├── email_utils.py        # SMTP 通知（未配置降级日志）
│       ├── i18n.py               # 中文 msgid → EN / PATTERNS、I18nJSONProvider
│       ├── embedding.py          # 本地 Transformer embedding 单例
│       ├── chunker.py            # 标题前缀 + 段落重叠分块
│       ├── vector_store.py       # sqlite-vec 建表 / 序列化 / KNN（Web / API 两套 SQL）
│       ├── indexer.py            # 单篇索引：解密 → 分块 → 编码 → 写库
│       ├── index_queue.py        # 异步重建队列、事件、预热
│       ├── remote_images.py      # 外链图片下载 / SSRF 防护 / Markdown 改写
│       └── image_jobs.py         # 全库外链本地化后台任务与状态
└── web/
    ├── templates/index.html      # SPA 壳：登录 / 树 / 编辑区 / 各类弹窗 / 脚本加载
    └── static/
        ├── api-docs.json         # 只读 API 文档唯一数据源（中英双语，6 group）
        ├── css/style.css         # Ink & Paper 令牌与全部样式
        ├── js/                   # i18n/auth/editor/ai/tree/semantic/images/api_docs/app + marked
        └── vendor/               # vditor 3.10.8 / mermaid / katex / purify / fonts
```

### 3.1 项目扫描清单（入口 / 依赖 / 测试 / 模块）

> 按宪法 §14.1，任务开始前先做本地只读扫描；扫描产物维护在本节与上下文章节，只把当前任务需要的文件与证据交给 AI。

| 项 | 清单 / 事实 | 证据 |
|---|---|---|
| 入口 | `run.sh`（启动 / 环境 / 模型 / 解释器）、`wsgi.py`（gunicorn `wsgi:app`）、`web/templates/index.html`（SPA 壳）、`scripts/*.py`（运维 / 检索 / 检查） | 仓库根目录、`scripts/` |
| 运行时依赖 | `requirements.txt`（Flask / gunicorn / SQLAlchemy / cryptography / requests / sqlite-vec / python-docx / openpyxl / torch / transformers / huggingface_hub / openai / pytest）；`requirements-mac-arm.txt`（macOS ARM） | `requirements.txt` |
| 前端依赖（本地 vendor） | Vditor 3.10.8、marked、KaTeX、DOMPurify、Mermaid、KaTeX 字体、思源宋体 Noto Serif SC（Regular/Bold woff2 + OFL.txt） | `web/static/vendor/`、`web/static/js/marked.min.js` |
| 模块清单 | 后端 `core/models/routes/services` + 前端 `web/static/js/*` + 测试 `tests/*` | 本节目录树与模块表 |
| 自动化测试 | `tests/` pytest 套件（隔离临时数据目录）：`test_api_key_readonly`、`test_accounts`、`test_document_protection`、`test_core_security`、`test_crypto`、`test_ai`、`test_web_search`；由 `scripts/verify.sh` 自动运行 | `pytest.ini`、`tests/`、`scripts/verify.sh` |

- **测试边界 / 缺口**：当前自动化覆盖核心安全、账号、文档保护 / 锁定、阅读位置、CSP / 本地字体与加密工具；尚无浏览器 E2E 与 embedding 模型推理测试。新功能按宪法 §14.3 先建立失败测试或验收证据，优先把可复用测试加入 `tests/`。

### 3.2 后端关键符号速查

| 符号 | 位置 | 作用 |
|---|---|---|
| `create_app()` | `core/app.py` | 组装应用、注册蓝图、挂载守卫、初始化 schema / 引导 |
| `_enforce_api_key_read_only` | `core/app.py` | 全局只读守卫 |
| `_enforce_initial_password_change` | `core/app.py` | 初始密码写拦截 |
| `_enforce_same_origin` | `core/app.py` | CSRF 同源校验 |
| `_add_security_headers` | `core/app.py` | CSP 与安全响应头 |
| `_bootstrap_admin` | `core/app.py` | 空库引导管理员 + 补齐默认 Key |
| `in_protected_subtree` / `revoke_subtree_grants` / `revoke_grants_in_protected_subtrees` | `services/protection.py` | 文档保护判定与授权清理 |
| `provision_user` | `services/users.py` | 唯一建号路径 |
| `ensure_default_key` / `rotate_default_key` / `authenticate` | `services/api_key.py` | 默认 Key 生命周期与鉴权 |
| `_can_access` | `routes/views.py` | 节点访问权限判定 |
| `index_node` / `source_hash` | `services/indexer.py` | 单篇索引与内容指纹 |
| `embed_documents` / `embed_query` / `embedding_available` | `services/embedding.py` | 向量编码与可用性 |
| `localize_markdown` / `localize_one` | `services/remote_images.py` | 外链图片本地化 |
| `get_config` / `save_config` / `public_config` / `polish_blocks` / `verify_blocks` / `polish_selection` | `services/ai_provider.py` | 用户 AI 配置、OpenAI SDK 调用、引用重排 |
| `search_web` / `parse_bing_html` | `services/web_search.py` | Bing 搜索与结果解析 |
| `I18nJSONProvider` | `services/i18n.py` | JSON 出口翻译 |

---

## 4. 启动与请求生命周期

### 4.1 启动链路

1. `./run.sh start` 加载 `.env` → 调用 `scripts/init_security_env.py` 补齐 / 生成 `OPS_WIKI_SECRET_KEY`。
2. 解析解释器（`PYTHON_BIN` > conda `wiki` > `.venv`），依赖缺失时安装 `requirements*.txt`。
3. 启动 `gunicorn -w 1 -k gthread --threads 8 wsgi:app`；`wait_for_app` 轮询 `/api/health`。
4. `wsgi.py` 配置日志并调用 `create_app()`：
   - 加载 `Config`；按 `OPS_WIKI_TRUST_PROXY`（默认开）套 `ProxyFix(x_for=1, x_proto=1, x_host=1, x_port=0)`；
   - 注册 `/api/health`、`/robots.txt`、413 处理、`I18nJSONProvider`、`/images/<filename>`；
   - 初始化 `db` / `login_manager`，挂 `user_loader`（停用即失效）与 API Key `request_loader`；
   - 注册蓝图：`auth_bp(/api/auth)`、`views_bp(/api)`、`admin_bp(/api/admin)`、`ai_bp(/api/ai)`；
   - 应用上下文内依次执行：`db.create_all()` → `_migrate_schema()` → `revoke_grants_in_protected_subtrees()` → `_bootstrap_admin()` → `_init_vector_schema()`（全部幂等）；
   - `EMBED_WARMUP=true` 时由后台线程预热 embedding 模型。
5. 每个 SQLite 连接注册事件：`PRAGMA foreign_keys=ON` 并加载 `sqlite-vec`（失败仅告警）。

### 4.2 请求安全链路

**`before_request` 顺序（不可乱序）**

1. `_enforce_api_key_read_only`：强制解析身份（`current_user.get_id()`）；若 `g.auth_via_api_key` 为真且方法非 `GET/HEAD/OPTIONS` → 403。
2. `_enforce_initial_password_change`：`must_change_password` 会话仅放行 `auth.change_password` / `auth.logout` / `auth.login`，其余写请求 403。
3. `_enforce_same_origin`：非安全方法校验 `Origin` / `Referer` 同源（`request.host` + `OPS_WIKI_ALLOWED_ORIGINS`）；无头非浏览器客户端放行，由登录 / Key 鉴权兜底。

**`after_request`（`_add_security_headers`）**

- `X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`、`Permissions-Policy: camera=(), microphone=(), geolocation=()`、`X-Robots-Tag: noindex, nofollow`。
- CSP：`default-src 'self'; script-src 'self' + 3 个 Vditor vendor 文件 sha256；style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: https:; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'`（字体本地 vendor，无外部字体域名）。
- 可选 HSTS（`OPS_WIKI_HSTS=1` 且 HTTPS）。
- `/`、`/api/*`、`/images/*` 设置 `Cache-Control: no-store`。
- SVG 直访由 `/images/<filename>` 路由自行设置更严格的 sandbox CSP，不被覆盖。

### 4.3 响应与国际化

- 路由 handler 统一写中文 `error` / `message`；`I18nJSONProvider` 在序列化时按请求语言翻译（`ops-wiki-lang` cookie，默认英文）。
- 带参数的文案由 `services/i18n.py::PATTERNS` 正则规则匹配；新增中文文案必须同步 `EN` / `PATTERNS`。
- 413 等错误也返回 `{"error": "..."}` JSON。

---

## 5. 数据模型

### 5.1 业务表（`models/models.py`）

| 表 | 字段 | 约束 / 索引 | 说明 |
|---|---|---|---|
| `user` | `id`, `email`(unique, not null), `password_hash`, `nickname`, `is_active`, `is_admin`, `must_change_password`, `last_login_at`, `rsa_public_key`, `rsa_private_key`, `created_at` | 引导管理员是唯一允许 `email=''` 的账号 | 邮箱大小写不敏感查重；密码 werkzeug 哈希；RSA 密钥对建号生成 |
| `node` | `id`, `parent_id`(FK self, `SET NULL`), `title`, `content`, `type`, `owner_id`(FK user), `encrypted_key`, `is_locked`, `lock_password_hash`, `api_hidden`, `sort_order`, `created_at`, `updated_at` | unique `(parent_id, title)` | `type` 为 `document` / `article`；article 内容为混合加密密文；`api_hidden` 开启文档保护 |
| `node_permission` | `id`, `node_id`(FK CASCADE), `grantor_id`(FK user), `grantee_id`(FK user), `is_active`, `created_at` | unique `(node_id, grantee_id)`；索引 `(node_id, grantee_id)` | 授权 / 回收记录；`is_active=True` 为有效 |
| `reading_position` | `id`, `user_id`(FK CASCADE), `node_id`(FK CASCADE), `scroll_top`, `updated_at` | unique `(user_id, node_id)` | 每用户每篇文章的滚动高度 |
| `api_key` | `id`, `user_id`(FK CASCADE), `name`, `key_hash`(sha256, unique), `key_prefix`, `is_active`, `created_at`, `last_used_at`, `expires_at` | `key_hash` unique / index | 只存哈希与前缀；`last_used_at` 最多每 60 秒刷新一次；过期时间可选 |
| `ai_provider_config` | `id`, `user_id`(FK CASCADE, unique), `url`, `api_key_ciphertext`, `api_key_wrapped`, `model`, `max_tokens`, `updated_at` | `user_id` unique / index | 每用户（租户）一条 AI 供应商配置；API Key 用用户 RSA 公钥加密（密文 + 包裹 AES key），不回显明文；`max_tokens` 列保留兼容，实际值始终来自 `.env` 的 `OPS_WIKI_AI_MAX_TOKENS` |

### 5.2 向量表（`services/vector_store.py`，同库）

| 表 | 说明 |
|---|---|
| `node_chunk` | 分块元数据：`id`, `node_id`, `chunk_index`, `title`, `text`, `token_count` 等 |
| `vec_node_chunk` | `vec0` 虚拟表，1024 维 float 向量；`rowid = node_chunk.id` |
| `vec_index_state` | 每节点内容指纹 `source_hash`、块数、模型标识、更新时间 |
| `vec_meta` | 索引元信息：模型、维度、构建时间等 |

### 5.3 迁移策略

- 新表：SQLAlchemy 模型 + 启动时 `db.create_all()`（幂等）。
- 旧库补列：`core/app.py::_migrate_schema()` 逐列 `ALTER TABLE ... ADD COLUMN`：
  - `node`: `is_locked`, `lock_password_hash`, `api_hidden`
  - `user`: `must_change_password`, `last_login_at`
- 新增列必须同步 `_migrate_schema()`、`models.py` 与本文件。

---

## 6. 认证与授权模型

### 6.1 身份来源

1. **Web Session（Flask-Login）**：邮箱或 `admin` 别名登录；`user_loader` 每次请求查库并检查 `is_active`，停用立即失效。
2. **API Key（`request_loader` → `services/api_key.py::authenticate`）**：
   - 提取：`X-API-Key` 优先，其次 `Authorization: Bearer <key>`；
   - 只要请求携带 Key，立即设置 `g.auth_via_api_key = True`（即使 Key 无效）；
   - 校验：`sha256(plain)` 查找 `api_key` → `is_active` → 未过期 → 所属用户存在且 `is_active`；
   - 有效则 `last_used_at` 限频更新（>60s 才写库）；
   - 无效返回 None（最终未登录 401），不泄露 Key 是否存在 / 失效原因。
3. **AI 接口（`/api/ai/*`）**：仅 Web Session 可用；API Key 一律 403（含 GET `/api/ai/config`）；动作接口校验节点属于当前用户且未锁定（`routes/ai.py`）。

### 6.2 访问权限判定（`routes/views.py::_can_access`）

按以下顺序判定节点访问：

1. `node.owner_id == user.id` → 允许；
2. `in_protected_subtree(node)` 为真 → 拒绝（受保护子树仅所有者，非所有者即使有历史授权也不可见）；
3. `node.owner_id is None` → 仅管理员允许（历史无主节点）；
4. 存在 `NodePermission(node_id, grantee_id=user.id, is_active=True)` → 允许；
5. 否则拒绝。

**列表 / 搜索 / 语义检索的额外规则**

- 树 / 扁平列表补齐被授权节点的祖先链，保证树可渲染。
- API Key 视角：
  - 受保护子树（含祖先 `api_hidden` 的后代）全部过滤；
  - 锁定文章在标题搜索与语义检索中排除。
- Web Session 视角：
  - 受保护子树仅所有者可见（按 `in_protected_subtree` 过滤）；
  - 锁定文章列表可见但详情需解锁。

### 6.3 只读 API Key 的不可读范围

| 场景 | API Key 行为 | Web Session 行为 |
|---|---|---|
| 受保护子树节点列表 | 隐藏 | 仅所有者可见；非所有者隐藏 |
| 受保护子树详情 | 403 | 所有者可读；非所有者 404 |
| 受保护子树标题搜索 | 排除（按祖先链） | 所有者可见；非所有者排除 |
| 受保护子树语义检索 | 排除 | 所有者可见；非所有者排除 |
| 受保护子树索引事件 | 排除 | —（事件按用户过滤） |
| 图片读取 | 403 | 需登录 |
| 锁定文章详情 | 403 | 返回空内容 + 解锁遮罩 |
| 锁定文章标题 / 语义搜索 | 排除 | 标题搜索按权限；语义索引跳过 |
| 任意写方法（含 `read-position` / 上传 / 管理） | 403（全局守卫） | 需登录 + 同源 + 权限 |

### 6.4 文档保护生命周期

- **开启**（`PUT /api/nodes/{id}` `{"api_hidden": true}`，仅所有者）：`revoke_subtree_grants(node.id)` 收回节点及整棵子树的有效授权。
- **移入受保护子树**（`move` / `batch-move` / `transfer` 等）：必须自动收回被移动子树内的授权（由 `views.py` 调用 `protection` 辅助函数实现）。
- **启动清理**：`revoke_grants_in_protected_subtrees()` 扫描所有 `api_hidden=True` 节点并收回整棵子树授权，日志告警。
- **分享 / 批量授权 / 转让**：目标或递归范围包含受保护节点一律 403（含 `recursive` 转让检查受保护子节点）；撤销授权仍放行。
- **转让**：受保护节点所有权同样只能所有者操作；`api_hidden` 标记保留。

### 6.5 账号生命周期

- 引导管理员：无 `is_admin=True` 用户时 `_bootstrap_admin()` 调 `provision_user(email='', password='123456', nickname='管理员', is_admin=True, must_change_password=True)`，日志告警；幂等。
- 登录标识解析（`routes/auth.py::_resolve_login_user`）：
  - 含 `@` → 按邮箱大小写不敏感查找；
  - 不含 `@` 且为 `admin` → 仅匹配 `is_admin=True AND email=''`；
  - 其余不匹配。
- 未知账号仍执行 dummy scrypt；错误文案统一「账号或密码错误」；停用账号登录返回 403 待审批 / 联系管理员。
- 改密：校验当前密码 → 新密码策略（长度、不得等于初始 / 当前 / 账号或邮箱）→ 限流 10/15min → 清除 `must_change_password`。
- 角色规则（`routes/admin.py`）：不能取消自己的管理员；不能取消未绑定邮箱管理员的角色；不能重置自己密码；不能停用自己。
- 注册：默认关闭；开启时空库首个用户需 `SETUP_TOKEN` 且自动成为激活管理员；后续用户需管理员审批。

---

## 7. 内容加密与锁定

### 7.1 混合加密（`services/crypto.py`）

```text
plaintext ──AES-256-GCM(random key, random 12-byte nonce)──▶ ciphertext(base64: nonce||ciphertext)
AES key   ──RSA-2048 OAEP-SHA256(owner.rsa_public_key)────▶ encrypted_key(base64)
```

- **article**：创建 / 更新时若内容非空且所有者有公钥，自动加密写入 `node.content` + `node.encrypted_key`。
- **document**：保持明文。
- **读取**：用所有者私钥解密 `encrypted_key` 得 AES key，再解密 `content`；失败记录日志并返回占位 / 密文。
- **分享**：接收方需已有 RSA 公钥（建号即生成）；分享关系本身不改写密文。
- **转让**：用新所有者公钥重新包裹 AES key（递归转让逐个节点处理）。
- 密钥对生成在 `provision_user()` 中完成（`generate_key_pair()`），私钥只存服务端数据库。

### 7.2 锁定文章

- 仅 `article` 可开启；密码用 `werkzeug.generate_password_hash` 存 `lock_password_hash`。
- 每次打开都需要密码：`GET /api/nodes/{id}` 对锁定文章返回 `content: ''`、`locked: true`。
- `POST /api/nodes/{id}/unlock`：限流 10 次 / 10 分钟；校验成功仅本次响应返回明文，不建立跨请求解锁状态。
- 索引器 `index_node` 对锁定文章返回 `skipped`（不建索引）；删除 / 解锁外的路径不会跳过锁定校验。
- 设置锁定：创建时 `is_locked` + `lock_password`；更新时 `PUT /api/nodes/{id}` 的 `is_locked` / `lock_password`（仅所有者、仅 article）。

---

## 8. 文档树与节点生命周期

| 操作 | 端点 | 关键约束 |
|---|---|---|
| 创建 | `POST /api/nodes` | 父节点必须存在且归当前用户所有；根节点必须为 `document`；同级标题唯一（409）；可选 `is_locked` + 密码；article 自动加密；有内容则入队索引 |
| 列表 / 树 | `GET /api/nodes`、`?flat=true` | 返回权限范围内节点；补齐被授权节点的祖先链；API 过滤受保护子树；锁定文章仅返回元信息 |
| 详情 | `GET /api/nodes/{id}` | `_can_access`；API 对受保护 / 锁定 403；返回 `read_position`、`is_owner`、`locked`、`unlocked=False`、`grantees`；解密内容（锁定返回空） |
| 更新 | `PUT /api/nodes/{id}` | 仅所有者；标题 / 内容（article 重新加密）；锁定设置；`api_hidden`（仅所有者，开启时收回授权）；内容或标题变化入队重建索引 |
| 阅读位置 | `PUT /api/nodes/{id}/read-position` | 仅 Web 会话（API Key 403）；校验访问权限；upsert `(user_id, node_id)` |
| 解锁 | `POST /api/nodes/{id}/unlock` | 限流 10/10min；校验锁密码；本次响应返回明文 |
| 删除 | `DELETE /api/nodes/{id}` | 仅所有者；子树含他人 / 无主节点 403；删除后代、授权、阅读位置、向量索引；兄弟 `sort_order` 前移 |
| 单节点移动 | `PUT /api/nodes/{id}/move` | 仅所有者；目标父节点归自己所有；防循环（不能移到自身或后代下）；同级标题冲突检查；移入受保护子树时收回授权 |
| 批量移动 | `POST /api/nodes/batch-move` | 多选去重祖先；预检同名冲突；防循环；目标父节点所有权；受保护子树处理同单移动 |
| 重命名 | `PUT /api/nodes/{id}/rename` | 仅所有者；同级标题唯一；入队重建索引 |
| 标题搜索 | `GET /api/nodes/search` | 仅返回有权节点（owner + 有效授权）；API 排除受保护子树与锁定文章；Web 受保护子树仅所有者 |
| 语义检索 | `GET /api/nodes/semantic-search` | 限流 30/min；权限过滤 + 排除锁定；API 额外排除受保护子树；返回 score / snippet / distance |
| 索引事件 | `GET /api/nodes/index-events` | 首调只返回游标；`?after=<seq>` 返回该用户可见事件；API 过滤受保护节点标题 |
| 分享 | `POST /api/nodes/{id}/share` | 仅所有者；目标为活跃用户；受保护子树 403；邮件通知（降级日志） |
| 取消分享 | `DELETE /api/nodes/{id}/share/{grantee_id}` | 所有者；受保护节点仍允许撤销 |
| 批量授权 | `POST /api/nodes/batch-authorize` | 支持 `recursive`；受保护子树授权 403；撤销仍允许；返回授权 / 撤销计数 |
| 转让 | `POST /api/nodes/{id}/transfer` | 仅所有者；目标为活跃用户；密文用新所有者公钥重包裹；支持 `recursive`；范围含受保护节点 403 |
| 导入 | `POST /api/nodes/import/batch`、`/nodes/import/file`、`/nodes/{parent_id}/import`、`.../import-word`、`.../import-excel` | 父节点必须归当前用户所有；按扩展名分流；导入后触发索引 |
| 图片上传 | `POST /api/images/upload` | 魔数识别；单张 ≤20MB；`secrets` 随机文件名；返回 `{"url": "/images/...", "filename": ...}`（201） |
| 外链本地化任务 | `POST /api/images/localize-external`、`GET .../status` | 后台按用户隔离执行；查询状态按用户隔离 |
| 可分享用户 | `GET /api/users` | 返回活跃用户（排除自己），不含敏感字段 |

---

## 9. 编辑器与渲染管线

### 9.1 前端模块划分

| 文件 | 命名空间 / 导出 | 职责 |
|---|---|---|
| `i18n.js` | `I18n` | 中英字典、`apply()`、语言切换与订阅；初始化扫描 `data-i18n*` |
| `auth.js` | `Auth` | 登录 / 注册、bootstrap 提示、强制改密、资料、API Key 展示与轮换、账号下拉 |
| `editor.js` | `WikiEditor` | 块模型、Vditor IR 编辑面、只读分块渲染、锁定、阅读位置、保存 / 自动保存、AI 编辑接口 |
| `ai.js` | `AI` | AI 设置、全文润色 / 校验分屏、虚线映射、逐块应用 / 取消、选区云朵气泡 |
| `tree.js` | `Tree` | 树渲染、手风琴、右键菜单、拖拽 / 批量移动、搜索、文档保护开关、导入辅助 |
| `semantic.js` | `SemanticSearch` | 侧栏模式切换、语义查询、索引事件轮询 toast |
| `images.js` | `ImageFix` | 「修复图片」后台任务触发、进度轮询、刷新后恢复 |
| `api_docs.js` | `ApiDocs` | 加载 `/static/api-docs.json`，渲染 Tab / 参数 / 样例 / 复制 |
| `app.js` | `App` / `AdminPanel` | Ctrl+S、弹窗事件、用户管理界面 |
| `marked.min.js` | — | 本地 Markdown 解析器（vendor） |

### 9.2 块模型

- 文档按**空行**切块；代码围栏（```` ``` ```` / `~~~`）与独立 `$$` 行内部不切。
- `blocks[]` 即文档；`serializedContent()` 序列化为 Markdown（空块丢弃）；隐藏的 `#markdown-editor` 是源缓存。
- DOM：`#doc-title-bar > #doc-title-input` + `#html-preview.block-stack > #block-list > .doc-block`。
- 状态：`currentNodeId`、`blocks`、`activeIndex`、`activeTextarea`、`isDirty`、`isOwner`、`currentLocked`、`unlockedViewing`。

### 9.3 渲染管线（只读 / 非编辑态）

```text
markdown block
  → marked.parse (GFM 扩展 + KaTeX 行内/块级)
  → DOMPurify.sanitize (缺失则 fail closed，不输出 HTML)
  → paintBlock(el, md, html)
  → Mermaid（代码块 language-mermaid 异步渲染；securityLevel: 'antiscript'，htmlLabels: false 顶层 + flowchart；SVG 再过 DOMPurify；默认 180ms 去抖）
```

- 单块异常只降级该块（`.block-error`）并显示原始 Markdown，**绝不整页重渲染**。
- `paintBlock(el, md, html?)` 是统一渲染入口；高亮时复用 `renderBlockHtml` 后用 `<mark>` 重新绘制。

### 9.4 编辑面（所有者）：Vditor IR

- **懒加载**：仅所有者打开文档时动态插入 `/static/vendor/vditor/dist/index.min.js` 与 `index.css`；`richLoadToken` 防止切换文档竞态。
- **配置**：`cdn: '/static/vendor/vditor'`、`mode: 'ir'`、`cache.enable: false`、`preview.markdown.sanitize: true`、`preview.math.engine: 'KaTeX'`、工具栏（undo/redo、headings、bold/italic/strike、list/ordered-list/check、quote/line/code/inline-code、table/link/upload）、`upload.handler: vditorUploadHandler`。
- **内容同步**：`getValue()` 唯一内容源；`input` 事件 → `isDirty = true` + `scheduleAutoSave()`（60s）+ `scheduleSourceSync()`（600ms 写入 `#markdown-editor`）。
- **初始化异步**：`after` 回调前只缓存 `pendingMarkdown`，回调后 `setValue()` 灌入并绑定滚动监听；`setValue` 期间 `suppressVditorInput = true`（300ms 防抖回环）。
- **图片上传**：`vditorUploadHandler` 逐个 POST `/api/images/upload`（成功返回 201 `{"url": "/images/...", "filename": ...}`），拼 Markdown 图片语法后通过 `vditor.insertMD()` 自行插入（Vditor 不消费 handler 返回值，返回字符串仅作错误提示）；上传期间切换文档则丢弃结果。
- **语言切换**：`rebuildVditorForLang()` 保存滚动位置 → 销毁重建 → 重新灌入内容。
- **只读面 / 编辑面切换**：`setRichMode(on)` 切换 `body.rich-mode`，显示 `#vditor-editor` 或 `#html-preview` 二选一。

### 9.5 表格、粘贴、保存

- **表格**：只读块中的单元格点击变 `input`；`Enter` / `Tab` / 失焦按行映射写回 Markdown（`| … |` 重建）；`Esc` 取消；行内 Markdown 用 `marked.parseInline` + DOMPurify（允许 `<mark>`）。
- **粘贴**：文本 Markdown → `insertPastedMarkdown(text, ta)` 切块渲染（编辑态按光标拆分、非编辑态追加文末）；`Ctrl/⌘+Shift+V` 保留源码；图片仍走上传。
- **保存**：`Ctrl/⌘+S` → `performSave()`；停止输入 60s 后自动保存（无改动跳过）；`performSave()` 先 `commitActive()` 再 `getContent()`；空白内容不保存；403 提示无权限。
- **标题**：标题栏 `#doc-title-input` 修改同步保存（防抖）+ 更新侧栏。
- **高亮搜索**：仅只读视图可用；匹配计数、上 / 下一个、滚动定位；编辑态隐藏旧 `#md-toolbar` 与高亮控件。

### 9.6 阅读位置

- `loadContent(nodeId, markdown, grantees, isOwner, locked, unlocked, title, readPosition)`：
  - 第 7 参数 `title`、第 8 参数 `readPosition`；外部 4 处调用点必须同步；
  - 本地缓存 `readPositions`（最新高度）与 `persistedReadPositions`（已回传高度）。
- 滚动：`scheduleReadPositionSave` 700ms 去抖 → `PUT /api/nodes/{id}/read-position`（`keepalive: true`）；切换文档 / 显示占位前 `flushCurrentReadPosition()`。
- 恢复：渲染 / Vditor 初始化完成后按目标高度恢复；`scrollRestoreToken` 防止过期异步恢复；用户手动滚动调用 `cancelScrollRestore()` 立即取消；内容不足时有限重试。
- 编辑态滚动容器：Vditor `pre.vditor-reset`；只读态滚动容器：`#html-preview`。

### 9.7 锁与只读状态

- 锁定文章打开：`loadContent(..., locked=true, unlocked=false)` 显示 `#lock-overlay`；解锁成功后 `loadContent(..., true, true, ...)` 展示内容，`unlockedViewing=true` 仅当前视图有效。
- 非所有者：`isOwner=false` 时无 Vditor、无标题编辑、`#block-list.is-readonly`、`#readonly-badge` 显示、块不可编辑。

### 9.8 AI 辅助编辑（`web/static/js/ai.js` + `routes/ai.py`）

- **AI 设置**：账号菜单 `#btn-ai-settings` → 弹窗保存 `url / apikey / model`（`PUT /api/ai/config`；`max_tokens`、`reasoning_effort`、上下文窗口仅由 `.env` 配置，不提供界面输入）；`GET` 只返回 `configured / url / model / max_tokens(有效默认值) / has_apikey / updated_at / context_window`，不返回明文 Key。
- **工具条按钮**：`#ai-toolbar` 的「全文润色」「全文校验」均为纯 SVG 图标按钮（无中文/文字标签，仅保留 `aria-label`；外层 `#toolbar` 整行隐藏），仅在 AI 配置完整且当前文章为所有者、未锁定时显示（`AI.onEditorStateChange` 在 `loadContent` / `showPlaceholder` 触发）。`editor.js::dockRichControls()` 把 `#ai-toolbar`、`#btn-lock`、`#save-status` 移入 `.vditor-toolbar` 右侧 `.vditor-rich-controls`；`destroyVditor()` 时 `undockRichControls()` 还原，语言切换 / 重建后重新 dock。
- **分屏等高**：`#ai-split-view` 使用 CSS Grid（`minmax(0,1fr) 1px minmax(0,1fr)` + 单行 `minmax(0,1fr)`），两侧 `.ai-pane-header` 固定 38px、`.ai-blocks` 等高滚动；左右窗格滚动按比例双向同步（70ms 防循环窗口）。
- **全文分屏（`#ai-split-view`）**：
  - `WikiEditor.splitBlocks(getContent())` 得到原始块；请求 `POST /api/ai/polish` 或 `/verify` 携带 `{node_id, blocks, stream:true}`，后端返回 SSE（`status / block_start / delta / block_end / evidence / done / error`）；不支持流式时自动回退 JSON 响应；
  - 左窗格 `.ai-left-block[data-index]` 用 `WikiEditor.renderReadonlyBlock`（marked + KaTeX + DOMPurify + Mermaid）渲染原文；右窗格 `.ai-result-block[data-index]` 流式增量渲染修订块（`.is-streaming` 光标），`block_end` 后加右下「取消 / 应用」；校验模式额外渲染证据清单块（`data-type="evidence"`）；
  - 左右窗格滚动按比例双向同步（`syncScrollBetween`，70ms 防循环忽略窗口）；SVG `#ai-dashes` 根据左右块 `getBoundingClientRect()` 绘制虚线曲线（滚动 / resize / 流式渲染后重算）；
  - 应用段落调用 `WikiEditor.applyAiBlock(index, revised)`（替换原文该块 → 更新隐藏源 / Vditor → `performSave(false)` 自动保存）；应用证据清单调用 `appendAiEvidence(evidenceMarkdown)`；取消仅移除右侧块与虚线；全部处理完或点击退出关闭分屏（`AbortController` 中止流）。
- **选中文字 AI 润色**：在 `#vditor-editor` 内选中非空文本后右键 → `#ai-selection-menu`「AI 润色」；捕获 `Range.cloneRange()` 与选中文本，请求 `POST /api/ai/polish-selection` `stream:true`；结果展示在 `position: fixed` 的 `.ai-selection-bubble`（圆角气泡 + `--shadow-lg` 阴影，无左侧小圆思考装饰；z-index 900 低于 overlay / context），基于 Range `getClientRects()` 合并锚点定位：**默认位于选区上方约两行文本高度处**（空间不足时才回退下方），限制在 topbar / Vditor toolbar 底部与编辑器容器范围内，选区滚出可视区时隐藏；独立 SVG `.ai-bubble-connector`（z-index 899）从气泡底部/顶部绘制虚线连接至选区，并以箭头指向选区、虚线矩形描边选区；内容流式增长时气泡随内容增高（`max-height:55vh`）并实时重排；应用使用 Range / `execCommand('insertText')` 替换并调用 `WikiEditor.notifyExternalAiEdit()` 同步保存，失败回退 `replaceSelectionFallback()`；取消 / `Esc` / 外部点击关闭并 abort 流。
- **安全**：AI 返回内容统一经 `WikiEditor.renderMarkdownHtml` / `renderReadonlyBlock`（DOMPurify fail closed）；AI 接口仅 Web 会话，API Key 一律 403；配置按 `user_id` 隔离，Key 用 RSA 混合加密存储。

### 9.9 编辑区布局

- `.rich-editor` flex 占满标题栏以下剩余视口高度；滚动容器 `pre.vditor-reset` 满高、`padding-bottom` 留白、隐藏滚动条、聚焦 / 选区保持纸面透明。
- Vditor 工具栏与标题 / 正文同宽（880px 居中）。
- 尾部预留**半屏高度**空白（CSS 变量 `--editor-tail-height` 为 `clientHeight * 0.5`，驱动 `::after`，不写入 Markdown），让最后一段最多上移到可视区域中间而非顶到最上方。
- Toast 固定顶栏下方。

---

## 10. 语义检索管线

### 10.1 模型与编码（`services/embedding.py`）

- 进程内懒加载单例；`embedding_available()` 检查依赖与模型文件（缺失时索引 `skipped`、检索 503）。
- 按 `config.json.model_type` 区分：
  - BERT 系（`bert` / `xlm-roberta` / `roberta`，BGE）：右填充、`[CLS]` 池化、中文查询指令「为这个句子生成表示以用于检索相关文章：」；
  - Qwen 系：左填充、last-token 池化、英文查询指令 `Given a web search query, retrieve relevant passages that answer the query`。
- 设备：`OPS_WIKI_EMBED_DEVICE=cpu|gpu`，GPU 不可用自动回退 CPU；精度 `fp32|bf16|fp16`；batch 16、CPU 线程 4；输出 1024 维归一化向量。

### 10.2 分块（`services/chunker.py`）

- 每块以文章标题开头；剥离图片 / 链接、清洗空白；按空行段落贪心累积。
- 目标 450 token、相邻块 15% 重叠、单块上限 512 token（超长硬切）。

### 10.3 存储与 KNN（`services/vector_store.py`）

- `ensure_schema()` 幂等创建 `node_chunk` / `vec_node_chunk` / `vec_index_state` / `vec_meta`。
- 两套静态 SQL：
  - Web：仅排除锁定文章；
  - API：额外按 `api_hidden` 排除受保护子树（调用方再按祖先链复核）。
- 候选池 `max(limit * 40, 200)`；每个节点只保留最相关一块。
- 相似度：向量归一化后 `score = clamp(1 - distance² / 2, 0, 1)`。

### 10.4 索引与队列

- **单篇索引**（`services/indexer.py::index_node`）：读取节点明文（锁定 / 空 / 无模型 → `skipped`）→ `source_hash(title, plaintext)` 比对指纹 → 分块 → 编码 → 事务内替换 `node_chunk` / `vec_node_chunk`、更新 `vec_index_state`。
- **异步队列**（`services/index_queue.py`）：
  - 后台 daemon 线程 + 去重队列；保存 / 新建 / 改名 / 导入后 `submit(node_id, user_id)`；
  - 进程内事件 `deque(maxlen=500)`，记录 `user_id / node_id / title / status / chunks / reason / seq`；
  - `GET /api/nodes/index-events?after=<seq>` 轮询驱动前端 toast；`skipped` 不产生用户提示。
- **预热**：`EMBED_WARMUP=true` 启动后台线程加载模型。
- **脚本**（`scripts/build_vectors.py`）：
  - 默认增量、`--rebuild` 全量、`--node-id <id> --force` 单节点、`--prune` 清理已删除节点残留。

### 10.5 语义检索接口

- `GET /api/nodes/semantic-search?q=&limit=`：限流 30/min；`limit` 1–30；权限过滤 + 排除锁定；API 排除受保护子树；返回 `node`、`chunk_index`、`snippet`、`distance`、`score`。
- 模型缺失 / 依赖缺失 → 503 明确提示。

---

## 11. 文件导入与外链图片

### 11.1 导入格式与分流

- 通用入口 `POST /api/nodes/import/file` 按扩展名分流：
  - `.md` / `.markdown` / `.txt` / 常见源码文件 → Markdown / 文本；
  - `.docx` / `.doc` → Word；
  - `.xlsx` / `.xlsm`（及 `.xls` 入口校验）→ Excel。
- 专用入口：`/nodes/{parent_id}/import`（Markdown / 文本）、`.../import-word`、`.../import-excel`、`/nodes/import/batch`（JSON）。
- 所有导入校验父节点归当前用户所有；导入内容触发异步索引。

### 11.2 Word

- `.docx`：`python-docx` 解析；标题样式 → Markdown 标题；段落 / 内嵌图片 / 链接按文档顺序输出；超链接转 Markdown 链接；图片落盘到 `imgs/` 并保留相对位置。
- `.doc`：探测 `soffice` / `libreoffice` / macOS 默认路径，LibreOffice headless（超时 120s）转 `.docx`；不可用返回明确错误，不影响 `.docx`。

### 11.3 Excel

- `openpyxl` 读取；每个 Sheet 转为独立 Markdown 表格。

### 11.4 外链图片本地化（`services/remote_images.py`）

- 触发时机：Markdown / Word 导入、手动「修复图片」任务。
- 约束：
  - 仅 `http/https`；DNS 解析全部地址必须为公网（拒绝 private / loopback / link-local / 保留段等）；
  - 逐跳重定向校验（最多 5 跳，每跳重新校验目标）；
  - 单张 ≤ 20MB；单篇 120 秒时间预算；并发 6；超时 `(5, 20)`；
  - 魔数识别图片扩展名（不信任 URL 后缀 / Content-Type）；
  - 代码围栏与行内代码掩码不处理；引用式图片定义按需改写；失败保留原外链；失败摘要最多 50 条。
- 后台任务（`services/image_jobs.py`）：
  - 按用户隔离；仅扫描该用户拥有且未锁定的文章；
  - 解密 → 下载改写 → 重新加密 → 提交并按需入队索引；
  - 状态可查询（`GET /api/images/localize-external/status`），刷新后恢复轮询。

---

## 12. 前端架构与设计系统

### 12.1 SPA 壳（`web/templates/index.html`）

- 顶栏：`#topbar` → 语言胶囊 + 账号胶囊（`#user-menu` 下拉：账号、API 使用说明、修复图片、用户管理、登出）。
- 侧栏：模式切换（树 / 语义）、搜索框、`#tree-container`、`#search-results`。
- 主区：分享条、工具栏（只读高亮 + 旧 md 工具栏 + 状态 / 只读徽标 / 锁定）、编辑区（占位、标题、块列表、Vditor 宿主、隐藏 `#markdown-editor`、回到顶部、锁定遮罩）。
- 弹窗：登录 / 注册、强制改密（`#force-change-overlay` 不可关闭）、用户管理、上下文菜单、批量授权、转让、分享、锁定、资料、API Key、API 文档、新建 / 重命名等。
- 全局：`#toast`（顶栏下 `calc(var(--topbar-height) + 12px)`）。

### 12.2 设计系统 Ink & Paper

- 令牌集中在 `web/static/css/style.css`：
  - 颜色：墨蓝 `#14202e`、暖纸 `#faf7f1`、黄铜 `#a9762c`；通过 `--color-*`、`--font-size-*`、`--font-display` 引用。
  - 字体：全站 `--font-family` / `--font-display` 使用思源宋体栈（`Source Han Serif SC` / `Noto Serif SC`，本地 vendor 400/700 woff2，`font-display: swap`，SIL OFL 1.1）；代码块保留 monospace 栈；不请求 Google Fonts。
  - **禁止**组件内散落硬编码色值。
- 顶栏仅语言胶囊 + 账号胶囊；账号操作全部收进 `#user-menu`（`aria-expanded`、`Esc` / 外部点击收起）。
- 响应式 / 视觉约束与宪法 §7 一致。

### 12.3 国际化机制

- 前端：`I18n` 字典（en / zh key 对齐）；HTML 用 `data-i18n` / `data-i18n-placeholder` / `data-i18n-title` / `data-i18n-aria`；JS 用 `I18n.t()`；语言存 `localStorage` + cookie `ops-wiki-lang`；切换后广播订阅（Vditor 重建、API 文档重渲染）。
- 后端：`services/i18n.py` 以中文原文为 msgid，`EN` 字典 + `PATTERNS` 参数模板；`I18nJSONProvider` 仅在 JSON 出口翻译 `error` / `message`；分享邮件用 `t()`。
- 校验：`scripts/check_i18n.py` 检查 JS 残留中文（注释 / console 除外）、HTML key 存在性、en/zh key 对齐、后端文案覆盖（含 f-string / 动态拼接）、模板字符串误用。

### 12.4 内置 API 文档

- `web/static/api-docs.json`：中英双语，6 个 group（快速开始 / 文档树 / 节点详情 / 标题搜索 / 语义检索 / 辅助接口）；每个接口包含 method / path、参数（`in` / `type` / `required` / 说明）、响应示例与字段说明、curl / Python / Java 示例。
- `api_docs.js` 仅取数与渲染；示例 Key 固定占位 `owk_your_key_here`；站点地址用运行时 `location.origin`。
- 修改只读接口必须同步 JSON；回归覆盖 6 Tab、路径可见、三语言样例渲染、语言切换刷新。

---

## 13. 接口总览

### 13.1 认证 `/api/auth`（`routes/auth.py`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/config` | 登录页配置（注册开关；仅首登前引导管理员返回 bootstrap 提示） |
| POST | `/register` | 公开注册（默认 403；空库需 setup token） |
| POST | `/login` | 邮箱或 `admin` 别名 + 密码 |
| POST | `/logout` | 清会话与 Cookie |
| GET | `/me` | 当前用户 |
| POST | `/change-password` | 校验旧密码 / 策略 / 限流；清除 `must_change_password` |
| PUT | `/profile` | 修改自己的昵称 |
| GET | `/api-key` | 查看自己的默认 Key 元信息（不返回明文） |
| POST | `/api-key/regenerate` | 轮换默认 Key，明文仅本次返回（5/h） |

### 13.2 文档 `/api`（`routes/views.py`）

见 [第 8 节](#8-文档树与节点生命周期) 的完整端点与约束表；补充：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/nodes` | 树 / `?flat=true` 扁平列表（权限过滤 + 祖先链补全） |
| GET | `/nodes/search` | 标题搜索 |
| GET | `/nodes/semantic-search` | 语义检索（30/min） |
| GET | `/nodes/index-events` | 索引事件轮询 |
| GET | `/users` | 可分享的活跃用户（排除自己） |
| POST | `/images/upload` | 图片上传 |
| POST / GET | `/images/localize-external` / `.../status` | 外链图片后台任务 |

### 13.3 管理 `/api/admin`（`routes/admin.py`，均 `@admin_required`）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/users` | 用户列表（无密码 / Key 材料，仅 `has_api_key`） |
| POST | `/users` | 新建用户（邮箱必填唯一、初始密码、强制改密、预置 Key） |
| PUT | `/users/{id}` | 改昵称 / 邮箱 / 管理员角色（行为规则见宪法 §4.4） |
| POST | `/users/{id}/reset-password` | 重置为初始密码（不能重置自己） |
| POST | `/users/{id}/approve` | 审批激活 |
| POST | `/users/{id}/deactivate` | 停用（不能停自己；Session 与 Key 立即失效） |

### 13.4 AI `/api/ai`（`routes/ai.py`，仅 Web 会话；API Key 一律 403）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/config` | 本人 AI 配置元信息（不返回明文 API Key；含 `context_window`） |
| PUT | `/config` | 保存 `url / apikey(留空保留) / model`；URL 仅 http/https 且禁止内网 / 本机；`max_tokens` 由 `.env` 的 `OPS_WIKI_AI_MAX_TOKENS`（默认 131072，且 ≤ 上下文窗口）决定 |
| POST | `/polish` | 全文润色：`{node_id, blocks}` → JSON `{items:[{index, original, revised}]}`；`stream:true` 时 SSE |
| POST | `/verify` | 全文校验：LLM 检索词 → Bing 搜索 → 修订 + `[E#]` 引用 → JSON `{items, evidence, evidence_markdown}`；`stream:true` 时 SSE |
| POST | `/polish-selection` | 选中文字润色：`{node_id, text}` → JSON `{text}`；`stream:true` 时 SSE |

> 所有动作接口校验所有者 / 未锁定、每用户限流 10/min（429 + Retry-After）、输入预算受上下文窗口约束；错误统一中文消息经 i18n 翻译；SSE 事件类型 `status/block_start/delta/block_end/evidence/done/error`；**不属于只读 API 文档范围**。

### 13.5 其他

- `GET /api/health`（健康检查）、`GET /robots.txt`（Disallow 全部）、`GET /`（SPA）、`GET /images/<filename>`（需登录；SVG sandbox CSP；API Key 403）、`/static/*`（本地资源）。
- **只读 API 契约**：`GET/HEAD/OPTIONS` 放行；权限等价于 Key 所属用户；受保护子树与锁定文章按宪法 §2.3 不可读；详细参数 / 响应 / 示例以 `web/static/api-docs.json` 为唯一数据源。

---

## 14. 运维、配置与升级

### 14.1 配置（`.env`）

| 分类 | 变量（默认值） |
|---|---|
| 必填 / 基础 | `OPS_WIKI_SECRET_KEY`（自动生成）、`OPS_WIKI_HOST`（`127.0.0.1`；生产 `0.0.0.0`）、`OPS_WIKI_PORT`（`5100`）、`OPS_WIKI_DATA_DIR`（`./data`） |
| 语义检索 | `OPS_WIKI_EMBED_MODEL`（空→`<DATA_DIR>/models/embedding`）、`OPS_WIKI_EMBED_REPO`（`Qwen/Qwen3-Embedding-0.6B`）、`OPS_WIKI_EMBED_DEVICE`（`cpu`）、`OPS_WIKI_EMBED_DTYPE`（`fp32`）、`OPS_WIKI_EMBED_WARMUP`（`true`）、`OPS_WIKI_EMBED_BATCH`（`16`）、`OPS_WIKI_EMBED_THREADS`（`4`） |
| 安全 / 会话 | `OPS_WIKI_COOKIE_SECURE`（示例 `0` / 代码默认 `1`）、`OPS_WIKI_ALLOW_REGISTRATION`（`0`）、`OPS_WIKI_SETUP_TOKEN`（空）、`OPS_WIKI_TRUST_PROXY`（`1`）、`OPS_WIKI_ALLOWED_ORIGINS`（空）、`OPS_WIKI_HSTS`（`0`）、`OPS_WIKI_MAX_UPLOAD_MB`（`64`）、`OPS_WIKI_SESSION_HOURS`（`12`）、`OPS_WIKI_MIN_PASSWORD_LENGTH`（`12`） |
| 邮件 | `OPS_WIKI_MAIL_SERVER` / `_PORT`(587) / `_USERNAME` / `_PASSWORD` / `_SENDER`（未配置降级日志） |
| AI 助手 | `OPS_WIKI_AI_REASONING_EFFORT`（`high`，空则不传）、`OPS_WIKI_AI_CONTEXT_WINDOW`（`1000000` tokens，约束输入估算与 max_tokens 上限）、`OPS_WIKI_AI_MAX_TOKENS`（`131072`，最大输出 token，仅管理员配置） |
| 运行 | `LOG_DIR`（`./.run/logs`）、`PYTHON_BIN` / `CONDA_ENV` / `CONDA_BASE`（自动探测） |

配置读取链路：`run.sh` 加载 `.env`；`core/config.py::_load_env_file()` 使用 `os.environ.setdefault`，支持 `OPS_WIKI_ENV_FILE` 指向测试文件；相对路径按项目根解析。

### 14.2 日志与数据

- 日志 / PID：`./.run/logs/`（可由 `LOG_DIR` 覆盖）。
- 数据：`<DATA_DIR>/db/wiki.sqlite`（含 WAL/SHM）、`<DATA_DIR>/imgs/`、模型目录。
- 备份：`.env` + 数据目录 + 模型目录；数据库含 RSA 私钥与密文，限制访问权限；停服复制最稳妥或使用 SQLite 在线备份。

### 14.3 升级 Vditor 后更新 CSP 哈希

```bash
cd web/static/vendor/vditor/dist/js
for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
  printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
done
```

将输出替换到 `src/ops_wiki/core/app.py::_APP_CSP` 的 `script-src`（只放行这三个文件，禁止 `unsafe-inline` / `eval`）。

### 14.4 常用命令

```bash
./run.sh start|stop|restart|status|setup|model|python
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com
./run.sh python scripts/manage_api_key.py create --user user@example.com --name ai-coach [--days 365]
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>
./run.sh python scripts/check_i18n.py
./run.sh python scripts/check_docs.py
./scripts/verify.sh
./run.sh python scripts/build_vectors.py [--rebuild|--node-id N --force|--prune]
./run.sh python scripts/download_model.py
./run.sh python scripts/init_security_env.py --force
```

### 14.5 公网部署建议

- 优先 HTTPS 反向代理（Nginx / Caddy）或 VPN / 内网组网（Tailscale / WireGuard）。
- `OPS_WIKI_COOKIE_SECURE=1`（HTTPS 下）、保持 `OPS_WIKI_ALLOW_REGISTRATION=0`、长且唯一密码。
- 按需 `OPS_WIKI_HSTS=1`、`OPS_WIKI_ALLOWED_ORIGINS`、`OPS_WIKI_TRUST_PROXY=1`（且仅可信代理可访问应用端口）。

---

## 15. 质量保障与验证

| 脚本 | 检查内容 |
|---|---|
| `scripts/verify.sh` | 统一入口：文档体系检查 + i18n 检查 + pytest 自动化测试 + Python 语法编译 + Shell 语法检查 + 仓库卫生检查（禁止跟踪 `.env` / 数据 / 模型 / SQLite）+ 本地字体检查（无 Google Fonts 引用、思源宋体文件存在）；任一失败即非零退出 |
| `scripts/check_docs.py` | 必需文档存在且非空；Markdown 相对链接有效；宪法版本 / 红线 / §13–§14 治理条款存在；AGENTS 短规则引用存在；架构治理事实标记存在；ADR 编号唯一且含必需章节；模板必填章节；`docs/observations.csv` 字段 / 取值合法；`.codebuddy/rules/` 存在；测试配置存在；文档 / API 文档中无真实 API Key（禁止 `owk_` 长随机串） |
| `scripts/check_i18n.py` | JS 残留中文、HTML i18n key、en/zh 对齐、后端 `error` / `message` 覆盖（含 f-string 与动态拼接）、模板字符串误用 |
| 回归矩阵 | 见 [constitution.md](constitution.md) 第 11 节：守卫 / 鉴权 / 文档保护 9 项 curl、账号闭环、编辑器消毒与阅读位置、API 文档 6 Tab、语义检索权限过滤、导入 / SSRF |

- **自动化测试现状**：`tests/` 下已有 pytest 自动化测试（35 项），覆盖只读 API Key、账号闭环、文档保护 / 锁定文章、阅读位置、CSP / 本地字体、混合加密、基础安全头与同源校验，以及 AI 配置加密 / 租户隔离 / 权限 / 润色 / 校验引用重排 / 流式 SSE / reasoning_effort / 上下文窗口 / 限流与 Bing 解析；测试使用临时 `OPS_WIKI_DATA_DIR` 与临时 `OPS_WIKI_ENV_FILE`，不读取 `.env` / 生产数据；AI 与搜索均 mock，不访问外部服务；`./scripts/verify.sh` 自动运行。缺口：尚无浏览器 E2E 与 embedding 模型推理测试。
- **验证纪律**：验证结果必须来自实际执行；失败 / 跳过必须如实记录，禁止伪造。

---

## 16. 已知边界与非目标

- **单 worker 约束**：限流器、索引队列、事件、embedding 单例均为进程内状态；水平扩展需先重构为共享存储（当前明确不做）。
- **SQLite 并发**：WAL 支持并发读；写锁等待 5 秒；适合个人 / 小团队。
- **向量维度固定 1024**：`vec0` 表维度固定；更换模型必须 1024 维（`download_model.py` 校验 `hidden_size`），否则需全量重建并迁移。
- **索引模型缺失降级**：无模型时语义检索 503、索引 `skipped`；不影响编辑 / 检索外功能。
- **无实时协作**：保存为整篇覆盖（`PUT /api/nodes/{id}`），无冲突合并。
- **无多租户 / 组织隔离**：权限模型为单实例内的所有者 + 节点授权 + 管理员。
- **非目标领域**：语音、会话、面试记录不进入本项目（宪法红线）。
- **客户数据 / 支付**：当前不涉及客户 / CRM / 交易数据与支付接口；如未来需要，先更新宪法 + spec + 合规评估（宪法 §13.3）。
- **外部依赖边界**：运行时外部网络请求为可选 SMTP、用户触发的外链图片下载、用户配置的 AI 供应商推理接口（OpenAI SDK）以及全文校验的 Bing 网页搜索；字体（思源宋体 / Noto Serif SC）已本地 vendor，无外部字体请求；模型与依赖仅在初始化阶段下载（宪法 §13.2）。新增第三方调用需审批。
- **历史遗留**：`README.md` / `README.en.md` 中作者机器示例路径属历史文档，不要求随手改。

---

## 17. 架构决策记录索引

| ADR | 主题 |
|---|---|
| [0001](adr/0001-read-only-api-keys.md) | 全局只读 API Key 与默认 Key 预置 |
| [0002](adr/0002-hybrid-encryption-and-protection.md) | 混合加密、锁定文章与文档保护模型 |
| [0003](adr/0003-dual-editor-pipeline.md) | 编辑面 Vditor IR + 只读面分块渲染 |
| [0004](adr/0004-local-semantic-search.md) | 本地 sqlite-vec 语义检索与异步索引 |
| [0005](adr/0005-account-lifecycle.md) | 账号闭环、强制改密与邮箱 / 角色规则 |
| [0006](adr/0006-single-process-runtime-and-config.md) | 单 worker 运行时与 `.env` 集中配置 |
| [0007](adr/0007-frontend-stack-and-design-system.md) | 零构建原生前端与 Ink & Paper 设计系统 |
| [0008](adr/0008-spec-driven-documentation.md) | Spec-Driven 文档体系与单一事实来源 |
| [0009](adr/0009-vibe-coding-governance.md) | Vibe Coding 治理、规则晋升、功能拆分与问题观察 |
| [0010](adr/0010-local-source-han-serif-fonts.md) | 本地化思源宋体并移除 Google Fonts 运行时请求 |
| [0011](adr/0011-automated-tests.md) | 引入 pytest 自动化测试与本地验证门禁 |
| [0012](adr/0012-ai-provider-polish-verify.md) | 用户级 AI 供应商配置与全文润色 / 校验 / 选中文字润色（含流式 / 工具栏 / 气泡迭代） |
