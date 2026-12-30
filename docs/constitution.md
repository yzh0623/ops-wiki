<!--
 * Copyright (c) 2008-2026 广东跑合中药材电子商务有限公司 by yuanzhenhui email: yuanzhenhui@paohe.cn, All Rights Reserved.
 * @Author: yuanzhenhui
 * @Date: 2026-12-29 13:56:49
 * @LastEditors: yuanzhenhui
 * @LastEditTime: 2026-12-29 14:39:49
 * @FilePath: /ops-wiki/docs/constitution.md
-->

# ops-wiki 项目宪法（Constitution）

> **版本**：2.3.2
> **批准日期**：2026-12-30
> **基线来源**：2026-12-11 版 `AGENTS.md`（账号闭环 / Vditor 富文本编辑 / 设计基线）拆分与扩充；2026-12-30 按负责人指令增补项目事实、外部依赖、审批矩阵与 Vibe Coding 治理规则；同日确认预算 / 审批口径，引入 pytest 自动化测试、本地化思源宋体，并新增用户级 AI 供应商与润色 / 校验功能
> **适用范围**：ops-wiki 仓库内的全部代码、配置、脚本、文档与协作流程
> **冲突顺序**：用户当前指令 > 本宪法 > `AGENTS.md` > `docs/architecture.md` / ADR / 模板 > 现有代码
> **效力**：本宪法是项目最高约束。任何 PR、脚本或 AI 生成变更都必须先通过本宪法的合规检查；违反「红线」的变更一律拒绝。

---

## 1. 定位与不可变边界

### 1.1 项目定位

ops-wiki 是**知识与长期记忆的唯一真相源**：账号体系、权限、加密文章、语义检索。

- **MUST**：项目只服务「个人 / 小团队知识库」定位，保持零外部服务（数据库、向量索引、图片、会话全部本地化）。
- **MUST**：对外只向机器调用方（如 ai-coach）提供**只读 API**。
- **MUST NOT**：让 API 拥有任何写入能力；写入只能由用户经 Web 界面完成（含导入、上传、管理接口）。
- **MUST NOT**：把语音、会话、面试记录等非知识库领域数据塞进 ops-wiki。

### 1.2 技术栈与路径基线

| 项 | 约定 |
|---|---|
| 运行环境 | Python 3.10–3.12（推荐 3.12；可用 conda `wiki` 或自动 `.venv`）；启动 `./run.sh start\|stop\|restart\|status\|setup\|model\|python` |
| 后端 | Flask 3 + Flask-SQLAlchemy 3 + Flask-Login |
| 存储 | SQLite（WAL）：`<OPS_WIKI_DATA_DIR>/db/wiki.sqlite`；图片 `<OPS_WIKI_DATA_DIR>/imgs/` |
| 生产数据目录 | 当前生产 `OPS_WIKI_DATA_DIR=/home/ubuntu/prod/data/ops-wiki`，代码默认 `./data` |
| 语义检索 | sqlite-vec + 本地 1024 维 embedding（默认 Qwen3-Embedding-0.6B，CPU）；模型目录 `OPS_WIKI_EMBED_MODEL`，默认 `<DATA_DIR>/models/embedding`（`./run.sh model` 下载） |
| 内容加密 | AES-256-GCM + RSA-2048；article 自动加密；锁定文章排除出检索 |
| 前端 | 原生 JS（无框架 / 无构建）；编辑面 = 本地化 Vditor 3.10.8（IR 富文本，MIT）；只读面 = 自研分块渲染（marked / KaTeX / DOMPurify / Mermaid）；账号下拉 + Ink & Paper 设计令牌 |
| 端口与绑定 | 端口 5100；监听地址取自 `.env` 的 `OPS_WIKI_HOST`，**当前生产为 `0.0.0.0:5100`**（家庭网络直连，用户明确配置） |

- **MUST NOT**：未经用户确认修改监听地址（不得改回 `127.0.0.1`）。
- **MUST**：外网暴露的安全边界由云安全组 / 强口令 / 可选 HTTPS 反代承担；如需调整绑定地址先问用户。

---

## 2. 只读 API Key 体系（已实现，禁止削弱）

### 2.1 组成（改动前先读代码）

| 文件 | 职责 |
|---|---|
| `src/ops_wiki/models/models.py` | `ApiKey` 模型（只存 sha256 哈希 + 前缀 + 状态 + 过期 / 最后使用时间） |
| `src/ops_wiki/services/api_key.py` | 生成 / 提取（`X-API-Key` 或 `Authorization: Bearer`）/ 校验 |
| `src/ops_wiki/core/app.py` | `request_loader` 接入 Flask-Login；`before_request` 全局只读守卫 |
| `scripts/manage_api_key.py` | 创建 / 列表 / 吊销（明文只在创建时显示一次） |

### 2.2 只读守卫语义

- 携带 API Key 的 `POST / PUT / DELETE / PATCH` **一律** `403 {"error": "API keys are read-only"}`。
- `GET / HEAD / OPTIONS` 放行，权限按 Key 所属用户的节点权限过滤（所有者 + 被授权节点）。
- 只读守卫位于 `core/app.py::before_request`，**不依赖具体路由**。
- 守卫内只能用 `current_user.get_id()` 判断，不能用 `.id`（防止匿名请求 500）。
- **MUST NOT**：删除守卫、给守卫开白名单、给 API Key 增加写能力、在守卫前提前返回。

### 2.3 文档不可读范围（API 视角）

- 已开启**文档保护**（`node.api_hidden`）的节点及其整棵子树：
  - 列表隐藏、详情 403、标题 / 语义检索排除、索引事件与图片读取排除；
- **锁定文章**：详情 403、标题 / 语义检索排除（语义索引本就跳过锁定文章）；
- Web 端（Session）：受保护子树**仅所有者**可在界面正常读写；非所有者即使有历史授权也不可见、不可读。

### 2.4 文档保护（最高保密）约束

- `services/protection.py` 统一按**完整祖先链**判定受保护子树（含自身）。
- 开关入口：右键菜单「文档保护」（仅所有者可见），`PUT /api/nodes/{id}` `{"api_hidden": bool}`。
- 开启保护或移入受保护子树时**自动收回该子树全部授权**；启动时清理历史遗留授权。
- 受保护子树**禁止**分享 / 批量授权 / 转让（递归转让不得包含受保护子节点），撤销授权仍放行。
- **MUST NOT**：让任何 API 或非所有者通过历史授权读取受保护内容。

### 2.5 默认 Key 与凭据管理（2026-12-10 起）

- 建号即预置 `default` Key（`services/users.py::provision_user` → `api_key.ensure_default_key`），启动时给存量用户补齐。
- 库中**只存哈希与前缀**；明文仅在用户自助轮换时返回一次（`POST /api/auth/api-key/regenerate`，限流 5/h）。
- `GET /api/auth/api-key` 只返回本人前缀 / 时间；管理端用户列表只给 `has_api_key` 布尔值。
- **MUST NOT**：任何接口返回他人 Key 材料；明文 Key 落库、落日志、落前端、进 Git；为「可随时查看」给 Key 增加明文存储。
- 校验失败与命中都不得泄露 Key 信息。

### 2.6 回归用例（强制，curl 实测）

修改守卫、鉴权或文档保护代码后，**必须**回归：

1. 带 Key `GET /api/auth/me` → 200 且返回所属用户。
2. 带 Key `GET /api/nodes?flat=true` → 200，且不含受保护子树节点。
3. 带 Key `GET /api/nodes/{受保护id}` → 403（protected）；`GET /api/nodes/{锁定文章id}` → 403（locked）。
4. 带 Key `GET /api/nodes/search?q=` → 不含受保护节点与锁定文章。
5. 带 Key `GET /api/nodes/semantic-search?q=` → 不含受保护节点。
6. 带 Key `POST/PUT/DELETE` 任意接口 → 403。
7. 不带 Key `GET` → 401；带无效 Key → 401。
8. Session 登录路径不受影响：所有者可正常读写受保护文档；非所有者不可见、不可读（404 / 列表与检索排除）。
9. 受保护节点（含受保护子树内节点）：分享、批量授权、转让一律 403；撤销授权仍允许。

---

## 3. 权限、加密与文档保护

### 3.1 内容加密

- AES-256-GCM 随机密钥加密内容，RSA-2048 OAEP-SHA256 包裹 AES 密钥；每次加密使用新的随机 nonce。
- article 内容自动加密存储；document 保持明文。
- 分享 / 转让时重新包裹密钥（转让需用新所有者公钥重加密）。
- **MUST**：修改任何读写路径时保持内容加密、权限过滤、锁定文章排除、i18n 出口翻译、Session 登录兼容。

### 3.2 锁定文章（仅 article）

- 密码只存 werkzeug 哈希；每次打开都需要密码；解锁仅对本次响应有效，不跨请求保留。
- `POST /api/nodes/{id}/unlock` 限流 10 次 / 10 分钟。
- 锁定文章跳过语义索引；API 详情 403、标题 / 语义检索排除。
- **MUST NOT**：在详情或列表响应中泄露锁定文章明文。

### 3.3 权限与数据边界

- 访问判定（`views.py::_can_access`）：
  1. 所有者可访问；
  2. 受保护子树内：仅所有者，非所有者一律不可访问；
  3. 无主历史节点：仅管理员；
  4. 其余：`node_permission` 中存在有效授权（`is_active=True`）。
- 创建 / 移动 / 批量导入只能挂到**自己拥有的**节点下。
- 删除：子树中含他人或无主节点必须拒绝（403）；删除时清理该节点及后代、授权、阅读位置与向量索引，并前移兄弟节点 `sort_order`。
- 授权节点的祖先链在树 / 扁平列表与搜索结果中补齐，保证树可渲染。
- 文件导入同样校验父节点所有权；分享目标必须是活跃用户。

### 3.4 分享 / 授权 / 转让

- 分享需对方已有 RSA 公钥（建号即生成）；支持邮件通知（SMTP 未配置时降级写日志）。
- 批量授权 / 撤销支持 `recursive`（递归子节点）。
- 转让密度重加密；支持 `recursive`，但递归转让不得包含受保护子节点。
- 受保护子树内节点的分享、批量授权、转让**一律 403**；撤销授权仍放行。

### 3.5 阅读位置

- `reading_position` 表，`(user_id, node_id)` 唯一；持久化每用户每篇文章的滚动高度。
- `GET /api/nodes/{id}` 返回 `read_position`；`PUT /api/nodes/{id}/read-position` **仅 Web 会话可写**（API Key 被只读守卫 403）。

---

## 4. 账号体系与认证安全

### 4.1 数据模型与引导

- `user` 含 `must_change_password`（初始密码标记）、`last_login_at`；旧库由 `_migrate_schema()` 补列。
- 引导管理员是**唯一允许空邮箱**的账号（`email=''` 哨兵）；普通账号邮箱必填且唯一（大小写不敏感查重）。
- `core/app.py::_bootstrap_admin()`：无 `is_admin=True` 用户时创建 `admin / 123456`（昵称「管理员」、强制改密、RSA 密钥对、预置 API Key），日志告警；幂等。每次启动为所有用户补齐 `default` API Key。

### 4.2 建号与初始密码

- **MUST**：建号统一走 `services/users.py::provision_user()`（统一密码哈希、RSA 密钥对、`must_change_password`、API Key 预置）；禁止在别处手写 `User(...)` + `set_password` 绕过。
- 初始密码常量只有 `services/users.py::DEFAULT_PASSWORD`（`123456`）一处。
- 初始密码账号（引导管理员、管理员新建、被重置密码）建号即 `must_change_password=True`。

### 4.3 登录与改密

- 登录标识：邮箱（大小写不敏感）或 `admin` 别名；别名只命中 `is_admin=True AND email=''`，**管理员绑定邮箱后别名自动失效**。
- 未知账号仍跑 dummy scrypt，错误文案统一（不泄露账号是否存在）。
- 邮箱绑定后**不可解绑**，只能由管理员换绑（`PUT /api/admin/users/{id}`）；任何人不可清空自己的邮箱。
- 强制改密：
  - 前端 `#force-change-overlay`（不可关闭）；
  - 后端全局守卫 `core/app.py::_enforce_initial_password_change()`——`must_change_password` 会话只放行 `auth.change_password` / `auth.logout` / `auth.login`，其余非 GET 一律 403。
  - **MUST NOT**：删除或绕过该守卫，或把强制改密降级为可关闭的前端弹窗。
- 新密码策略：≥ `MIN_PASSWORD_LENGTH`（12），且不得等于初始密码 / 当前密码 / 账号或邮箱；改密限流 10 次 / 15 分钟。

### 4.4 管理员与用户管理

- `POST /api/admin/users` 建号（邮箱必填、小写归一、初始密码、预置 Key）；`PUT /api/admin/users/{id}` 改昵称 / 邮箱 / `is_admin`；`POST .../reset-password` 重置为初始密码并强制改密。
- 角色规则：
  - **不能取消自己的管理员**；
  - **未绑定邮箱的管理员不能取消**（会锁死账号）；
  - 不能重置自己的密码；
  - 不能停用自己。
- 公开注册保持关闭（`ALLOW_REGISTRATION=0`）；网页「新建用户」走管理端接口，不开放注册；本机建号 / 重置密码也可用 `scripts/manage_users.py`。
- 注册开启时：空库首个用户必须提供 `OPS_WIKI_SETUP_TOKEN`，后续用户需管理员审批。

### 4.5 会话与限流

- 登录失败限流：IP 20 次 / 5 分钟、邮箱 10 次 / 15 分钟；注册 IP 5 次 / 小时。
- 会话 Cookie：`HttpOnly`、`SameSite=Lax`、HTTPS 下 `Secure`；12 小时过期。
- 停用账号：Session 立即失效（`user_loader` 检查 `is_active`），API Key 立即失效（校验所属用户 `is_active`）。

### 4.6 回归要求

- 账号体系回归至少覆盖（历史基线：后端 90 项 + 浏览器 30 项一次性脚本，未纳入仓库）：引导弹窗只出现到首登、别名绑定后失效、邮箱不可解绑、重置后强制改密、初始密码写拦截 403、角色指派 / 收回、停用后 Session 与 Key 立即失效。

---

## 5. 请求、内容与运行安全基线

### 5.1 运行方式与绑定地址

- 运行方式：`run.sh` 默认 gunicorn **单 worker** + gthread 8 线程；监听地址取自 `OPS_WIKI_HOST`（代码默认 `127.0.0.1`，**当前云部署按用户要求为 `0.0.0.0:5100`**）。改动绑定地址前必须得到用户确认。
- 单 worker 是安全 / 功能前提：限流器、索引队列、事件 deque、embedding 单例都在进程内存中。**MUST NOT** 在未重构这些状态前改为多 worker。

### 5.2 密钥与配置

- `.env` 必须由 `scripts/init_security_env.py` 生成，至少包含 `OPS_WIKI_SECRET_KEY`。
- **MUST NOT**：在源码里恢复固定 SECRET_KEY 兜底；把 `.env` / 密钥提交到 Git。
- 用户可调配置集中在根目录 `.env`（模板 `.env.example`，首次启动自动生成）；`core/config.py` 只负责读取与默认值；模型路径支持环境变量覆盖。

### 5.3 请求防护

- 所有非 GET 请求必须经过同源 `Origin` / `Referer` 校验（允许 `OPS_WIKI_ALLOWED_ORIGINS`；无头非浏览器客户端放行，由登录 / Key 鉴权）。
- 安全响应头不得移除：CSP（`script-src 'self'` + Vditor 3 个 sha256 哈希）、`nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`；可选 HSTS；`/`、`/api/*`、`/images/*` 禁缓存。
- **MUST NOT**：移除 / 削弱登录限流、CSRF 同源校验、安全响应头、上传大小 / 魔数校验；改用 `unsafe-inline` / `eval`。

### 5.4 上传与导入

- `MAX_CONTENT_LENGTH=64MB`、图片 ≤ 20MB、按魔数识别格式。
- 图片文件名必须用 `secrets` 生成；`/images/<file>` 需登录，SVG 直访附带 CSP sandbox（`API Key 不可读取图片`）。
- `.doc` 经 LibreOffice headless 转换；不可用时返回明确错误，`.docx` 不受影响。
- 外链图片本地化：仅 http/https、单张 ≤ 20MB、单篇 120 秒预算、并发 6、拒绝内网 / 回环 / 链路本地地址（DNS 解析校验 + 逐跳重定向校验）、仅识别魔数图片格式、失败保留原外链。

### 5.5 渲染安全

- 每块渲染结果必须过 DOMPurify；DOMPurify 缺失时 fail closed（不得回退原始 HTML）。
- Mermaid 必须保持 `securityLevel: 'antiscript'`（或更严格）并过 DOMPurify；`htmlLabels:false`（顶层 + `flowchart` 两层）；SVG 再过 DOMPurify；DOMPurify 缺失时不渲染。
- **MUST NOT**：为修渲染而放宽消毒。

### 5.6 公开注册

- 默认关闭（`OPS_WIKI_ALLOW_REGISTRATION=0`）。
- 重新开启时必须要求 `OPS_WIKI_SETUP_TOKEN`（空库首个用户）并保留限流与审批；**MUST NOT** 无保护地开放公开注册。

---

## 6. 编辑器与渲染架构

### 6.1 唯一存储格式与块模型

- **唯一存储格式仍是 Markdown**：`#markdown-editor` 是隐藏的源缓存。
- `WikiEditor.loadContent(nodeId, markdown, grantees, isOwner, locked, unlocked, title, readPosition)`：
  - 第 7 个参数是标题，第 8 个参数是阅读位置；
  - 外部 4 处调用点必须同步；内部刷新可省略（走本地缓存）。
- 块模型：按空行切块（代码围栏、独立 `$$` 行内部不切）；`blocks[]` 即文档；`serializedContent()` 负责序列化（空块丢弃）。
- 编辑器 DOM：`#doc-title-bar > #doc-title-input` + `#html-preview.block-stack > #block-list > .doc-block`。

### 6.2 编辑面（所有者）= Vditor IR

- 懒加载 `web/static/vendor/vditor/dist/index.min.js`（`cdn: '/static/vendor/vditor'`，**禁止 CDN**）。
- `mode: 'ir'`，`cache: { enable: false }`，`preview.markdown.sanitize: true`，`preview.math.engine: 'KaTeX'`。
- `getValue()` 是唯一内容源，`setValue()` 灌入；`input` 事件 → `markDirty` + 600ms 同步回隐藏的 `#markdown-editor`；`after` 回调前只缓存待灌入内容（初始化是异步的）。
- 图片：Vditor `upload.handler` → `/api/images/upload`；成功时由 handler 自行插入 Markdown（Vditor 不消费 handler 返回值，返回字符串仅作为错误提示）；失败提示；跨文档切换时丢弃过期上传结果。
- **MUST NOT**：从 CDN 引入 Vditor（必须本地 vendor）。

### 6.3 只读面（非所有者）= 分块渲染

- `marked → KaTeX 扩展 → DOMPurify → Mermaid`，统一入口 `paintBlock(el, md, html?)`。
- 单块异常只降级该块（`.block-error`），**禁止**回退为整页重渲染。
- `#html-preview` 与 `#vditor-editor` 二选一显示，`body.rich-mode` 控制外层工具栏隐藏。
- 非所有者：块不可编辑、标题禁用、只读徽标；`#block-list.is-readonly` 控制光标样式。
- 高亮搜索只在只读视图可用；编辑态隐藏旧 `#md-toolbar` 的格式化按钮与高亮控件。

### 6.4 阅读位置

- 切换文章前先 flush 当前文章；渲染完成后恢复到目标文章高度（无记录回 0）；用户手动滚动立即取消异步恢复。
- 滚动事件去抖（700ms）后写回；切换 / 离开时 `keepalive` flush；按 `(user_id, node_id)` 持久化。

### 6.5 表格 / 粘贴 / 保存

- **表格**：单元格就地 `input`，`Enter` / `Tab` / 失焦按行映射写回 Markdown（`| … |` 重建），`Esc` 取消；行内 Markdown 用 `marked.parseInline` + DOMPurify。
- **粘贴**：文本 Markdown 走 `insertPastedMarkdown()` 切块渲染（编辑态按光标拆分、非编辑态追加文末）；`Ctrl/⌘+Shift+V` 保留源码；图片仍走上传。
- **保存 / 自动保存 / 锁定 / 分享 / 高亮**沿用原管线：
  - `Ctrl/⌘+S` 立即保存；停止输入 1 分钟自动保存；
  - `performSave()` 前先 `commitActive()`；块内输入即标记 `isDirty`（防止未提交编辑丢失）。

### 6.6 CSP 哈希白名单

- Vditor 用「XHR + 内联注入」加载图标与语言包，`script-src` 只放行 `icons/ant.js`、`i18n/zh_CN.js`、`i18n/en_US.js` 的 sha256。
- **升级 Vditor 后必须重算并替换**（命令见 README），禁止改用 `unsafe-inline` / `eval`。
- **MUST NOT**：移除 CSP 里的三个 sha256 哈希。

### 6.7 编辑区布局基线

- `.rich-editor` 占满标题栏以下的剩余视口高度并随窗口 resize（flex + 100%）。
- 滚动容器是 `pre.vditor-reset`（满高、`padding-bottom` 做呼吸留白），**必须隐藏滚动条**（`scrollbar-width:none` + `::-webkit-scrollbar`）。
- 聚焦 / 选区时底色保持纸面透明、**不得变白**。
- Vditor 工具栏必须与标题、正文同宽（880px 居中），不得横跨整个编辑区。

### 6.8 禁止事项

- **MUST NOT**：把**只读**逐块渲染回退成整页重渲染。
- **MUST NOT**：移除阅读路径的 DOMPurify / Mermaid 消毒 / DOMPurify 缺失时的 fail closed。

---

## 7. 前端设计、国际化与内置 API 文档

### 7.1 设计语言 Ink & Paper

- 墨蓝 `#14202e`、暖纸 `#faf7f1`、黄铜 `#a9762c`。
- **MUST**：新增颜色 / 字号必须走 `style.css` 的 CSS 变量（`--color-*`、`--font-size-*`、`--font-display`），禁止在组件里散落硬编码色值。

### 7.2 顶栏与账号下拉

- 顶栏只保留「语言胶囊 + 账号胶囊」。
- 账号相关操作（账号、API 使用说明、修复图片、用户管理、登出）**必须**在 `#user-menu` 下拉里（保持 `aria-expanded`、`Esc` / 外部点击收起）。
- **MUST NOT**：重新把按钮平铺回顶栏。

### 7.3 国际化

- 前端静态文案用 `data-i18n*` / `I18n.t()`；后端以中文原文为 msgid，在自定义 JSON Provider 出口按语言翻译 `error` / `message`；分享邮件走 `t()` 模板。
- **MUST**：新增中文文案同步 `services/i18n.py` 的 `EN` 字典（含参数模板 `PATTERNS`），并通过 `python scripts/check_i18n.py`。
- 默认英文；语言选择存 `localStorage` + cookie `ops-wiki-lang`。

### 7.4 Toast

- Toast 固定在顶栏之下（`top: calc(var(--topbar-height) + 12px)`），不得遮挡账号区。

### 7.5 内置 API 文档

- **唯一数据源是 `web/static/api-docs.json`**（中英双语，按 group 分 Tab）：只登记**只读**接口。
- 每个接口必须写清 method / path、请求参数（`in` / `type` / `required` / 说明）、响应示例与字段说明，以及 curl、Python（requests）、Java（HttpClient）三份样例。
- `web/static/js/api_docs.js` 只负责取数与渲染，**不得**把接口文案写死在 JS 里；新增界面 chrome 文案必须中英同步。
- 新增或修改只读接口后，**必须同步 JSON**，否则文档与实现不一致（文档 Tab 与实际接口一一对应）。
- 示例中的 Key 只能用占位值（`owk_your_key_here`），站点地址用运行时 `location.origin`。
- **MUST NOT**：在 API 文档（JSON / 界面 / README）里宣称可写能力，或把真实 API Key 写进示例、截图或仓库。
- 回归：API 文档用例覆盖 6 个 Tab、路径可见、curl / Python / Java 样例渲染、语言切换刷新。

---

## 8. 工程与数据约束

- 修改必须保持：内容加密、权限过滤、锁定文章排除、i18n 出口翻译、Session 登录兼容。
- 新增表用 SQLAlchemy 模型 + `db.create_all()`；旧库补列走 `core/app.py::_migrate_schema()` 模式（SQLite 一次一列 ALTER）。
- 数据文件（`../bak-lite/`、`data/`、模型目录）不进 Git；`.env` / 密钥不进 Git。
- 用户可调配置集中在根目录 `.env`；`core/config.py` 只读取与提供默认值；不得在源码写死个人路径。
- 新增依赖需评估体积与离线可运行性；前端依赖必须本地化 vendor（不走 CDN）。
- 新增只读接口同步 `web/static/api-docs.json` 与 `docs/architecture.md` 接口总览。
- 修改接口 / 数据模型 / 认证 / 权限 / 编辑器管线时，必须评估是否影响 `docs/architecture.md` 与 ADR。
- 日志不得输出明文密钥、密码、API Key；错误响应不得泄露 Key / 账号存在性等敏感信息。

---

## 9. 文档体系与协作治理

> 自 2026-12-29 起，旧规则「本项目内不新增文档；仅维护 README 与 AGENTS」**废止**，改为本节规定的文档体系。

### 9.1 真相源分工（单一事实来源）

| 文档 | 职责 | 不应包含 |
|---|---|---|
| `docs/constitution.md` | 不可变约束、基线、红线、质量门禁、治理规则 | 实现细节的逐行描述 |
| `docs/architecture.md` | 当前系统架构、模块职责、数据模型、流程、接口总览 | 重复的强制条文（引用宪法） |
| `docs/adr/NNNN-*.md` | 重大架构决策的背景、决策、后果、约束 | 状态流水账 |
| `specs/NNN-slug/` | 单个特性的需求、方案、任务（进行中 / 已归档） | 跨特性的长期规则 |
| `templates/` | spec / plan / tasks / ADR 模板 | 具体项目内容 |
| `AGENTS.md` | AI / 开发者的入口、阅读顺序、工作流 | 大段规范正文 |
| `README.md` / `README.en.md` | 用户视角的使用 / 部署文档 | 内部流程细节 |
| `web/static/api-docs.json` | 只读 API 契约的唯一数据源 | 可写接口 |
| `scripts/check_docs.py` / `scripts/verify.sh` | 文档与仓库一致性门禁 | — |

- **MUST**：同一事实只在一个权威文件中维护；其他文件通过链接引用，避免复制后漂移。
- **MUST NOT**：在仓库根目录或临时目录随意新增文档；新增文档前先确认其归属（宪法 / 架构 / ADR / spec / 模板）。

### 9.2 Spec-Driven 工作流

非 trivial 变更（新功能、跨模块修改、接口 / 数据模型 / 安全 / 权限 / 编辑器管线调整）必须按以下流程：

1. **读约束**：`docs/constitution.md` → `docs/architecture.md` → 相关 ADR → 相关代码。
2. **Spec**：用 `templates/spec-template.md` 新建 `specs/NNN-kebab-slug/spec.md`（编号递增，见 `specs/README.md`）。
3. **Plan**：用 `templates/plan-template.md` 写 `plan.md`（含宪法合规检查、影响范围、迁移与回滚、测试计划）。
4. **Tasks**：用 `templates/tasks-template.md` 写 `tasks.md`（可验证的原子任务）。
5. **Implement**：按任务实施；若发现约束冲突，回到宪法 / spec 更新，不得静默偏离。
6. **Verify**：运行 `./scripts/verify.sh` 与宪法对应的回归矩阵；记录实际结果，禁止伪造。
7. **Sync docs**：更新 `docs/architecture.md`、ADR（如有架构决策）、`api-docs.json`（如接口变化）、README（如用户可见行为变化）、spec 状态。
8. **PR**：使用 `.github/pull_request_template.md`，附验证命令与结果。

Trivial 变更（错别字、注释、纯样式微调、不改变行为的重构）可跳过 spec，但仍必须通过 `verify.sh`；若判断边界模糊，按 non-trivial 处理。

### 9.3 同步触发规则

| 变更类型 | 必须同步 |
|---|---|
| 只读接口新增 / 修改 | `web/static/api-docs.json`、`docs/architecture.md` 接口总览、回归用例 |
| 明确架构选择 / 重大取舍 | 新增或更新 `docs/adr/NNNN-*.md`；必要时修订宪法 |
| 数据模型 / 迁移 | `docs/architecture.md` 数据模型、`_migrate_schema()` |
| 安全 / 权限 / 守卫 | 宪法相关条款（如需修订走修订流程）、回归清单实测 |
| 前端文案 / 交互 | `services/i18n.py` EN / PATTERNS、`index.html` / JS、`check_i18n.py` |
| 用户可见行为 / 配置项 | `README.md` 与 `README.en.md` 同步 |
| 文档体系 / 模板 | `scripts/check_docs.py` 通过 |

### 9.4 历史归档

- 开发过程记录与里程碑分享仍可写入仓库外 `../docs/开发过程/<主题>/` 与 `../docs/技术分享/`（个人归档约定，不随仓库发布）。
- 历史链接 / 既有文档路径（如 README 中作者机器示例路径）属历史文档，修改代码时不必顺手改，除非用户要求。

---

## 10. 红线清单

以下行为**一律禁止**，违反即拒绝合并 / 回滚：

- ❌ 给 API Key 增加任何写能力或写白名单；移除 / 削弱只读守卫。
- ❌ 让 API 读取受文档保护的节点 / 子树或锁定文章内容。
- ❌ 允许受保护子树被分享 / 批量授权 / 转让，或让非所有者通过历史授权查看受保护内容。
- ❌ 让 API 写入绕过 Web 界面（包括管理接口、导入接口、图片上传）。
- ❌ 修改鉴权 / 守卫时引入匿名请求 500（守卫内只能用 `current_user.get_id()`，不能用 `.id`）。
- ❌ 明文 Key 落库、落日志、进前端、进 Git。
- ❌ 破坏内容加密、权限过滤、锁定文章排除逻辑。
- ❌ 破坏 Session 登录兼容性。
- ❌ 把语音、会话、面试记录塞进 ops-wiki。
- ❌ 在仓库内无归属地新增文档（文档必须落在宪法第 9 节规定的目录并完成同步）。
- ❌ 修改文案不跑 `check_i18n.py`。
- ❌ 把数据文件、密钥、模型提交到 Git。
- ❌ 恢复源码里的固定 SECRET_KEY，或把 `.env` 提交到 Git。
- ❌ 未经用户确认修改监听地址：当前 `0.0.0.0:5100` 是用户明确配置（家庭直连），不得改回 loopback。
- ❌ 移除 / 削弱登录限流、CSRF 同源校验、安全响应头、上传大小 / 魔数校验。
- ❌ 重新开启公开注册而不要求 `OPS_WIKI_SETUP_TOKEN` 并做限流。
- ❌ 允许创建 / 移动 / 批量导入挂到他人节点下，或让 API 检索泄露 `api_hidden` 子树的子节点。
- ❌ 移除 / 绕过初始密码写拦截（`_enforce_initial_password_change`），或把强制改密降级为可关闭的前端弹窗。
- ❌ 允许解绑邮箱、允许取消自己的管理员、允许取消未绑定邮箱管理员的角色（否则账号锁死）。
- ❌ 绕过 `provision_user()` 建号（漏掉 RSA 密钥对 / 强制改密标记 / API Key 预置）。
- ❌ 把**只读**逐块渲染回退成整页重渲染，或移除阅读路径的 DOMPurify / Mermaid 消毒 / DOMPurify 缺失时的 fail closed。
- ❌ 从 CDN 引入 Vditor（必须本地 vendor），或移除 CSP 里的三个 sha256 哈希、改用 `unsafe-inline` / `eval`。
- ❌ 通过任何接口把 API Key 明文返回给非本人（包括管理端列表、日志、前端缓存）。
- ❌ 在 API 文档（JSON / 界面 / README）里宣称可写能力，或文档所列接口与实际权限不一致；❌ 把真实 API Key 写进示例、截图或仓库。
- ❌ 在顶栏恢复多个并列操作按钮，或绕过设计令牌散落硬编码配色。
- ❌ 伪造验证结果。
- ❌ 允许 API Key 使用 AI 功能或读取 / 修改 AI 供应商配置；在 AI 功能中明文存储 / 日志记录 / 回显用户 API Key；把用户配置的 AI URL 指向内网 / 本机地址（SSRF）；渲染 LLM 输出绕过 DOMPurify。
- ❌ 让 AI 读取 `.env`、密钥 / 证书 / 令牌、生产数据库 / 数据目录、客户数据、备份或与当前任务无关的目录（未经用户当次明确批准并脱敏）。
- ❌ 把没有仓库文件证据的架构猜测写成既定事实；新项目或缺失证据时必须标注为「架构提案 / 待验证」。
- ❌ 未经负责人审批直接执行高风险动作（生产部署 / 不可逆数据操作 / 权限或安全变更 / 第三方接入 / 付费资源 / 依赖升级），或未经审批把问题观察直接提升为长期规则；除负责人当次明确指示外，AI 只能提出「修改建议」。

---

## 11. 质量门禁与回归矩阵

### 11.1 每次变更必跑

```bash
./scripts/verify.sh          # 文档检查 + i18n + pytest + 语法 + 仓库卫生 + 本地字体检查
```

- `verify.sh` 必须全部通过；失败时不得声明完成。
- `verify.sh` 运行 `tests/` 下的 pytest 自动化测试；新增 / 修改核心安全、权限、账号、编辑器、字体 / CSP 逻辑时须优先补充自动化测试。
- 修改文案 / i18n 时同时运行 `./run.sh python scripts/check_i18n.py`。
- 修改文档 / 模板 / ADR 时同时运行 `./run.sh python scripts/check_docs.py`。

### 11.2 按变更域的强制回归

| 变更域 | 必须回归 |
|---|---|
| 守卫 / 鉴权 / 文档保护 | 宪法 2.6 的 9 项 curl 用例；限流 / CSRF / 安全头 / 上传 / 权限隔离测试 |
| 账号体系 | 宪法 4.6 全部场景；停用后 Session 与 Key 失效；初始密码写拦截 403 |
| 编辑器 / 只读渲染 | 分块渲染消毒与单块降级；Mermaid antiscript + DOMPurify；DOMPurify 缺失 fail closed；阅读位置 flush / 恢复 / 手动滚动取消；表格与粘贴；非所有者只读 |
| 前端设计 / i18n | `check_i18n.py`；中英切换后静态文案、Vditor 界面、API 文档刷新 |
| 只读 API 文档 | 6 个 Tab、路径、参数、curl / Python / Java 样例、语言切换刷新；JSON 与端点一致 |
| 语义检索 | 权限过滤、锁定文章排除、受保护子树 API 排除；模型缺失 503 / skipped 降级；重建脚本 |
| 导入 / 外链图片 | 大小 / 魔数 / SSRF / 超时预算；失败保留外链；`.doc` 缺失 LibreOffice 的明确错误 |

---

## 12. 修订与治理

### 12.1 版本规则

- 采用语义化版本 `MAJOR.MINOR.PATCH`：
  - **MAJOR**：删除或反转既有原则 / 红线，调整冲突顺序；
  - **MINOR**：新增约束条款、基线或质量门禁；
  - **PATCH**：措辞澄清、链接修正、无行为影响的整理。

### 12.2 修订流程

1. 在 `specs/NNN-slug/spec.md` 写明动机与影响（文档体系类变更可复用本流程）。
2. 如涉及架构取舍，新增 ADR。
3. 更新本宪法并提升版本号、更新批准日期、记录修订历史。
4. 同步 `AGENTS.md`、`docs/architecture.md`、模板与 `scripts/check_docs.py`（如需新的可验证规则）。
5. 运行 `./scripts/verify.sh`，在 PR 中附结果。

### 12.3 合规审查

- 任何合并前必须对照 `.github/pull_request_template.md` 自检，并对违反第 10 节红线的变更一票否决。
- 发现文档与实现不一致时：以实现的安全 / 权限语义为底线，先补文档或修复实现，不得放任漂移。

### 12.4 修订历史

| 版本 | 日期 | 变更摘要 |
|---|---|---|
| 1.0.0 | 2026-11-30 | 公网访问安全基线（原 `AGENTS.md` §4.1） |
| 1.1.0 | 2026-12-10 | 账号体系基线 / 前端设计基线 / 内置 API 文档基线（原 §4.2、§4.4、§4.5） |
| 1.2.0 | 2026-12-11 | 编辑器架构基线（Vditor IR + 只读分块渲染，原 §4.3） |
| 2.0.0 | 2026-12-29 | 将 `AGENTS.md` 拆分为宪法 / 架构 / ADR / 模板 / 流程体系；废止「不新增文档」旧规则，建立文档治理与质量门禁 |
| 2.1.0 | 2026-12-30 | 增补项目事实 / 外部依赖 / 审批矩阵（§13）与 Vibe Coding 工作纪律 / 规则晋升 / 问题观察（§14）；新增读取边界、证据要求与规则变更红线 |
| 2.2.0 | 2026-12-30 | 负责人确认：预算暂无上限、审批人按 CODEOWNERS、不修改 GitLab 任何配置、P2/P3 阈值保持 ≥3；引入 pytest 自动化测试（verify.sh 运行）；字体改用本地 vendor 思源宋体并移除 Google Fonts 外部字体域名 |
| 2.3.0 | 2026-12-30 | 新增用户级 AI 供应商配置（OpenAI SDK / 加密 Key）与全文润色 / 全文校验（Bing 搜索 + 引用重排）/ 选中文字 AI 润色；登记 AI 与搜索外部调用并补充红线 |
| 2.3.1 | 2026-12-30 | AI 体验迭代：`OPS_WIKI_AI_REASONING_EFFORT` / `OPS_WIKI_AI_CONTEXT_WINDOW` 配置化、max_tokens 上限改由上下文窗口约束、SSE 流式输出、工具栏图标移入 Vditor toolbar、分屏同步滚动与气泡边界/增长修复 |
| 2.3.2 | 2026-12-30 | AI 设置细化：`OPS_WIKI_AI_MAX_TOKENS`（默认 131072）改为管理员 `.env` 配置并移除界面输入；SVG 工具栏图标增加中英文 hover 提示；移除气泡左侧小圆装饰 |

---

## 13. 项目事实、外部依赖与审批矩阵

> 本节回答 vibe coding 启动前必须明确的五个问题；事实均来自当前仓库代码 / 配置及负责人确认（2026-12-30），未知项不得臆造成既定事实。

### 13.1 明确不做什么

- **不做写 API**：API Key 永远只读；任何写入只能由用户经 Web 界面完成（含导入、上传、管理接口）。
- **不做非知识库领域**：不纳入语音、会话、面试记录；不做多租户 SaaS、分布式部署、实时协作、外部写 API。
- **不默认开放注册**：公开注册默认关闭；也不在网页外开匿名入口。
- **不做客户数据 / 支付**：当前不包含客户 / CRM / 交易数据模型，不接入支付接口；若未来需要，必须先更新宪法、补 spec 与权限 / 加密 / 合规评估。
- **不随意引入外部服务**：不新增第三方运行时接口、外部数据外发、付费资源或 CDN；确需引入必须走 spec + 负责人审批。字体必须本地 vendor（思源宋体），不得运行时请求 Google Fonts 等外部字体域名。
- **不修改 GitLab 平台设置**：项目为个人项目，不添加 / 修改 GitLab CI、分支保护、受保护环境 / 部署审批等任何 GitLab 配置；审批按 CODEOWNERS 负责人确认并在 spec / PR 记录。
- **不改变安全 / 部署边界**：未经负责人确认不改监听地址（当前 `0.0.0.0:5100`）、不削弱只读守卫 / 文档保护 / 加密 / 限流 / CSP / 消毒。
- **不在规则 / 目录提案阶段改业务代码**：AI 可以先生成规则、README 与目录建议，但这一步只改文档 / 规则 / 门禁，不改 `src/`、`web/`、`scripts/` 中的业务逻辑（负责人当次明确指示除外）。
- **不在项目内乱放数据与文档**：数据 / 密钥 / 模型 / 备份不进 Git；文档只落在宪法 §9 规定的目录，模块规则放 `.codebuddy/rules/` 或 Skill。

### 13.2 本地存储与第三方接口

| 功能 / 数据 | 存储位置或外部目标 | 性质与触发时机 | 代码依据 |
|---|---|---|---|
| 业务数据（用户、节点、权限、阅读位置、API Key 哈希、RSA 密钥对） | `<OPS_WIKI_DATA_DIR>/db/wiki.sqlite` | 本地 SQLite（WAL） | `core/config.py`、`models/models.py` |
| 向量索引 | 同一 `wiki.sqlite` 内的 `node_chunk` / `vec_node_chunk` / `vec_index_state` / `vec_meta` | 本地 sqlite-vec | `services/vector_store.py` |
| 图片 | `<OPS_WIKI_DATA_DIR>/imgs/` | 本地上传 / 导入落盘 | `core/config.py::IMAGES_DIR`、`routes/views.py` |
| Embedding 模型 | `<OPS_WIKI_DATA_DIR>/models/embedding/`（或 `OPS_WIKI_EMBED_MODEL`） | 本地文件、进程内推理；运行时只读本地目录 | `core/config.py`、`services/embedding.py::_load` |
| 会话 / 限流 / 索引队列 / 事件 | 浏览器签名 Cookie；单进程内存 | 本地 / 进程内 | `core/config.py`、`services/security.py`、`services/index_queue.py` |
| 日志 / PID | `LOG_DIR`（默认 `./.run/logs/`） | 本地文件 | `run.sh`、`core/config.py` |
| 前端依赖（Vditor / marked / KaTeX / DOMPurify / Mermaid） | `web/static/vendor/`、`web/static/js/marked.min.js` | 本地 vendor，无 CDN | `web/templates/index.html` |
| 字体（思源宋体 Noto Serif SC） | `web/static/vendor/fonts/source-han-serif/`（Regular/Bold woff2 + OFL.txt） | 本地 vendor；`@font-face` 同源加载，运行时无外部字体请求 | `web/static/css/style.css`、`web/static/vendor/fonts/source-han-serif/` |
| 分享邮件通知 | 通过 `smtplib` 连接 `OPS_WIKI_MAIL_*` 配置的外部 SMTP | **可选第三方调用**；未配置时降级写日志 | `services/email_utils.py`、`core/config.py` |
| 外链图片本地化 | 导入 / 「修复图片」按用户提供的 http/https URL 发起外部请求 | **用户内容触发的外部请求**；含 SSRF 防护，失败保留外链 | `services/remote_images.py`、`services/image_jobs.py` |
| Embedding 模型下载 | `./run.sh model` 通过 `huggingface_hub.snapshot_download` 访问 Hugging Face（或 `--mirror`） | **仅初始化阶段网络访问**；运行时不再联网 | `scripts/download_model.py` |
| 依赖安装 | pip / conda（PyPI、`download.pytorch.org`） | **仅环境初始化阶段网络访问** | `requirements.txt`、`run.sh` |
| `.doc` 转换 | 本机 LibreOffice headless 子进程 | 本地外部进程（非网络） | `routes/views.py::_convert_with_libreoffice` |
| AI 供应商（每用户配置） | 用户配置的 OpenAI 兼容 `url`（`ai_provider_config`） | **用户触发的第三方调用**（全文润色 / 全文校验 / 选中润色，支持 SSE 流式）；仅 Web 会话、所有者未锁定节点、限流 10/min；API Key 加密存储不回显；URL 禁止内网 / 本机；`reasoning_effort`、上下文窗口与最大输出 `max_tokens` 由 `.env` 配置（默认 `high` / `1000000` / `131072`，max_tokens 受上下文窗口约束且不在界面暴露） | `services/ai_provider.py`、`routes/ai.py`、`web/static/js/ai.js`、`core/config.py` |
| 互联网搜索（全文校验） | `https://cn.bing.com/search` | **用户触发的外部请求**：LLM 生成检索词后抓取公开搜索结果（仅标题 / URL / 摘要，超时 (5,15)、响应 ≤1.5MB、公网主机校验） | `services/web_search.py` |
| 支付 / 统计 / 遥测 / 其他 LLM API | 无 | 除已登记的 AI 供应商与 Bing 搜索外不涉及；新增需负责人审批 | — |

- **MUST**：新增或更换第三方接口、外部域名、数据外发前，必须更新 `docs/architecture.md`、补 spec 并获负责人批准，评估数据最小化、SSRF、隐私、CSP 与离线降级。
- **MUST**：前端字体必须本地 vendor（当前为思源宋体 / Noto Serif SC，SIL OFL 1.1）；CSP 的字体来源仅允许 `'self'`；`verify.sh` 会检查外部字体域名引用与字体文件存在。
- **MUST NOT**：把密钥、客户数据或生产内容发送给第三方；在未记录的情况下引入外部网络依赖；运行时请求 Google Fonts / 外部字体 CDN。

### 13.3 客户数据、密钥、支付与生产环境

| 类别 | 当前情况 | 约束 |
|---|---|---|
| 客户数据 | **当前不涉及**（无客户 / 交易数据模型；定位个人 / 小团队知识库） | 若未来存放客户数据，先更新宪法 + spec + 权限 / 加密 / 合规评估 |
| 业务数据 | 账号邮箱 / 昵称 / 密码哈希 / RSA 密钥对、文档 / 文章、图片、锁定密码哈希、阅读位置、日志 | 只用于本机业务；不进 Git、不进 AI 上下文；备份限制访问 |
| 密钥 / 凭据 | `.env`（`OPS_WIKI_SECRET_KEY`、SMTP 密码等）、RSA 私钥（库内）、API Key 明文（仅一次性展示）、Session Cookie、锁定文章密码 | 严禁 AI 读取 / 日志泄露 / 提交 Git / 发给第三方；`.env` 权限 600 |
| 支付 | **不涉及**（无支付代码、无支付 SDK / 接口） | 引入支付属范围外，需重新立项与审批 |
| 生产环境 | **涉及**：当前生产监听 `0.0.0.0:5100`、`OPS_WIKI_DATA_DIR=/home/ubuntu/prod/data/ops-wiki`、代码 `/home/ubuntu/prod/inside/ops-wiki` | 生产数据与配置默认禁止 AI 读取；部署 / 重启 / 迁移 / 配置变更须审批并备份 |

### 13.4 运行平台、部署方式与预算

- **平台**：当前主机 Linux x86_64；Python 3.10–3.12（conda `wiki` 或项目 `.venv`）；本地开发可用 macOS（`requirements-mac-arm.txt`），Windows 建议 WSL2。
- **部署方式**：单机 host 进程，`./run.sh start` 启动 gunicorn **单 worker + gthread 8 线程**；SQLite WAL + 本地图片 / 模型；可选 HTTPS 反向代理（Nginx / Caddy）或内网组网；当前生产为家庭网络直连 `0.0.0.0:5100`。仓库内**没有** Docker / systemd 部署配置，新增需 spec + 负责人确认。
- **预算**：**暂时没有预算上限**（负责人 2026-12-30 确认）。当前运行时依赖均为本地 / 开源；主机、域名、SMTP 等基础设施费用由部署方承担。**MUST**：新增任何付费服务、资源或配额前，仍须由 CODEOWNERS 负责人明确批准并记录在 spec / 审批记录中。

### 13.5 需要人工批准的动作

| 动作 | 必须批准人 | 前置证据与门禁 |
|---|---|---|
| 生产部署 / 重启 / 监听地址变更 / `SECRET_KEY` 轮换 / 生产配置变更 | CODEOWNERS 负责人 | spec / plan、`./scripts/verify.sh`、相关回归、备份与回滚方案 |
| 不可逆数据操作（生产批量删除 / 转让 / 文档保护开关 / 恢复备份 / destructive migration） | CODEOWNERS 负责人 | 备份、影响范围说明、二次确认 |
| 安全 / 权限 / 守卫 / 账号 / 加密 / 文档保护代码变更 | CODEOWNERS 负责人 | PR 模板、宪法 §2.6 / §11.2 回归实测（含 `tests/` 自动化测试） |
| 依赖 / 运行时升级（Flask / PyTorch / Vditor / embedding 模型 / 系统包） | CODEOWNERS 负责人 | spec / ADR、兼容性与安全评估、`verify.sh` 与回归 |
| 新增 / 更换第三方接口、外部域名或数据外发（SMTP / 模型源 / API） | CODEOWNERS 负责人 | 数据流、隐私、SSRF、CSP、离线降级评估 |
| 付费资源 / 预算支出 | CODEOWNERS 负责人 | 费用说明、取消 / 回退方案 |
| 修改长期规则（宪法 / `AGENTS.md` / `.codebuddy/rules/` / Skill / 检查脚本） | CODEOWNERS 负责人 | 观察记录或 spec 动机 + 修改建议；除当次明确指示外 AI 不得直接改 |
| 读取密钥、客户数据、生产数据或备份 | 用户本人明确批准 | 默认禁止；仅最小范围、只读、脱敏，并记录用途 |
| 合并受保护分支 / 打发布标签 | CODEOWNERS 负责人 | PR 模板 + 本地 `./scripts/verify.sh` 通过 + 负责人确认 |
| 生产网络暴露 / 防火墙 / 反向代理配置变更 | CODEOWNERS 负责人 | 宪法 §5 安全基线评估 |

> **审批方式**：项目为个人项目，审批人按仓库根目录 `CODEOWNERS`（与 `.github/CODEOWNERS`）执行。**不要求也不修改 GitLab 的任何配置**（不添加 GitLab CI、不设置分支保护 / 受保护环境 / 部署审批等）；审批以负责人确认 + spec / PR 模板记录为准。

---

## 14. Vibe Coding 工作纪律与问题观察

### 14.1 扫描、证据与读取边界

- **先扫描**：任务开始时先做本地只读扫描，生成 / 更新目录、入口、依赖、测试与模块清单（维护在 `docs/architecture.md` §2–§3、§15；新项目可先产出扫描清单供评审）。
- **最小上下文**：只把当前任务需要的文件和真实证据交给 AI；不把整个仓库、生产数据或无关目录塞进上下文。
- **证据要求**：每条「架构事实」必须标注仓库文件依据（路径 / 符号，如 `src/ops_wiki/core/app.py::_enforce_api_key_read_only`）；没有仓库依据的内容必须标注「架构提案 / 待验证」，不得写成既定事实（新项目尤其如此）。
- **明确禁止读取**：`.env`、密钥 / 证书 / 令牌、生产数据库与备份、`data/`、`../prod/data/`、`../bak-lite/`、`imgs/`、`models/`、日志、客户数据，以及当前任务无关的目录（如 `../stock-analyzer`、`../side-hustle`）。除非用户当次明确批准，且只读、最小范围、脱敏。
- **规则 / 文档提案不碰业务代码**：先生成规则、README、目录与模板建议；确认后再按 spec 流程实施业务变更。

### 14.2 规则晋升标准与落位

**只有同时满足以下条件，才可提升为长期规则：**

1. 已经反复出现（P0 / P1 严重风险立即处理，不等次数；但落地为长期规则仍需负责人批准）；
2. 原因是稳定的，不是一次环境问题；
3. 不能由测试、linter、hook 或权限系统更好地解决；
4. 规则是跨任务适用的；
5. 负责人同意保留。

**落位映射（禁止把只需机械检查的规则只写成文档）：**

| 规则类型 | 放置位置 |
|---|---|
| 长期原则 / 不可变约束 | `docs/constitution.md` |
| 每次工作都要知道的短规则 | `AGENTS.md` |
| 模块专用规则 | `.codebuddy/rules/` 或对应 Skill（`.agents/skills/`） |
| 能机械检查的禁止项 | 测试、linter、hook、`scripts/verify.sh` / `scripts/check_docs.py` |
| 关键权限 | sandbox、settings、IAM、网络代理、密钥管理器 |
| 需要审批的动作 | CODEOWNERS 负责人审批 + spec / PR 记录（不修改 GitLab 配置） |

- **MUST**：AI 对阈值触发的问题只生成「修改建议」（说明建议去向与理由），由负责人审批后由人或经明确授权再改规则 / 配置 / 检查脚本。
- **MUST NOT**：绕过负责人直接把观察问题提升为长期规则；删除已记录的观察。

### 14.3 功能拆分、分支与检查点

- **拆分原则**：每个拆分的功能必须能**独立实现、独立测试、独立演示、独立接受**，且差异小到可以审查；每个功能做局部集成，全部完成后再做完整集成。
- **分支 / worktree**：每次只在一个独立分支或 worktree 中完成一个功能，按以下循环：

  1. 建立失败测试或验收证据；
  2. 做最小实现；
  3. 自行运行快速检查并迭代；
  4. 在独立环境运行相关集成测试；
  5. 通过后形成可恢复检查点；
  6. 自动进入下一个功能。

- **失败处理**：
  - 工作量小 → 可直接回到本功能的起点，以该检查点为准；
  - 能继续修且没有扩大范围 → 优先修到通过；
  - 涉及数据、权限或不可逆动作 → **立即停止**并请负责人批准；
  - 连续多次没有产生新证据 → 停止并重新规划。

### 14.4 问题观察 CSV（`docs/observations.csv`）

- 每个拆分功能完成后，AI 必须复盘并将遇到的问题记录到公共集中文件 `docs/observations.csv`；内容必须脱敏（不含密钥、客户数据、真实邮箱 / 正文 / 客户信息；`evidence` 只写路径、符号或脱敏描述）。
- **字段固定**：`id,first_seen,task_id,fingerprint,severity,occurrences,evidence,status,handled_by,rule_target`
  - `id`：`OBS-NNN`（递增）；`first_seen`：`YYYY-MM-DD`；`task_id`：`TASK-NNN`；
  - `fingerprint`：稳定短 slug，同一问题用同一 fingerprint 归并；
  - `severity`：`P0` / `P1` / `P2` / `P3`；`occurrences`：累计次数（整数）；
  - `evidence`：脱敏证据；`handled_by`：`agent` / `human` / `owner` / `unassigned`；
  - `status`：`open`（观察中）/ `suggested`（AI 已提出修改建议，待负责人审批）/ `promoted`（已落地）/ `closed`（不再适用 / 已修复 / 重复）；
  - `rule_target`：`test` / `linter` / `hook` / `settings` / `sandbox` / `iam` / `module-rule` / `skill` / `agents` / `constitution` / `none`。
- **归并与阈值**：同一问题以 `fingerprint` 归并并累加 `occurrences`；**P0 / P1 立即处理，不等次数**；**P2 / P3 同一 fingerprint 累计 ≥ 3 次**视为达到阈值。
- **审批与去向**：达到阈值或 P0 / P1 处理后，AI **只生成修改建议**（写清 `rule_target` 与理由），由负责人审批，不得直接改规则；去向按性质决定：
  - 能机械检查 → 测试 / linter / hook；
  - 权限或数据 → settings / 沙箱 / IAM；
  - 模块专用 → `.codebuddy/rules/` 或 Skill；
  - 属于流程 → Skill；
  - 稳定且跨任务的判断规则 → 短 `AGENTS.md`；
  - 长期原则 → `docs/constitution.md`（走 §12 修订流程）。
- **生命周期**：处理完成后标记 `promoted` 或 `closed`，**不得删除记录**；规则 / 流程类变更的 PR 需说明关联的观察记录编号。
