# Ops Wiki

[English](README.en.md) | 中文

一个基于 Flask + SQLite 的轻量级个人 / 团队知识库：树形文档、Markdown 富文本编辑、文章级加密、分享与密码锁定、本地语义检索，以及面向机器调用方的**只读 API Key**。

- **零外部服务**：数据库、向量索引、图片、会话都在本地，不需要 Redis / PostgreSQL / 向量数据库
- **一键启动**：首次执行 `./run.sh start` 会自动生成配置、准备 Python 环境并启动服务
- **配置只有一个地方**：项目根目录 `.env`（首次自动从 `.env.example` 生成）
- **编辑与阅读双管线**：所有者用本地化 Vditor IR 富文本编辑；只读视图逐块渲染、坏块隔离
- **安全默认**：文章 AES-256-GCM + RSA-2048 混合加密；API Key 全局只读；登录限流 / CSRF / CSP / DOMPurify / SSRF 防护
- **中英双语**：界面、后端提示、分享邮件、API 文档均可切换中 / 英

---

## 快速开始

### 环境要求

- Linux / macOS（Windows 建议 WSL2）
- Python 3.10–3.12（推荐 3.12；conda 或 `python3 -m venv` 均可）
- 可选：conda（有则自动创建 `wiki` 环境；没有则自动创建项目内 `.venv`）
- 可选：LibreOffice（仅旧版 `.doc` 导入需要）
- 可选：语义检索模型（约 1.2GB，未安装时其余功能照常使用）

### 一键启动

```bash
git clone <repo-url> ops-wiki
cd ops-wiki
./run.sh start
```

首次执行会自动完成：

1. 从 `.env.example` 生成 `.env`，并写入随机 `OPS_WIKI_SECRET_KEY`（权限 600，已忽略 Git）
2. 检测可用的 conda `wiki` 环境或项目内 `.venv`；不存在则自动创建并安装依赖（CPU 版 PyTorch，首次可能需要几分钟）
3. 启动 gunicorn（单 worker + 8 线程），监听 `.env` 中的 `OPS_WIKI_HOST:OPS_WIKI_PORT`（默认 `127.0.0.1:5100`）
4. 自动建表、创建引导管理员、预置只读 API Key

打开 <http://127.0.0.1:5100>，首次登录账号为：

| 账号 | 密码 |
|---|---|
| `admin` | `123456` |

首次登录会被**强制修改密码**（≥12 位，且不能等于初始密码 / 当前密码 / 账号）。在「用户管理」中给自己绑定邮箱后，`admin` 别名会自动失效，改用邮箱登录。

> 管理脚本统一用项目解释器执行，例如 `./run.sh python scripts/manage_users.py list`，不必手动激活 conda / venv。

### 启用语义检索（推荐）

```bash
./run.sh model
```

脚本会把 `.env` 中 `OPS_WIKI_EMBED_REPO` 指定的模型（默认 `Qwen/Qwen3-Embedding-0.6B`，1024 维）下载到 `<DATA_DIR>/models/embedding`。模型就绪后语义检索自动生效（首次查询懒加载；也可以 `./run.sh restart`）。

网络访问 Hugging Face 受限时可指定镜像：

```bash
./run.sh model --mirror https://hf-mirror.com
# 或：
HF_ENDPOINT=https://hf-mirror.com ./run.sh model
# 换用其他 1024 维模型：
./run.sh model --repo BAAI/bge-large-zh-v1.5
```

未安装模型时应用可以正常启动和编辑：语义检索接口返回 503，保存后的向量重建会安静跳过，不会影响其它功能。

### 日常运维命令

| 命令 | 作用 |
|---|---|
| `./run.sh start` | 启动（首次自动初始化 `.env` 与运行环境） |
| `./run.sh stop` | 停止服务 |
| `./run.sh restart` | 重启 |
| `./run.sh status` | 查看进程、端口、配置、数据目录与日志路径 |
| `./run.sh setup` | 只做初始化（`.env` + 依赖环境），不启动 |
| `./run.sh model [参数]` | 下载 / 检查 embedding 模型 |
| `./run.sh python <脚本> [参数]` | 使用项目解释器执行脚本 |

日志与 PID 默认在 `./.run/logs/`（可在 `.env` 用 `LOG_DIR` 覆盖）。

---

## 配置：只改根目录 `.env`

所有可调项都在项目根目录的 `.env` 中；代码里不再有需要修改的个人路径。首次 `./run.sh start` 或 `./run.sh setup` 会自动从 `.env.example` 复制并生成密钥，也可手动：

```bash
cp .env.example .env
```

### 常用配置（通常只需要改这几项）

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OPS_WIKI_SECRET_KEY` | 自动生成 | 会话签名密钥；**必须保密**，留空时首次启动自动生成并写回 |
| `OPS_WIKI_HOST` | `127.0.0.1` | 监听地址；局域网 / 公网访问可改 `0.0.0.0`（务必配合 HTTPS 与强口令） |
| `OPS_WIKI_PORT` | `5100` | 服务端口 |
| `OPS_WIKI_DATA_DIR` | `./data` | 数据根目录：`db/wiki.sqlite`、`imgs/`、`models/embedding/` 都在这里；相对路径按项目根解析 |
| `OPS_WIKI_EMBED_MODEL` | 空 | 模型目录；留空即 `<DATA_DIR>/models/embedding` |
| `OPS_WIKI_EMBED_REPO` | `Qwen/Qwen3-Embedding-0.6B` | `./run.sh model` 下载的仓库；必须是 1024 维模型 |
| `OPS_WIKI_EMBED_DEVICE` | `cpu` | `cpu` 或 `gpu`（CUDA 不可用时自动回退 CPU） |

### 可选配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `OPS_WIKI_COOKIE_SECURE` | `0`（示例文件） | 通过 HTTPS 访问时设为 `1`；本机 HTTP 保持 `0`，否则浏览器不回传会话 Cookie |
| `OPS_WIKI_TOTP_SECRET` | 空 | 空 = 关闭两步验证；填入 base32 密钥即开启（见下方 TOTP 说明） |
| `OPS_WIKI_ALLOW_REGISTRATION` | `0` | 公开注册；默认关闭，新增用户请用管理员面板或 CLI |
| `OPS_WIKI_TRUST_PROXY` | `1` | 部署在反向代理后时信任 `X-Forwarded-*`；直连可设 `0` |
| `OPS_WIKI_HSTS` | `0` | HTTPS 下设为 `1` 可开启 `Strict-Transport-Security` 响应头 |
| `OPS_WIKI_MAIL_SERVER` / `_PORT` / `_USERNAME` / `_PASSWORD` / `_SENDER` | 空 | 分享邮件通知；未配置时降级为写日志 |
| `LOG_DIR` | `./.run/logs` | 日志 / PID 目录 |
| `PYTHON_BIN` / `CONDA_ENV` / `CONDA_BASE` | 自动探测 | 手动指定解释器或 conda 环境（`CONDA_ENV` 默认 `wiki`） |

### 数据目录

默认 `<项目>/data/`（已加入 `.gitignore`）：

```text
data/
├── db/wiki.sqlite        # 业务表 + 向量表（WAL）
├── imgs/                 # 上传 / 导入 / 外链本地化的图片
└── models/embedding/     # 语义检索模型（./run.sh model 下载）
```

备份时同时备份 `data/` 与 `.env`。数据库内含 RSA 私钥与密文内容，需按敏感数据保护。

### 开启 TOTP 两步验证（可选）

```bash
./run.sh python scripts/init_security_env.py --enable-totp --account your@email
```

命令会生成 `OPS_WIKI_TOTP_SECRET` 并写出 `.run/logs/totp-setup.txt`（含 `otpauth://` URI）。先用 Authenticator 导入，再重启服务。**不要在拿不到密钥时远程开启**。关闭时清空 `.env` 中的 `OPS_WIKI_TOTP_SECRET` 并重启。

---

## 使用说明

### 账号与用户管理

- **自动引导**：空库首次启动自动创建管理员 `admin / 123456`（未绑定邮箱），首次打开页面会提示；管理员首次登录后提示消失。
- **强制改密**：初始密码账号（引导管理员、管理员新建用户、被重置密码的用户）登录后必须先改密；后端对其它非 GET 请求直接 403，不能靠脚本绕过。
- **管理员面板**：查看用户（角色 / 状态 / 最后登录 / 是否仍用初始密码 / 是否有 API Key）、新建用户、编辑昵称与邮箱、指派 / 收回管理员、重置密码、审批、停用。
- **邮箱规则**：邮箱即登录名，大小写不敏感且唯一；绑定后不能解绑，只能由管理员换绑；管理员绑定邮箱后 `admin` 别名失效。
- **角色规则**：不能取消自己的管理员、不能取消未绑定邮箱管理员的角色（否则锁死账号）、不能重置自己密码、不能停用自己。
- **每用户默认 API Key**：建号即预置一条只读 Key（含管理员）；存量用户启动时自动补齐。

### 文档与编辑器

- 树形目录（`document` 目录 / `article` 文章）无限层级；支持拖拽移动、多选批量移动、右键重命名、批量授权 / 转让、同级标题唯一。
- **所有者编辑面**：本地化 Vditor IR（即时渲染），输入 `# `、`- `、`- [ ]`、`> `、```` ```mermaid ````、`$$...$$` 等即时成型；回车即新段落 / 新列表项；表格单元格内直接编辑；工具栏提供撤销/重做、标题、加粗/斜体/删除线、列表、任务、引用、代码、表格、链接、图片上传。
- **只读面**：非所有者看到逐块渲染（`marked → KaTeX → DOMPurify → Mermaid`），某一块出错只影响该块；关键词高亮搜索只在只读视图可用。
- **保存**：`Ctrl/⌘+S` 立即保存；停止输入 1 分钟后自动保存；标题栏可直接改标题并同步左侧树。
- **密码锁定**（仅文章）：工具栏设置密码后，任何人（含所有者）每次打开都需输入密码；密码只哈希存储；锁定文章不进入语义索引；解锁仅对本次查看生效。
- **文档保护**：右键菜单「文档保护」（仅所有者），开启后该节点及整棵子树对 API 不可见、不可读、不参与检索；Web 端不受影响。
- **分享与转让**：分享给其他活跃用户（需对方已有 RSA 公钥）；批量授权支持递归；转让所有权会对加密文章用新所有者公钥重新加密；分享成功发送邮件通知（未配置 SMTP 则写日志）。
- **图片**：粘贴 / 拖拽 / 工具栏上传自动走 `/api/images/upload`，按魔数校验、单张 ≤20MB、随机文件名。

### 文件导入与外链图片

- 支持 `.md` / `.txt` 及常见源码、`.docx` / `.doc`（Word）、`.xlsx` / `.xlsm`（Excel）导入。
- Word：标题样式转 Markdown 标题，图片保留原始位置，内嵌与「链接到文件」图片都会落盘，超链接转 Markdown 链接；旧版 `.doc` 依赖 LibreOffice headless 转 `.docx`。
- Excel：每个 Sheet 转成 Markdown 表格。
- Markdown / Word 中的外链图片会在导入时下载到本地并改写；单张上限 20MB、单篇 120 秒预算、并发 6、拒绝内网 / 回环地址（SSRF 防护）；失败保留原外链。
- 顶栏账号菜单「修复图片」可对当前用户全部未锁定文章执行后台批量本地化（幂等，可重复运行）。

### 语义检索

- 侧栏切换「语义」模式，用自然语言搜索；按余弦相似度返回文章标题、命中片段与相似度。
- 索引基于 `sqlite-vec` + 本地 1024 维 embedding 模型，与业务数据同库；文章按「标题 + 正文」切块、带重叠。
- 保存 / 新建 / 改名 / 导入后自动进入后台异步重建队列（同一篇合并任务，完成后前端 toast）；删除同步清理。
- 结果按节点权限过滤并排除被锁定文章；API Key 调用时额外排除「文档保护」子树。
- 首次部署后新建的文章自动索引；更换模型或重建全库：

```bash
./run.sh python scripts/build_vectors.py              # 增量（按内容指纹）
./run.sh python scripts/build_vectors.py --rebuild    # 清空全量重建
./run.sh python scripts/build_vectors.py --node-id 10 --force
./run.sh python scripts/build_vectors.py --prune      # 清理已删除节点的残留
```

### 只读 API Key 与机器对接

每个账号建号时自动预置一条 `default` Key，明文只在「轮换」时显示一次，库中只存 sha256 哈希与前缀。

- 请求头：`X-API-Key: owk_...`，或 `Authorization: Bearer owk_...`
- **全局只读**：携带 Key 的 `POST / PUT / DELETE / PATCH` 一律 `403`，写入只能在 Web 界面完成
- 权限等价于所属用户的只读身份（所有者 + 被授权节点）
- 不可读范围：开启「文档保护」的节点及其整棵子树（列表隐藏、详情 403、标题 / 语义检索排除）；锁定文章（详情 403、检索排除）
- Web 端「账号」弹窗可查看 Key 前缀、重新生成并一次性复制（限流 5 次/小时）；任何接口都不会返回他人的 Key

```bash
KEY="owk_xxx"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/auth/me"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes?flat=true"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/search?q=部署"
curl -H "X-API-Key: $KEY" "http://127.0.0.1:5100/api/nodes/semantic-search?q=部署&limit=5"
```

内置「API 使用说明」（账号菜单 → API 使用说明）按接口分 Tab 展示参数、字段、状态码，以及 curl / Python / Java 样例；唯一数据源是 `web/static/api-docs.json`（中英双语）。

主要接口分组（细节以内置文档为准）：

| 分组 | 路径前缀 | 说明 |
|---|---|---|
| 认证 | `/api/auth` | 登录 / 登出 / 改密 / 个人资料 / 自己的 API Key；公开注册默认关闭 |
| 文档 | `/api` | 节点 CRUD、树 / 扁平列表、移动 / 批量移动、重命名、分享、授权、转让、导入、图片、检索、索引事件 |
| 管理 | `/api/admin` | 用户列表 / 新建 / 编辑 / 重置密码 / 审批 / 停用（仅管理员） |
| 页面与静态 | `/`、`/images/<file>`、`/static/...` | 单页应用入口、需登录的图片、静态资源 |

### 国际化

- 默认英文，登录页与顶栏都有「中 | EN」切换，选择保存在浏览器（localStorage + cookie），前后端同步生效。
- 后端以中文原文为 msgid，在 JSON 出口统一翻译；新增中文提示需同步 `services/i18n.py` 的 `EN` / `PATTERNS`。
- 提交前可检查一致性：

```bash
./run.sh python scripts/check_i18n.py
```

### 用户 / 密钥管理 CLI

```bash
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com
# 引导管理员未绑邮箱时：--email admin

./run.sh python scripts/manage_api_key.py create --user user@example.com --name ai-coach [--days 365]
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>
```

> API Key 明文只在创建时打印一次；忘记只能吊销或重新生成。

---

## 工程亮点

### 1. 内容加密与权限模型

- 文章内容用随机 AES-256-GCM 密钥加密，AES 密钥再用所有者 RSA-2048 公钥包裹（RSA-OAEP-SHA256）；数据库被拖走也读不出明文。
- 分享 / 转让时用新所有者公钥重新包裹密钥；每用户独立 RSA 密钥对，私钥只存服务端。
- 锁定文章每次都要求密码（不跨请求保留解锁），且被排除出语义索引与 API；文档保护在 API 视角按**完整祖先链**排除整棵子树。
- 权限过滤覆盖列表、详情、标题搜索、语义检索、移动 / 导入 / 删除；不能把节点挂到他人树下。

### 2. 安全基线（默认开启，代码内强制）

- API Key 只存 sha256 哈希 + 前缀；`before_request` 全局只读守卫，不依赖各路由自觉。
- 初始密码账号的后端写拦截：除改密 / 登出 / 重新登录外一律 403，强制改密不只靠前端弹窗。
- 登录：IP 20 次/5 分钟 + 账号 10 次/15 分钟限流；未知账号也执行 dummy scrypt 降低时序枚举；可选 TOTP。
- 所有非 GET 请求校验同源 `Origin` / `Referer`；上传按魔数识别且单张 ≤20MB；请求体上限 64MB。
- 安全响应头：CSP `script-src 'self'` + 3 个 Vditor vendor 文件 sha256；`X-Frame-Options: DENY`、`nosniff`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`；`/images/*.svg` 直接访问加 CSP sandbox。
- 渲染防 XSS：阅读路径 `marked → KaTeX → DOMPurify`，DOMPurify 缺失时 fail closed；Mermaid `securityLevel: 'antiscript'` + SVG 再过 DOMPurify。
- 外链图片下载做 SSRF 防护（仅 http/https、拒绝内网 / 回环 / 链路本地地址、重定向逐跳校验）与时间 / 大小预算。
- `SECRET_KEY` 不落源码、不提交 Git；`.env` 权限 600。

### 3. 编辑器双管线（Vditor IR + 分块只读渲染）

- 编辑面使用本地化 **Vditor 3.10.8（MIT）** IR 模式，整包放在 `web/static/vendor/vditor/`，**不走 CDN**；懒加载，登录页与只读视图不加载。
- 只读面保留自研分块管线，逐块解析 / 消毒 / 渲染，单块失败只显示局部错误与原始 Markdown，不会整页崩。
- 唯一存储格式仍是 Markdown（隐藏的 `#markdown-editor` 源缓存）；`getValue()` 通过 600ms 防抖同步回源，保存 / 自动保存 / 锁定 / 分享管线不变。
- 图片上传接入 Vditor `upload.handler`，统一返回 `{msg, code:0, data:{errFiles, succMap}}`，仍走本站鉴权与魔数校验。
- 升级 Vditor 后需重算 CSP 哈希（详见下方）。

### 4. 本地语义检索与异步索引

- `sqlite-vec` 虚拟表与业务表同库；向量 1024 维、L2 归一化，KNN 候选池扩大后按节点去重。
- 支持 BGE（bert 系：右填充 + `[CLS]` 池化 + 中文检索指令）与 Qwen3（左填充 + last-token 池化 + 英文检索指令），运行时按 `config.json` 的 `model_type` 自动切换。
- 分块以 `# 标题` 为前缀、按空行段落贪心累积并保留 15% 重叠；内容指纹（标题 + 明文 SHA-256）判断增量。
- 保存后的重建走「后台线程 + 去重队列 + 进程内事件」；前端轮询 `index-events` 显示 toast，请求不被阻塞；gunicorn 固定单 worker 以共享模型与事件内存。
- 无模型 / 无依赖时优雅降级：检索返回 503，索引任务跳过，不影响编辑与其它功能。

### 5. 账号闭环与只读 API 体系

- 建号统一走 `services/users.py::provision_user()`：密码哈希、RSA 密钥对、初始密码标记、默认 API Key 一次完成，避免漏项。
- 默认 Key 明文不可回显；轮换限流且旧 Key 立即失效；管理端用户列表只返回 `has_api_key` 布尔。
- API 文档由 `web/static/api-docs.json` 单一数据源驱动，界面按 Tab 渲染，随语言切换刷新；文档只登记只读接口。
- 旧库启动自动补列 / 补 Key，兼容历史数据（`_migrate_schema`、`_bootstrap_admin`、`_init_vector_schema` 全部幂等）。

### 6. 导入、外链本地化与前端体验

- Word 导入保留段落 / 图片 / 链接原始顺序；`.doc` 自动找 LibreOffice（macOS 也探测默认安装路径）；Excel 多 Sheet 转表格；导入内容自动加密并入索引队列。
- 外链图片本地化：并发下载去重、代码块与行内代码不误伤、引用式图片定义按需改写、保留失败外链；批量任务由后台线程 + 前端轮询进度。
- 前端无框架、无构建步骤；Ink & Paper 设计令牌集中管理；顶栏只保留语言胶囊 + 账号下拉；所有文案走 i18n，`check_i18n.py` 自动校验前后端翻译覆盖。
- 后端按 `core / models / routes / services` 分层；配置、数据、日志、密钥全部外置且不随 Git 提交。

---

## 项目结构

```text
ops-wiki/
├── run.sh                     # 一键初始化 + 启动 / 停止 / 状态 / 模型下载
├── .env.example               # 唯一配置模板（复制为 .env 后按需修改）
├── requirements.txt           # Linux / Windows 依赖（CPU PyTorch）
├── requirements-mac-arm.txt   # macOS Apple Silicon 依赖
├── wsgi.py                    # WSGI 入口
├── scripts/
│   ├── init_security_env.py   # 生成 / 补齐 .env 与可选 TOTP
│   ├── download_model.py      # 下载 embedding 模型
│   ├── build_vectors.py       # 批量 / 重建向量索引
│   ├── manage_users.py        # 用户管理 CLI
│   ├── manage_api_key.py      # API Key 管理 CLI
│   └── check_i18n.py          # 中英翻译一致性检查
├── src/ops_wiki/
│   ├── core/                  # 应用工厂、配置、扩展
│   ├── models/                # User / Node / NodePermission / ApiKey
│   ├── routes/                # auth / views / admin 蓝图
│   └── services/              # 加密、账号、安全、检索、索引、导入图片、i18n
└── web/
    ├── templates/index.html   # 单页应用入口
    └── static/
        ├── css/style.css      # Ink & Paper 样式与设计令牌
        ├── js/                # 原生 JS 模块（无构建）
        └── vendor/            # 本地化 Vditor / Mermaid / KaTeX / DOMPurify
```

---

## 运维与升级

### 备份

备份 `data/`（`db/wiki.sqlite` 及 WAL 文件、`imgs/`）与 `.env`。数据库包含 RSA 私钥与加密内容，请限制访问权限。停止服务后复制最稳妥（或使用 SQLite 在线备份工具）。

### 重置管理员密码

```bash
./run.sh python scripts/manage_users.py passwd --email admin
```

重置后下次登录仍会要求强制改密。

### 升级 Vditor 后更新 CSP 哈希

Vditor 通过内联注入加载图标与语言包，CSP 只放行这 3 个固定文件的 sha256。升级后必须重算并替换 `src/ops_wiki/core/app.py` 中 `_APP_CSP` 的值（不要改用 `unsafe-inline` / `eval`）：

```bash
cd web/static/vendor/vditor/dist/js
for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
  printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
done
```

### 公网访问建议

默认只监听 `127.0.0.1`，适合本机使用。若要对外提供访问：

1. 优先使用 **HTTPS 反向代理**（如 Nginx / Caddy）或 **VPN / 内网穿透组网**（如 Tailscale / WireGuard）提供访问控制与加密。
2. `.env` 中将 `OPS_WIKI_COOKIE_SECURE=1`，并保持公开注册关闭（`OPS_WIKI_ALLOW_REGISTRATION=0`）。
3. 使用长且唯一的密码；建议开启 TOTP；按需设置 `OPS_WIKI_HSTS=1`、`OPS_WIKI_ALLOWED_ORIGINS`。
4. 反向代理后保持 `OPS_WIKI_TRUST_PROXY=1`，并确保只由可信代理访问应用端口。

## 许可

MIT License，详见 [LICENSE](LICENSE)。
