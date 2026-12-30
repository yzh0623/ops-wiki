# Ops Wiki

[English](README.en.md) | 中文

基于 **Flask 3 + SQLite（WAL）+ sqlite-vec** 的轻量级个人 / 团队知识库，单页应用、无前端构建步骤。提供树形文档、Markdown 富文本编辑（编辑面 Vditor IR / 只读面分块渲染）、文章级加密、分享与密码锁定、本地语义检索、AI 助手（全文润色 / 全文校验 / 选中文字润色），以及面向机器调用方的**只读 API Key**。

- **零外部服务**：数据库、向量索引、图片、会话全部本地化，不需要 Redis / PostgreSQL / 向量数据库
- **一键启动**：首次 `./run.sh start` 自动生成 `.env`、准备 Python 环境并启动服务
- **配置集中**：用户只需编辑根目录 `.env`（模板 `.env.example`，首次自动生成）
- **安全默认**：AES-256-GCM + RSA-2048 混合加密；API Key 全局只读；登录限流 / CSRF / CSP / DOMPurify / SSRF 防护
- **中英双语**：界面、后端提示、分享邮件、内置 API 文档均支持中 / 英切换
- **AI 助手**：每个账号可配置 OpenAI 兼容服务（URL / API Key / Model）；编辑区支持全文润色、全文校验（联网搜索 + `[E#]` 引用编码 + 证据清单）与选中文字 AI 润色

---

## 快速开始

### 环境要求

- Linux / macOS（Windows 建议 WSL2）
- Python 3.10–3.12（推荐 3.12；`run.sh` 自动优先 3.12 / 3.11 / 3.10）
- 可选：conda（有则自动创建 `wiki` 环境，否则自动创建项目内 `.venv`）
- 可选：LibreOffice（仅旧版 `.doc` 导入需要）
- 可选：本地 embedding 模型（约 1.2GB；未安装时非语义功能全部可用）

### 一键启动

```bash
git clone <repo-url> ops-wiki
cd ops-wiki
./run.sh start
```

首次执行会自动完成：

1. 从 `.env.example` 生成 `.env`，生成随机 `OPS_WIKI_SECRET_KEY`（权限 600，已被 `.gitignore` 忽略）
2. 探测可用的 conda `wiki` 环境或 `.venv`；缺失时创建环境并安装 `requirements.txt`（macOS arm64 使用 `requirements-mac-arm.txt`，CPU 版 PyTorch）
3. 以 gunicorn 单 worker + gthread 8 线程启动，监听 `.env` 的 `OPS_WIKI_HOST:OPS_WIKI_PORT`（默认 `127.0.0.1:5100`）
4. 应用启动时自动建表、迁移旧库、创建引导管理员、为所有用户补齐默认只读 API Key

打开 <http://127.0.0.1:5100>，首次登录：

| 账号 | 密码 |
|---|---|
| `admin` | `123456` |

首次登录会**强制修改密码**（默认 ≥12 位，且不能等于初始密码 / 当前密码 / 账号）。在「用户管理」绑定邮箱后，`admin` 别名自动失效，改用邮箱登录。

> 所有脚本用项目解释器执行：`./run.sh python scripts/<脚本>.py`，无需手动激活 conda / venv。

### 启用语义检索（推荐）

```bash
./run.sh model
```

脚本读取 `.env` 的 `OPS_WIKI_EMBED_REPO`（默认 `Qwen/Qwen3-Embedding-0.6B`，1024 维），下载到 `<OPS_WIKI_DATA_DIR>/models/embedding`（或 `OPS_WIKI_EMBED_MODEL` 指定的目录）。模型就绪后首次查询懒加载；也可 `./run.sh restart` 触发后台预加载。

```bash
./run.sh model --mirror https://hf-mirror.com      # 使用 Hugging Face 镜像
./run.sh model --repo BAAI/bge-large-zh-v1.5       # 换用其它 1024 维模型
```

- 未安装模型时应用照常运行：语义检索返回 `503`，保存后的向量重建任务安静跳过（`status=skipped`），不影响编辑和检索之外的任何功能。
- 脚本会校验模型 `config.json` 的 `hidden_size == 1024`，避免与固定向量表维度冲突。

### 日常命令

| 命令 | 作用 |
|---|---|
| `./run.sh start` | 启动（首次自动初始化 `.env` 与依赖环境） |
| `./run.sh stop` | 停止服务 |
| `./run.sh restart` | 重启 |
| `./run.sh status` | 查看进程、监听地址、配置文件与日志路径 |
| `./run.sh setup` | 只初始化 `.env` + Python 环境，不启动 |
| `./run.sh model [参数]` | 下载 / 检查 embedding 模型 |
| `./run.sh python <脚本> [参数]` | 用项目解释器执行脚本 |

日志 / PID 默认写入 `./.run/logs/`（可在 `.env` 用 `LOG_DIR` 覆盖）。

---

## 配置：只改根目录 `.env`

配置读取链路：`run.sh` 加载 `.env` 参与默认值解析；`core/config.py::_load_env_file()` 用 `os.environ.setdefault` 读取同一文件（不依赖 `python-dotenv`，可用 `OPS_WIKI_ENV_FILE` 指向测试文件）。用户不需要修改任何源码路径。

### 常用项

| 变量 | 默认 | 说明 |
|---|---|---|
| `OPS_WIKI_SECRET_KEY` | 自动生成 | 会话签名密钥；留空时 `init_security_env.py` 自动生成并写回；**不可泄露 / 不进 Git** |
| `OPS_WIKI_HOST` | `127.0.0.1` | 监听地址；局域网 / 公网访问改为 `0.0.0.0`（需 HTTPS + 强口令） |
| `OPS_WIKI_PORT` | `5100` | 监听端口 |
| `OPS_WIKI_DATA_DIR` | `./data` | 运行时数据根目录，相对路径按项目根解析 |
| `OPS_WIKI_EMBED_MODEL` | 空 | 模型目录；空 = `<DATA_DIR>/models/embedding` |
| `OPS_WIKI_EMBED_REPO` | `Qwen/Qwen3-Embedding-0.6B` | `./run.sh model` 下载的仓库（1024 维） |
| `OPS_WIKI_EMBED_DEVICE` | `cpu` | `cpu` / `gpu`（CUDA 不可用时自动回退 CPU） |
| `OPS_WIKI_EMBED_DTYPE` | `fp32` | `fp32` / `bf16` / `fp16` |
| `OPS_WIKI_EMBED_WARMUP` | `true` | 启动时后台预加载模型；`false` 则首次使用时加载 |

### 可选 / 安全项

| 变量 | 默认 | 说明 |
|---|---|---|
| `OPS_WIKI_COOKIE_SECURE` | 示例文件 `0`，代码默认 `1` | HTTPS 访问设为 `1`；本机 HTTP 用 `0`，否则浏览器不回传 Cookie |
| `OPS_WIKI_ALLOW_REGISTRATION` | `0` | 公开注册，默认关闭 |
| `OPS_WIKI_SETUP_TOKEN` | 空 | 仅公开注册开启且空库首个用户注册时要求的初始化令牌 |
| `OPS_WIKI_TRUST_PROXY` | `1` | 反向代理后信任 `X-Forwarded-*`（`ProxyFix`） |
| `OPS_WIKI_ALLOWED_ORIGINS` | 空 | 额外允许的同源校验 Origin，逗号分隔 |
| `OPS_WIKI_HSTS` | `0` | HTTPS 下设为 `1` 返回 `Strict-Transport-Security` |
| `OPS_WIKI_MAX_UPLOAD_MB` | `64` | 请求体上限（MB） |
| `OPS_WIKI_SESSION_HOURS` | `12` | 会话有效期（小时） |
| `OPS_WIKI_MIN_PASSWORD_LENGTH` | `12` | 新密码最小长度 |
| `OPS_WIKI_AI_REASONING_EFFORT` | `high` | AI 思考级别（low / medium / high）；留空则不传该参数 |
| `OPS_WIKI_AI_CONTEXT_WINDOW` | `1000000` | 模型上下文窗口（tokens）；约束输入估算与 max_tokens 上限 |
| `OPS_WIKI_AI_MAX_TOKENS` | `131072` | 最大输出 token（max_tokens），仅管理员配置，不暴露在界面 |
| `OPS_WIKI_MAIL_SERVER` / `_PORT` / `_USERNAME` / `_PASSWORD` / `_SENDER` | 空 / 587 | 分享邮件 SMTP；未配置时降级写日志 |
| `LOG_DIR` | `./.run/logs` | 日志与 PID 目录 |
| `PYTHON_BIN` / `CONDA_ENV` / `CONDA_BASE` | 自动探测 | 指定解释器或 conda 环境（`CONDA_ENV` 默认 `wiki`） |

---

## 使用说明

### 账号与用户管理

- 空库首次启动自动创建引导管理员 `admin / 123456`（`email=''` 哨兵，强制改密），页面首次打开提示账密，管理员首次登录后提示消失。
- 初始密码账号（引导管理员、管理员新建、被重置密码）的**后端写拦截**：除改密 / 登出 / 重新登录外所有非 GET 请求返回 403。
- 管理员面板：用户列表（角色 / 状态 / 最后登录 / 是否仍用初始密码 / 是否有 API Key）、新建、编辑昵称与邮箱、指派 / 收回管理员、重置密码、审批、停用。
- 邮箱即登录名，大小写不敏感且唯一；绑定后不可解绑，仅管理员可换绑；管理员绑定邮箱后 `admin` 别名失效。
- 角色保护：不能取消自己的管理员；未绑定邮箱的管理员不能取消；不能重置自己密码；不能停用自己。
- 建号统一走 `services/users.py::provision_user()`：密码哈希、RSA 密钥对、初始密码标记、默认只读 API Key 一次完成；启动时为存量用户补齐默认 Key。

### 文档、编辑器与权限

- 树形目录：`document` 目录 + `article` 文章，无限层级；支持长按拖拽、多选批量移动、右键菜单、重命名、自动滚动、手风琴展开。
- **所有者编辑面（Vditor IR）**：本地化 Vditor 3.10.8，懒加载；输入即渲染（标题、列表、任务、引用、代码块、表格、`$...$` / `$$...$$`、```` ```mermaid ````）；回车即新段落 / 列表项；表格单元格原地编辑；工具栏支持撤销/重做、标题、加粗/斜体/删除线、列表、任务、引用、代码、表格、链接、图片上传。
- **只读面（分块渲染）**：非所有者逐块渲染 `marked → KaTeX → DOMPurify → Mermaid`，单块出错只影响该块并显示原始 Markdown；关键词高亮只在只读视图可用。
- **保存**：`Ctrl/⌘+S` 立即保存；停止输入 1 分钟自动保存；标题栏直接改标题并同步侧栏；保存先提交当前编辑块。
- **阅读位置**：按用户 + 文章记录滚动高度（`reading_position` 表）；切换文章先保存当前文章，加载完成后恢复目标文章位置，没有记录时回到顶部；手动滚动会取消挂起的恢复。
- **密码锁定**（仅文章）：每次打开都需要密码，密码只存哈希；本次解锁不跨请求保留；锁定文章不进入语义索引，API 不可读。
- **文档保护**（`node.api_hidden`，最高保密）：右键菜单仅所有者可见；开启后节点与整棵子树仅所有者可在 Web 界面查看，对 API 隐藏 / 403 / 标题与语义检索排除 / 索引事件排除，API 图片读取禁用；禁止分享 / 批量授权 / 转让，开启保护或移入受保护子树时自动收回历史授权。
- **分享 / 批量授权 / 转让**：分享需对方已有 RSA 公钥（建号即生成）；批量授权支持递归子节点；转让对密文用新所有者公钥重加密；分享可发邮件通知（SMTP 未配置降级日志）；受保护子树一律拒绝（403）。
- **图片**：粘贴 / 拖拽 / 工具栏统一走 `/api/images/upload`；魔数识别、单张 ≤20MB、`secrets` 随机命名；`/images/<file>` 需登录，SVG 直访附带 CSP sandbox。

### AI 助手（可选）

- **AI 设置**：账号菜单 → AI 设置，按账号（租户）保存 `url`（OpenAI 兼容接口地址，如 `https://api.openai.com/v1`）、`apikey`、`model`。API Key 用账号 RSA 公钥加密存储且不回显明文；URL 仅允许 http/https 公网地址（禁止内网 / 本机）；`max_tokens`（`OPS_WIKI_AI_MAX_TOKENS`，默认 131072）、思考级别（`OPS_WIKI_AI_REASONING_EFFORT`，默认 `high`）与上下文窗口（`OPS_WIKI_AI_CONTEXT_WINDOW`，默认 1M）由管理员在 `.env` 配置，不在界面暴露。
- **全文润色**：配置完成后富文本模式的 Vditor 工具栏右侧显示「全文润色」图标（外层工具栏整行隐藏，锁定与保存提示也在同一工具栏内）；点击后编辑区分屏（左原文 / 右润色结果），右侧流式逐块生成，每个段落块与原文对应块以虚线连接，块右下「取消 / 应用」；左右窗格滚动按比例同步；点击「应用」替换原文对应块并自动保存，取消移除块与虚线。
- **全文校验**：LLM 拆解检索词 → 后端 Bing 网页搜索 → LLM 基于搜索结果流式修订；文中标注按首次引用重排的 `[E1]`、`[E2]`… 引用编码，文末证据清单块可应用 / 取消；交互同全文润色。
- **选中文字 AI 润色**：在编辑区选中文字后右键「AI 润色」，结果以带阴影的云朵浮动气泡流式显示在**选区上方约两行文本高度处**（上方不足才回退下方），用虚线和箭头指向选区并以虚线框标出修改区域；气泡随内容增长、不遮挡选区且限制在编辑器可视区域内（topbar / Vditor toolbar 以下），随滚动跟随；「应用」替换选区并自动保存，取消 / Esc / 外部点击关闭。
- AI 接口仅 Web 会话可用（API Key 一律 403）；仅文章所有者、未锁定文章可用；动作限流 10 次/分钟；AI 返回内容渲染前经 DOMPurify 消毒（缺失 fail closed）；全部 AI 动作支持 SSE 流式输出（`stream: true`）。

### 文件导入与外链图片

- 支持 `.md` / `.markdown` / `.txt` / 常见源码文件 / `.docx` / `.doc` / `.xlsx` / `.xlsm`。
- Word：标题样式转 Markdown 标题，内嵌与链接图片落盘并保留原始位置，超链接转 Markdown；`.doc` 经 LibreOffice headless 转 `.docx`（未安装时返回明确错误，`.docx` 不受影响）。
- Excel：多 Sheet 分别转 Markdown 表格。
- Markdown / Word 外链图片在导入时下载本地化：单张 ≤20MB、单篇 120 秒预算、并发 6、仅 http/https、拒绝内网 / 回环 / 链路本地地址（SSRF 防护）、失败保留原外链。
- 账号菜单「修复图片」：后台任务扫描当前用户拥有且未锁定的文章，解密 → 下载改写 → 重新加密并按需重建向量；前端轮询进度，可重复执行。

### 语义检索

- 侧栏「语义」模式：自然语言查询，按余弦相似度返回节点标题、命中片段、距离与相似度分数，按权限过滤并排除锁定文章；受保护子树仅所有者可见，API Key 一律排除。
- 索引：`sqlite-vec` 与业务数据同库；标题前缀 + 空行段落分块（目标 450 token、15% 重叠、上限 512）；1024 维归一化向量。
- 增量：内容指纹（标题 + 明文 SHA-256）；保存 / 新建 / 改名 / 导入后后台线程异步重建（同节点合并任务），前端轮询 `GET /api/nodes/index-events` 显示 toast；删除节点同步清索引。
- 批量 / 重建脚本：

```bash
./run.sh python scripts/build_vectors.py              # 增量
./run.sh python scripts/build_vectors.py --rebuild    # 清空全量重建
./run.sh python scripts/build_vectors.py --node-id 10 --force
./run.sh python scripts/build_vectors.py --prune      # 清理已删除节点残留
```

### 只读 API Key 与机器对接

- 每个账号建号即预置 `default` Key（含管理员）；库中只存 sha256 哈希与前缀，明文仅在创建（`manage_api_key.py create`）或 Web 端轮换时显示一次。
- 请求头：`X-API-Key: owk_...` 或 `Authorization: Bearer owk_...`。
- **全局只读**：携带 Key 的 `POST / PUT / DELETE / PATCH` 一律 403；只读守卫位于 `core/app.py::before_request`，不依赖路由。
- 权限等价于所属用户：所有者 + 被授权节点；**不可读**：文档保护子树（仅所有者可在界面查看；API 列表隐藏、详情 403、标题/语义检索与索引事件排除、图片读取 403）、锁定文章（详情 403、检索排除）。
- Web 端「账号」弹窗查看前缀、重新生成并一次性复制（限流 5 次/小时）；任何接口不返回他人 Key。
- 内置「API 使用说明」（账号菜单 → API 使用说明）：6 个 Tab（快速开始 / 文档树 / 节点详情 / 标题搜索 / 语义检索 / 辅助接口），含参数、字段、状态码与 curl / Python / Java 示例；唯一数据源 `web/static/api-docs.json`。

```bash
KEY="owk_xxx"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/auth/me"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes?flat=true"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/search?q=部署"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/semantic-search?q=部署&limit=5"
```

### 国际化

- 默认英文；登录页与顶栏有「中 | EN」胶囊，选择存 `localStorage` + cookie `ops-wiki-lang`。
- 前端静态文案用 `data-i18n*` / `I18n.t()`；后端以中文原文为 msgid，在自定义 JSON Provider 出口按语言翻译 `error` / `message`，分享邮件走 `t()` 模板。
- 校验收口：`./run.sh python scripts/check_i18n.py`（检查 JS 残留中文、HTML key、en/zh 对齐、后端文案覆盖、模板字符串误用）。

### CLI 脚本

```bash
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com   # 未绑邮箱管理员用 --email admin

./run.sh python scripts/manage_api_key.py create --user user@example.com --name ai-coach [--days 365]
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>

./run.sh python scripts/check_i18n.py
./run.sh python scripts/build_vectors.py --rebuild
./run.sh python scripts/download_model.py
./run.sh python scripts/init_security_env.py --force          # 轮换 SECRET_KEY
```

---

## 最新代码结构

### 目录总览

```text
ops-wiki/
├── run.sh                          # 一键初始化 / 启动 / 停止 / 状态 / 模型 / 项目解释器
├── wsgi.py                         # WSGI 入口（gunicorn wsgi:app）
├── .env.example                    # 唯一用户配置模板（首次自动复制为 .env）
├── requirements.txt                # Linux / Windows 依赖（含 CPU PyTorch，--extra-index-url）
├── requirements-mac-arm.txt        # macOS Apple Silicon 依赖
├── README.md / README.en.md
├── AGENTS.md                       # 开发 / AI 入口：阅读顺序、工作流、红线速查
├── LICENSE
├── docs/                           # 项目宪法 / 架构说明 / ADR
├── specs/                          # 特性规格（NNN-slug: spec / plan / tasks）
├── templates/                      # spec / plan / tasks / ADR 模板
├── pytest.ini                      # pytest 配置（testpaths=tests / pythonpath=src）
├── tests/                          # pytest 自动化测试（隔离临时数据目录）
├── scripts/
│   ├── init_security_env.py        # 生成 / 补齐 .env（SECRET_KEY）；仅标准库
│   ├── download_model.py           # 下载 embedding 模型到配置目录并校验 1024 维
│   ├── build_vectors.py            # 全量 / 增量 / 单节点重建向量索引
│   ├── manage_users.py             # 用户列表 / 创建 / 重置密码 CLI
│   ├── manage_api_key.py           # API Key 创建 / 列表 / 吊销 CLI
│   ├── check_i18n.py               # 中英翻译一致性检查
│   ├── check_docs.py               # 文档体系 / 链接 / ADR / 模板 / 观察 CSV / 占位 Key 检查
│   └── verify.sh                   # 统一验证入口（文档 + i18n + pytest + 语法 + 仓库卫生 + 本地字体）
├── src/ops_wiki/
│   ├── __init__.py
│   ├── core/
│   │   ├── app.py                  # create_app：CSP、路由、鉴权/守卫、扩展、建表迁移与引导
│   │   ├── config.py               # .env 读取、路径解析、全部 Config 默认值
│   │   └── extensions.py           # SQLAlchemy(db)、Flask-Login(login_manager) 实例
│   ├── models/
│   │   ├── __init__.py             # 导出 User / Node / NodePermission / ApiKey / AiProviderConfig
│   │   └── models.py               # 业务表 SQLAlchemy 模型（含 AI 供应商配置）
│   ├── routes/
│   │   ├── auth.py                 # /api/auth：登录、注册、改密、资料、API Key 自助
│   │   ├── admin.py                # /api/admin：用户管理
│   │   ├── ai.py                   # /api/ai：AI 配置、润色、校验、选中文字润色
│   │   └── views.py                # /api：节点、检索、导入、分享、转让、图片、外链任务
│   └── services/
│       ├── ai_provider.py          # 用户 AI 配置加密存取、OpenAI SDK 调用、引用重排
│       ├── web_search.py           # Bing 网页搜索（超时 / 大小 / 公网校验 / 解析）
│       ├── api_key.py              # Key 生成 / 提取 / 校验、默认 Key 预置与轮换
│       ├── crypto.py               # RSA-2048 密钥对 + AES-256-GCM / RSA-OAEP 混合加密
│       ├── users.py                # 统一建号 provision_user、DEFAULT_PASSWORD、邮箱校验
│       ├── security.py             # 滑动窗口限流、客户端 IP、同源校验、密码强度
│       ├── decorators.py           # @admin_required
│       ├── email_utils.py          # SMTP 通知（未配置降级日志）
│       ├── i18n.py                 # 中文 msgid → 英文映射、参数模板、JSON Provider
│       ├── embedding.py            # 本地 Transformer embedding：懒加载单例、BGE/Qwen 池化与指令
│       ├── chunker.py              # 标题前缀 + 段落重叠分块
│       ├── vector_store.py         # sqlite-vec 建表、序列化、KNN 检索（Web / API 两套 SQL）
│       ├── indexer.py              # 单篇文章索引：解密 → 分块 → 编码 → 写库
│       ├── index_queue.py          # 保存后的异步重建：后台线程、去重队列、轮询事件
│       ├── remote_images.py        # 外链图片下载 / SSRF 防护 / Markdown 改写
│       └── image_jobs.py           # 全库外链图片本地化后台任务与状态
└── web/
    ├── templates/index.html        # 单页应用壳：登录、树、编辑区、各类弹窗、脚本加载
    └── static/
        ├── api-docs.json           # 内置只读 API 文档唯一数据源（中英双语，6 个 group）
        ├── css/style.css           # Ink & Paper 设计令牌与全部样式
        ├── js/
        │   ├── i18n.js             # 中英字典、apply()、语言切换与订阅通知
        │   ├── auth.js             # 登录/注册、引导提示、强制改密、资料、API Key、账号下拉
        │   ├── editor.js           # 块模型、Vditor IR 编辑面、只读渲染、锁定、保存/自动保存、AI 编辑接口
        │   ├── ai.js               # AI 设置、分屏润色 / 校验、虚线映射、选区云朵气泡
        │   ├── tree.js             # 树渲染、手风琴、右键菜单、拖拽/批量移动、搜索、导入辅助
        │   ├── semantic.js         # 语义模式切换、DOMP 安全渲染、索引事件轮询 toast
        │   ├── images.js           # 「修复图片」后台任务触发与进度恢复
        │   ├── api_docs.js         # API 文档 Tab 渲染与示例生成（不写死文案）
        │   ├── app.js              # App 主控（Ctrl+S、弹窗）+ AdminPanel 用户管理
        │   └── marked.min.js       # 本地化 Markdown 解析器（vendor）
        └── vendor/                 # 本地化依赖，离线可用、不走 CDN
            ├── vditor/dist/        # Vditor 3.10.8（裁剪未用懒模块；CSP 哈希白名单 3 个文件）
            ├── mermaid.min.js      # Mermaid 图表
            ├── katex.min.js / katex.min.css
            ├── purify.min.js       # DOMPurify
            └── fonts/              # KaTeX 字体 + 思源宋体 Noto Serif SC（Regular/Bold woff2 + OFL）
```

### 启动链路（`run.sh` → `core/app.py`）

1. `run.sh` 加载 `.env` → 调 `scripts/init_security_env.py` 补齐/生成密钥 → 解析解释器（`PYTHON_BIN` > conda `wiki` > `.venv`）并安装依赖（缺失时）。
2. 以 `gunicorn -w 1 -k gthread --threads 8 wsgi:app` 启动（单 worker 共享常驻 embedding 与内存事件）；`wait_for_app` 轮询 `/api/health`。
3. `wsgi.py` 配置日志后调用 `create_app()`：
   - 加载 `Config`，按需套 `ProxyFix`（`OPS_WIKI_TRUST_PROXY`）
   - 注册 `/api/health`、`/robots.txt`、413 处理、`I18nJSONProvider`、受登录保护的 `/images/<filename>`（SVG 加 sandbox CSP）
   - 初始化 `db` / `login_manager`，挂 `user_loader` 与 API Key 的 `request_loader`
   - 注册三个蓝图：`auth_bp(/api/auth)`、`views_bp(/api)`、`admin_bp(/api/admin)`
   - 应用上下文：`db.create_all()` → `_migrate_schema()` → `_bootstrap_admin()` → `_init_vector_schema()`（全部幂等）
   - `EMBED_WARMUP=true` 时后台线程预加载模型；模型未就绪则记录日志并跳过
4. 每个 SQLite 连接注册事件：`PRAGMA foreign_keys=ON` 并加载 `sqlite-vec` 扩展。

### 请求安全链路（`before_request` / `after_request`）

按顺序执行的全局守卫：

1. `_enforce_api_key_read_only`：强制解析身份；若 `g.auth_via_api_key` 为真且方法非 GET/HEAD/OPTIONS → 403。
2. `_enforce_initial_password_change`：`must_change_password` 会话仅放行 `auth.change_password` / `auth.logout` / `auth.login`，其余写请求 403。
3. `_enforce_same_origin`：非安全方法校验 `Origin` / `Referer` 同源（允许 `OPS_WIKI_ALLOWED_ORIGINS`；无头的非浏览器客户端放行，由登录 / Key 鉴权）。
4. `_add_security_headers`：CSP（`script-src 'self'` + Vditor 3 个哈希）、`nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`；可选 HSTS；`/`、`/api/*`、`/images/*` 禁缓存。

### 数据库结构

业务表（`models/models.py`）：

| 表 | 主要字段 | 说明 |
|---|---|---|
| `user` | `id`, `email`(unique), `password_hash`, `nickname`, `is_active`, `is_admin`, `must_change_password`, `last_login_at`, `rsa_public_key`, `rsa_private_key`, `created_at` | 引导管理员是唯一允许 `email=''` 的账号 |
| `node` | `id`, `parent_id`(FK self), `title`, `content`, `type`(`document`/`article`), `owner_id`, `encrypted_key`, `is_locked`, `lock_password_hash`, `api_hidden`, `sort_order`, `created_at`, `updated_at` | 同级 `(parent_id,title)` 唯一；article 内容为混合加密密文 |
| `node_permission` | `id`, `node_id`, `grantor_id`, `grantee_id`, `is_active`, `created_at` | 授权 / 回收记录，`(node_id,grantee_id)` 唯一 |
| `reading_position` | `id`, `user_id`, `node_id`, `scroll_top`, `updated_at` | 每用户每篇文章的阅读滚动高度，`(user_id,node_id)` 唯一 |
| `api_key` | `id`, `user_id`, `name`, `key_hash`(sha256), `key_prefix`, `is_active`, `created_at`, `last_used_at`, `expires_at` | 只存哈希与前缀；`last_used_at` 最多每 60 秒刷新一次 |

向量表（`services/vector_store.py`，与业务表同库）：

| 表 | 说明 |
|---|---|
| `node_chunk` | 分块元数据（`node_id`, `chunk_index`, `title`, `text`, `token_count`） |
| `vec_node_chunk` | `vec0` 虚拟表，1024 维 float 向量，`rowid = node_chunk.id` |
| `vec_index_state` | 每节点内容指纹 `source_hash`、块数、模型标识 |
| `vec_meta` | 索引元信息：模型、维度、构建时间 |

旧库迁移由 `app.py::_migrate_schema()` 逐列补齐（`node.is_locked` / `lock_password_hash` / `api_hidden`、`user.must_change_password` / `last_login_at`）。

### 后端路由总览

认证 `/api/auth`（`routes/auth.py`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/config` | 登录页配置（注册开关；仅首次引导管理员状态下返回 bootstrap 提示） |
| POST | `/register` | 公开注册（默认 403；空库需 setup token） |
| POST | `/login` | 邮箱或 `admin` 别名 + 密码 |
| POST | `/logout` | 清会话与 Cookie |
| GET | `/me` | 当前用户信息 |
| POST | `/change-password` | 校验旧密码、密码策略与限流，清除 `must_change_password` |
| PUT | `/profile` | 修改自己的昵称 |
| GET | `/api-key` | 查看自己的默认 Key 元信息（不返回明文） |
| POST | `/api-key/regenerate` | 轮换默认 Key，明文仅本次返回（5 次/小时） |

文档 `/api`（`routes/views.py`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| POST | `/nodes` | 创建节点（仅自己的父节点下） |
| GET | `/nodes` | 树或 `?flat=true` 扁平列表（补全授权祖先链；API 过滤保护子树） |
| GET / PUT / DELETE | `/nodes/<id>` | 详情（含 `read_position`；锁定文章不返明文）/ 更新（内容加密、锁定、文档保护）/ 删除（含他人子节点拒绝，直接子节点上移） |
| PUT | `/nodes/<id>/read-position` | 保存当前会话用户的阅读滚动高度（API Key 只读守卫拦截） |
| POST | `/nodes/<id>/unlock` | 校验锁定密码，仅本次响应返回明文（限流 10/10min） |
| PUT | `/nodes/<id>/move` | 单节点移动（防循环、仅自己父节点） |
| POST | `/nodes/batch-move` | 多选批量移动（去重祖先、预检同名、防循环） |
| PUT | `/nodes/<id>/rename` | 重命名并触发异步重建 |
| GET | `/nodes/search` | 标题搜索（API 排除保护子树与锁定文章） |
| GET | `/nodes/semantic-search` | 语义检索（限流 30/min；结果按权限过滤） |
| GET | `/nodes/index-events` | 前端轮询向量重建事件（`?after=<seq>`） |
| POST | `/nodes/<id>/share` | 分享给活跃用户 + 邮件通知（受保护子树 403） |
| DELETE | `/nodes/<id>/share/<grantee_id>` | 取消分享 |
| POST | `/nodes/batch-authorize` | 批量授权 / 撤销（支持 recursive；受保护子树授权 403） |
| POST | `/nodes/<id>/transfer` | 转让所有权（密文重加密；支持 recursive；含受保护节点 403） |
| POST | `/nodes/import/batch` | JSON 批量导入 |
| POST | `/nodes/import/file` | 通用文件导入（按扩展名分流） |
| POST | `/nodes/<parent_id>/import` | Markdown / 文本导入 |
| POST | `/nodes/<parent_id>/import-word` | Word 导入（.docx 直解，.doc 走 LibreOffice） |
| POST | `/nodes/<parent_id>/import-excel` | Excel 导入（多 Sheet → 表格） |
| POST | `/images/upload` | 图片上传（魔数识别、随机文件名） |
| POST | `/images/localize-external` | 启动全库外链图片本地化后台任务 |
| GET | `/images/localize-external/status` | 查询任务进度 |
| GET | `/users` | 可分享的活跃用户（排除自己） |

管理 `/api/admin`（`routes/admin.py`，均需 `@admin_required`）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/users` | 用户列表（不含密码 / Key 材料，只给 `has_api_key`） |
| POST | `/users` | 新建用户（邮箱必填唯一、初始密码、强制改密、预置 Key） |
| PUT | `/users/<id>` | 改昵称 / 邮箱 / 管理员角色（邮箱不可清空，角色保护） |
| POST | `/users/<id>/reset-password` | 重置为初始密码（不能重置自己） |
| POST | `/users/<id>/approve` | 审批激活 |
| POST | `/users/<id>/deactivate` | 停用（不能停自己，Session 与 Key 立即失效） |

AI `/api/ai`（`routes/ai.py`，仅 Web 会话；API Key 一律 403）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/config` | 查看本人 AI 配置元信息（不返回 API Key 明文） |
| PUT | `/config` | 保存 `url / apikey(留空保留) / model`（max_tokens 由 `.env` 配置） |
| POST | `/polish` | 全文润色（分块返回原文 / 修订映射） |
| POST | `/verify` | 全文校验（联网搜索 + `[E#]` 引用编码 + 证据清单） |
| POST | `/polish-selection` | 选中文字润色 |

其他（`core/app.py`、`routes/views.py`）：`GET /api/health`、`GET /robots.txt`、`GET /`（SPA）、`GET /images/<filename>`（需登录）、`/static/...`（Flask 静态目录）。

### 前端模块（`web/static/js/`）

- `i18n.js`：中英字典（en/zh 各 327 key）、`apply()`、语言切换与订阅；初始化时扫描 `data-i18n*` 属性。
- `auth.js`：`Auth` 模块——登录 / 注册（复用弹窗，支持 `admin-create` 模式）、bootstrap 提示、强制改密、个人资料、API Key 展示与轮换、账号下拉、语言切换重渲染。
- `editor.js`：`WikiEditor`——块模型（按空行切块）、Markdown 渲染管线（marked + KaTeX 扩展 + DOMPurify + Mermaid）、所有者 Vditor IR 懒加载挂载、只读逐块渲染、表格单元格编辑、粘贴、标题、锁定、图片上传 hook、高亮、自动保存（60s）、状态指示与 AI 编辑接口。
- `ai.js`：`AI`——AI 设置弹窗、全文润色 / 校验分屏（原文 / 结果块、SVG 虚线映射、逐块应用 / 取消）、选中文字右键云朵气泡（随滚动跟随选区）。
- `tree.js`：`Tree`——树渲染与手风琴、右键菜单、拖拽与多选批量移动、越界自动滚动、搜索、文档保护开关、批量导入辅助。
- `semantic.js`：`SemanticSearch`——侧栏模式切换、安全的 DOM 渲染、语义查询、索引完成事件轮询 toast。
- `images.js`：`ImageFix`——触发「修复图片」后台任务、进度轮询与页面刷新后恢复。
- `api_docs.js`：`ApiDocs`——从 `/static/api-docs.json` 取数渲染 Tab、参数表、代码样例与复制。
- `app.js`：`App` 主控（Ctrl+S、弹窗事件）与 `AdminPanel` 用户管理界面。
- `marked.min.js`：本地化 Markdown 解析器。

---

## 工程亮点

### 1. 加密与权限模型

- `services/crypto.py`：AES-256-GCM 随机密钥加密内容，RSA-2048 OAEP-SHA256 包裹 AES 密钥；article 自动加密，document 明文；分享 / 转让重新包裹密钥。
- 锁定文章：密码只存 werkzeug 哈希；每次打开需解锁（不跨请求保留）；索引器跳过锁定文章，API 详情 403、检索排除。
- 文档保护：`services/protection.py` 沿完整祖先链判断；受保护子树仅所有者可在 Web 界面访问，API 列表 / 详情 / 标题与语义检索 / 索引事件 / 图片全部隔离；开启保护或移入受保护子树会收回授权，且禁止分享 / 批量授权 / 转让。
- 数据权限：创建 / 移动 / 批量导入 / 转让 / 删除校验所有者；删除含他人子节点拒绝；授权节点补全祖先链展示。

### 2. 安全基线

- 只读 API Key：`before_request` 全局守卫 + `services/api_key.py` 只存 sha256 哈希；校验不泄露信息。
- 账号生命周期：统一 `provision_user()`；初始密码后端写拦截；登录失败 IP / 账号双限流 + dummy scrypt；停用即时失效。
- 请求防护：同源 Origin / Referer 校验；CSP + 安全响应头；上传大小 / 魔数校验；请求体 64MB；SVG 直访 sandbox CSP。
- 内容安全：阅读路径 DOMPurify（缺失 fail closed）；Mermaid `antiscript` + SVG 再过 DOMPurify；外链图片 SSRF 防护（DNS 解析全公网地址、逐跳重定向校验、大小 / 时间预算）。
- 密钥管理：`SECRET_KEY` 仅来自 `.env` / 环境变量；`.env` 权限 600 且被 `.gitignore` 排除；无源码兜底密钥。

### 3. 编辑器双管线

- 编辑面（所有者）：本地化 Vditor 3.10.8 IR（`web/static/vendor/vditor`，无 CDN），懒加载；`getValue()` 为唯一内容源，600ms 防抖同步到隐藏的 `#markdown-editor`；`after` 回调前只缓存待灌入内容。
- 只读面（非所有者）：逐块 `marked → KaTeX → DOMPurify → Mermaid`，单块异常只降级 `.block-error`，绝不整页重渲染。
- CSP 只对 `icons/ant.js`、`i18n/zh_CN.js`、`i18n/en_US.js` 放行 sha256，不使用 `unsafe-inline` / `eval`；升级 Vditor 必须重算（见下方）。
- 图片上传返回值严格为 `{msg, code:0, data:{errFiles, succMap}}`；粘贴文本 Markdown 走切块渲染，`Ctrl/⌘+Shift+V` 保留源码。

### 4. 本地语义检索与异步索引

- `services/embedding.py`：模型进程内懒加载单例；按 `config.json.model_type` 区分 BERT 系（BGE：右填充 + `[CLS]` 池化 + 中文指令）与 Qwen 系（左填充 + last-token 池化 + 英文指令）；支持 CPU / CUDA 与 fp32 / bf16 / fp16。
- `services/chunker.py`：每块以文章标题开头，段落贪心累积，15% 重叠，超长硬切。
- `services/vector_store.py`：两套静态 SQL（Web 版仅排除锁定；API 版额外排除 `api_hidden`），候选池 `max(limit*40, 200)`，每节点保留最近一块。
- `services/index_queue.py`：后台 daemon 线程 + 去重队列 + 进程内事件 deque（maxlen 500）；`index-events` 轮询驱动前端 toast；gunicorn 固定单 worker 共享状态。
- 模型缺失 / 依赖缺失时优雅降级：`embedding_available()` 检查后索引返回 `skipped`，检索返回 503，不产生错误栈噪音。

### 5. 账号闭环与内置 API 文档

- `provision_user()` 单一路径建号（密码哈希、RSA 密钥、初始密码标记、默认 Key）；引导管理员空邮箱哨兵与 `admin` 别名。
- 默认 Key 不落明文；`GET /api/auth/api-key` 只返回元信息；管理端只返回 `has_api_key`；轮换限流且旧 Key 立即失效。
- API 文档由 `api-docs.json` 驱动，`api_docs.js` 只渲染；文档与端点同步维护；示例 Key 始终为占位值。

### 6. 导入、外链本地化与前端体验

- Word 解析（`python-docx`）保留段落 / 图片 / 链接顺序；`.doc` 自动探测 `soffice` / `libreoffice` / macOS 默认路径；Excel（`openpyxl`）多 Sheet 转表格。
- 外链图片：代码围栏与行内代码掩码处理；引用式图片定义按需改写；并发下载 + 超时预算；后台全库任务（`image_jobs.py`）按用户隔离并逐个节点提交。
- 前端零框架 / 零构建；Ink & Paper 设计令牌集中在 `style.css`；顶栏仅语言胶囊 + 账号下拉；所有交互文案走 i18n；`app.js` / `tree.js` 等模块均为 IIFE 命名空间。
- 运行时可移植：配置、数据、日志、密钥全部外置；`run.sh` 自动生成环境与依赖；SQLite WAL 支持并发读，单进程模型适配个人 / 小团队部署。

---

## 运维与升级

### 备份

备份 `.env`、`OPS_WIKI_DATA_DIR` 指向的数据（含 `db/wiki.sqlite`、WAL 伴生文件与 `imgs/`）以及 `OPS_WIKI_EMBED_MODEL` 指向的模型目录（如已下载）。数据库包含 RSA 私钥与密文内容，限制访问权限；停止服务后复制最稳妥，或使用 SQLite 在线备份。

### 重置管理员密码

```bash
./run.sh python scripts/manage_users.py passwd --email admin   # 未绑定邮箱时
```

重置后下次登录仍需强制改密。

### 升级 Vditor 后更新 CSP 哈希

```bash
cd web/static/vendor/vditor/dist/js
for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
  printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
done
```

将输出替换到 `src/ops_wiki/core/app.py::_APP_CSP` 的 `script-src`（只放行这三个文件，禁止 `unsafe-inline` / `eval`）。

### 公网访问建议

默认监听 `127.0.0.1`，适合本机使用。对外提供访问时：

1. 优先使用 HTTPS 反向代理（Nginx / Caddy）或 VPN / 内网组网（Tailscale / WireGuard）。
2. `.env` 设置 `OPS_WIKI_COOKIE_SECURE=1`，保持 `OPS_WIKI_ALLOW_REGISTRATION=0`。
3. 使用长且唯一的密码；按需设置 `OPS_WIKI_HSTS=1`、`OPS_WIKI_ALLOWED_ORIGINS`。
4. 反向代理后保持 `OPS_WIKI_TRUST_PROXY=1`，并确保只有可信代理能访问应用端口。

## 文档与协作

项目采用 Spec-Driven 的约束体系，代码之外的关键规则都有唯一归属：

| 文档 | 内容 |
|---|---|
| `AGENTS.md` | 开发 / AI 入口：阅读顺序、工作流、命令与红线速查 |
| `docs/constitution.md` | 项目宪法：不可变边界、安全 / 权限 / 账号 / 编辑器 / 设计 / API 文档基线、回归矩阵与红线 |
| `docs/architecture.md` | 现行架构：模块职责、数据模型、鉴权授权、编辑器管线、语义检索、导入与运维 |
| `docs/adr/` | 重大架构决策记录（只读 API Key、加密与文档保护、双编辑器管线等） |
| `specs/` | 特性规格：`spec.md` / `plan.md` / `tasks.md`（模板见 `templates/`） |
| `templates/` | spec / plan / tasks / ADR 模板 |
| `docs/observations.csv` | 脱敏问题观察记录与规则晋升依据（按 `fingerprint` 归并，状态 `promoted` / `closed` 不删除） |
| `.codebuddy/rules/` | 模块专用规则（只放局部约定，引用宪法正文） |

验证门禁：

```bash
./scripts/verify.sh                    # 文档 + i18n + pytest + 语法 + 仓库卫生 + 本地字体检查
./run.sh python -m pytest              # 自动化测试（隔离临时数据目录）
./run.sh python scripts/check_docs.py  # 文档体系 / 链接 / ADR / 模板 / 占位 Key
```

## 许可

MIT License，详见 [LICENSE](LICENSE)。
