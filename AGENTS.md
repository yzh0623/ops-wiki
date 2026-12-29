# AGENTS.md —— ops-wiki 开发约束

> **上级文件：** `../AGENTS.md`（全局宪法）。本文件是它在 ops-wiki 的落地细则。
> **冲突时：** 用户当前指令 > `../AGENTS.md` > 本文件 > 现有代码。
> **修订：** 2026-12-11（账号闭环 / 富文本编辑 Vditor / 设计基线）。

---

## 1. 定位

ops-wiki 是**知识与长期记忆的唯一真相源**：账号体系、权限、加密文章、语义检索。
对外只向机器调用方（ai-coach）提供**只读 API**；写入只能由用户经 Web 界面完成。

**绝对规则：API 调用只拥有只读权限。任何让 API 获得写能力的改动都是违规。**

---

## 2. 技术栈与路径（已确认）

| 项 | 约定 |
|---|---|
| 运行环境 | Python 3.10–3.12（推荐 3.12；可用 conda `wiki` 或自动 `.venv`）；启动 `./run.sh start|stop|restart|status|setup|model|python` |
| 后端 | Flask 3 + Flask-SQLAlchemy 3 + Flask-Login |
| 存储 | SQLite（WAL）：`<OPS_WIKI_DATA_DIR>/db/wiki.sqlite`；图片 `<OPS_WIKI_DATA_DIR>/imgs/`（当前生产 `OPS_WIKI_DATA_DIR=/home/ubuntu/prod/data/ops-wiki`，默认 `./data`） |
| 语义检索 | sqlite-vec + 本地 1024 维 embedding（默认 Qwen3-Embedding-0.6B，CPU），模型目录由 `OPS_WIKI_EMBED_MODEL` 指定，默认 `<DATA_DIR>/models/embedding`（`./run.sh model` 下载） |
| 内容加密 | AES-256-GCM + RSA-2048；article 自动加密；锁定文章排除出检索 |
| 前端 | 原生 JS（无框架/无构建）；**编辑面 = 本地化 Vditor 3.10.8（IR 富文本，MIT）**；**只读面 = 自研分块渲染**（marked/KaTeX/DOMPurify/Mermaid）；账号下拉 + Ink & Paper 设计令牌 |
| 端口 | 5100；监听地址由 `.env` 的 `OPS_WIKI_HOST` 决定，当前生产为 `0.0.0.0:5100`（家庭网络直连，用户明确配置，禁止改回 `127.0.0.1`）。外网暴露的安全边界由云安全组 / 强口令 / 可选 HTTPS 反代承担；如需调整绑定地址，先问用户 |

---

## 3. API Key 只读体系（已实现，禁止削弱）

组成（改动前先读代码）：

| 文件 | 职责 |
|---|---|
| `src/ops_wiki/models/models.py` | `ApiKey` 模型（只存 sha256 哈希 + 前缀 + 状态 + 过期/最后使用时间） |
| `src/ops_wiki/services/api_key.py` | 生成 / 提取（`X-API-Key` 或 `Authorization: Bearer`）/ 校验 |
| `src/ops_wiki/core/app.py` | `request_loader` 接入 Flask-Login；`before_request` 全局只读守卫 |
| `scripts/manage_api_key.py` | 创建 / 列表 / 吊销（明文只在创建时显示一次） |

**只读守卫语义：**

- 携带 API Key 的 `POST / PUT / DELETE / PATCH` 一律 `403 {"error": "API keys are read-only"}`。
- `GET / HEAD / OPTIONS` 放行，权限按 Key 所属用户的节点权限过滤（所有者 + 被授权节点）。
- **文档不可读范围（API 视角）：**
  - 已开启**文档保护**（`node.api_hidden`）的节点及其整棵子树：列表隐藏、详情 403、标题/语义检索排除、索引事件与图片读取排除；
  - **锁定文章**：详情 403、标题/语义检索排除（语义索引本就跳过锁定文章）；
  - Web 端（Session）：受保护子树**仅所有者**可在界面正常读写；非所有者即使有历史授权也不可见、不可读。
- 文档保护开关：右键菜单「文档保护」（仅所有者可见），`PUT /api/nodes/{id}` `{"api_hidden": bool}`。
- **文档保护（最高保密）约束**：`services/protection.py` 统一按完整祖先链判定；开启保护或移入受保护子树时自动收回该子树全部授权，启动时清理历史遗留授权；受保护子树禁止分享 / 批量授权 / 转让（递归转让不得包含受保护子节点），撤销授权仍放行。
- **禁止**：删除守卫、给守卫开白名单、给 API Key 增加写能力、在守卫前提前返回。
- **禁止**：明文 Key 落库、落日志、落前端、进 Git；校验失败与命中都不得泄露 Key 信息。

修改守卫、鉴权或文档保护代码后，必须回归以下用例（curl 实测）：

1. 带 Key `GET /api/auth/me` → 200 且返回所属用户。
2. 带 Key `GET /api/nodes?flat=true` → 200，且不含受保护子树节点。
3. 带 Key `GET /api/nodes/{受保护id}` → 403（protected）；`GET /api/nodes/{锁定文章id}` → 403（locked）。
4. 带 Key `GET /api/nodes/search?q=` → 不含受保护节点与锁定文章。
5. 带 Key `GET /api/nodes/semantic-search?q=` → 不含受保护节点。
6. 带 Key `POST/PUT/DELETE` 任意接口 → 403。
7. 不带 Key `GET` → 401；带无效 Key → 401。
8. Session 登录路径不受影响：所有者可正常读写受保护文档；非所有者不可见、不可读（404 / 列表与检索排除）。
9. 受保护节点（含受保护子树内节点）：分享、批量授权、转让一律 403；撤销授权仍允许。

**每用户默认 Key（2026-12-10 起）：**

- 建号即预置 `default` Key（`services/users.py::provision_user` → `api_key.ensure_default_key`），启动时给存量用户补齐；**仍只存哈希**，明文仅在用户自助轮换时返回一次（`POST /api/auth/api-key/regenerate`，限流 5/h）。
- `GET /api/auth/api-key` 只返回本人前缀/时间；管理端用户列表只给 `has_api_key` 布尔。**禁止**任何接口返回他人 Key 材料，**禁止**为了“可随时查看”给 Key 增加明文存储。

---

## 4. 工程约束

- 修改必须保持：内容加密、权限过滤、锁定文章排除、i18n 出口翻译、Session 登录兼容。
- 新增中文文案必须同步 `services/i18n.py` 的 `EN` 字典，并通过 `python scripts/check_i18n.py`。
- 新增表用 SQLAlchemy 模型 + `db.create_all()`；旧库补列走 `core/app.py::_migrate_schema()` 模式。
- 数据文件（`../bak-lite/`）不进 Git；`.env` / 密钥不进 Git。
- 用户可调配置集中在根目录 `.env`（模板 `.env.example`，首次启动自动生成）；`core/config.py` 只负责读取与默认值；模型路径支持环境变量覆盖。

### 4.1 公网访问安全基线（2026-11-30 起）

- 运行方式：`run.sh` 默认 gunicorn **单 worker** + gthread 8 线程；监听地址取自 `OPS_WIKI_HOST`（代码默认 `127.0.0.1`，**当前云部署按用户要求为 `0.0.0.0:5100`**）。改动绑定地址前必须得到用户确认。
- `.env` 必须由 `scripts/init_security_env.py` 生成，至少包含 `OPS_WIKI_SECRET_KEY`；**禁止**在源码里恢复固定 SECRET_KEY 兜底。
- 公开注册默认关闭（`OPS_WIKI_ALLOW_REGISTRATION=0`）；新增用户/重置密码只用本机 `scripts/manage_users.py`。空库首次初始化必须提供 `OPS_WIKI_SETUP_TOKEN`。
- 登录 = 邮箱（或 `admin` 别名）+ 密码；失败限流（IP 20/5min、邮箱 10/15min）、会话 `Secure/HttpOnly/SameSite=Lax`、12 小时过期、停用账号即时失效。
- 所有非 GET 请求必须经过同源 `Origin`/`Referer` 校验；安全响应头（CSP `script-src 'self'`、`nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`）不得移除。
- 上传：`MAX_CONTENT_LENGTH=64MB`、图片 ≤20MB、按魔数识别格式；图片文件名必须用 `secrets` 生成。
- Mermaid 必须保持 `securityLevel: 'antiscript'`（或更严格）并过 DOMPurify；DOMPurify 缺失时预览必须 fail closed。
- 数据权限：创建/移动/批量导入只能挂到自己的节点下；删除含他人子节点的父节点必须拒绝；API Key 的标题/语义检索必须按完整祖先链排除 `api_hidden` 子树。
- 回归：修改认证/安全头/权限代码后，必须重跑 `scripts/check_i18n.py`、API Key 只读 8 项、限流/CSRF/安全头/上传/权限隔离测试。

### 4.2 账号体系基线（2026-12-10 起）

**数据模型**

- `user` 新增 `must_change_password`（初始密码标记）、`last_login_at`；旧库由 `_migrate_schema()` 补列。
- 引导管理员是**唯一允许空邮箱**的账号（`email=''` 哨兵）；普通账号邮箱必填且唯一（大小写不敏感查重）。

**引导与建号**

- `core/app.py::_bootstrap_admin()`：无 `is_admin=True` 用户时创建 `admin / 123456`（昵称「管理员」、强制改密、RSA 密钥对、预置 API Key），日志告警；幂等。每次启动为所有用户补齐 `default` API Key。
- 建号**必须**走 `services/users.py::provision_user()`（统一密码哈希、RSA 密钥对、`must_change_password`、API Key）；禁止在别处手写 `User(...)` + `set_password` 绕过。
- 初始密码常量只有 `services/users.py::DEFAULT_PASSWORD`（`123456`）一处。

**登录与改密**

- 登录标识：邮箱（大小写不敏感）或 `admin` 别名；别名只命中 `is_admin=True AND email=''`，**管理员绑定邮箱后别名自动失效**。未知账号仍跑 dummy scrypt，错误文案统一。
- 邮箱绑定后**不可解绑**，只能由管理员换绑（`PUT /api/admin/users/{id}`）；任何人不可清空自己的邮箱。
- 强制改密：前端 `#force-change-overlay`（不可关闭）+ 后端全局守卫 `core/app.py::_enforce_initial_password_change()`——`must_change_password` 会话只放行 `auth.change_password` / `auth.logout` / `auth.login`，其余非 GET 一律 403。**禁止**删除或加白名单。
- 新密码策略：≥`MIN_PASSWORD_LENGTH`（12），且不得等于初始密码 / 当前密码 / 账号或邮箱；改密限流 10/15min。

**管理员与用户管理**

- `POST /api/admin/users` 建号（邮箱必填、小写归一、初始密码、预置 Key）；`PUT /api/admin/users/{id}` 改昵称/邮箱/`is_admin`；`POST .../reset-password` 重置为初始密码并强制改密。
- 角色规则：**不能取消自己的管理员**；**未绑定邮箱的管理员不能取消**（会锁死账号）；不能重置自己的密码；不能停用自己。
- 公开注册保持关闭（`ALLOW_REGISTRATION=0`）；网页「新建用户」走管理端接口，不开放注册。

**回归**

- 后端 90 项 + 浏览器 30 项（临时空库 + Playwright 的一次性脚本，未纳入仓库）。至少覆盖：引导弹窗只出现到首登、别名绑定后失效、邮箱不可解绑、重置后强制改密、初始密码写拦截 403、角色指派/收回、停用后 Session 与 Key 立即失效。

### 4.3 编辑器架构基线（2026-12-11 起：编辑面 Vditor，只读面分块）

- **唯一存储格式仍是 Markdown**：`#markdown-editor` 是隐藏的源缓存；`WikiEditor.loadContent(nodeId, markdown, grantees, isOwner, locked, unlocked, title, readPosition)` 的第 7 个参数是标题、第 8 个参数是阅读位置（外部 4 处调用点必须同步；内部刷新可省略，走本地缓存）。
- **阅读位置**（`reading_position` 表，`(user_id, node_id)` 唯一）：持久化每用户每篇文章的滚动高度；`GET /api/nodes/{id}` 返回 `read_position`，`PUT /api/nodes/{id}/read-position` 仅 Web 会话可写（API Key 403）。切换文章前先 flush 当前文章，渲染完成后恢复到目标文章高度（无记录回 0），用户手动滚动立即取消异步恢复。
- **块模型**：按空行切块（代码围栏、独立 `$$` 行内部不切）；`blocks[]` 即文档；`serializedContent()` 负责序列化（空块丢弃）。编辑器 DOM：`#doc-title-bar > #doc-title-input` + `#html-preview.block-stack > #block-list > .doc-block`。
- **逐块渲染**：`marked → KaTeX 扩展 → DOMPurify → Mermaid`，统一入口 `paintBlock(el, md, html?)`；单块异常只降级该块（`.block-error`），**禁止**回退为整页重渲染。
- **编辑面（所有者）= Vditor IR**：懒加载 `web/static/vendor/vditor/dist/index.min.js`（`cdn: '/static/vendor/vditor'`，禁止 CDN）；`getValue()` 是唯一内容源，`setValue()` 灌入；`input` 事件 → `markDirty` + 600ms 同步回隐藏的 `#markdown-editor`；`after` 回调前只缓存待灌入内容（初始化是异步的）。
- **只读面（非所有者）= 分块渲染**：`marked → KaTeX → DOMPurify → Mermaid`，逐块隔离；`#html-preview` 与 `#vditor-editor` 二选一显示，`body.rich-mode` 控制外层工具栏隐藏。
- **CSP 哈希白名单**：Vditor 用「XHR + 内联注入」加载图标与语言包，`script-src` 只放行 `icons/ant.js`、`i18n/zh_CN.js`、`i18n/en_US.js` 的 sha256；**升级 Vditor 后必须重算并替换**（命令见 README），禁止改用 `unsafe-inline` / `eval`。
- **图片**：Vditor `upload.handler` → `/api/images/upload`；返回值必须是 `{msg, code:0, data:{errFiles, succMap}}`。
- **高亮搜索**只在只读视图可用；编辑态隐藏旧 `#md-toolbar` 的格式化按钮与高亮控件。
- **编辑区布局**：`.rich-editor` 占满标题栏以下的剩余视口高度并随窗口 resize（flex + 100%）；滚动容器是 `pre.vditor-reset`（满高、`padding-bottom` 做呼吸留白），**必须隐藏滚动条**（`scrollbar-width:none` + `::-webkit-scrollbar`），聚焦/选区时底色保持纸面透明、**不得变白**；Vditor 工具栏必须与标题、正文同宽（880px 居中），不得横跨整个编辑区。
- **表格**：单元格就地 `input`，`Enter`/`Tab`/失焦按行映射写回 Markdown（`| … |` 重建），`Esc` 取消；行内 Markdown 用 `marked.parseInline` + DOMPurify。
- **粘贴**：文本 Markdown 走 `insertPastedMarkdown()` 切块渲染（编辑态按光标拆分、非编辑态追加文末）；`Ctrl/⌘+Shift+V` 保留源码；图片仍走上传。
- **安全**：每块渲染结果必须过 DOMPurify；Mermaid 保持 `securityLevel:'antiscript'` 且 SVG 再过 DOMPurify，`htmlLabels:false`（顶层 + `flowchart` 两层）以保证节点文字走 SVG `<text>`（`foreignObject` 内容会被 DOMPurify 清空）；DOMPurify 缺失时 fail closed。**禁止**为修渲染而放宽消毒。
- **保存/自动保存/锁定/分享/高亮**沿用原管线；`performSave()` 前先 `commitActive()`；块内输入即标记 `isDirty`（防止未提交编辑丢失）。
- 非所有者：块不可编辑、标题禁用、只读徽标；`#block-list.is-readonly` 控制光标样式。

### 4.4 前端设计基线（2026-12-10 起）

- 设计语言 **Ink & Paper**：墨蓝 `#14202e`、暖纸 `#faf7f1`、黄铜 `#a9762c`；新增颜色/字号必须走 `style.css` 的 CSS 变量（`--color-*`、`--font-size-*`、`--font-display`），禁止在组件里散落硬编码色值。
- 顶栏只保留「语言胶囊 + 账号胶囊」；账号相关操作（账号、修复图片、用户管理、登出）必须在 `#user-menu` 下拉里（保持 `aria-expanded`、`Esc`/外部点击收起）。**禁止**重新把按钮平铺回顶栏。
- 文案一律走 i18n：`data-i18n*` 或 `I18n.t()`，中英同步；改完跑 `python scripts/check_i18n.py`。
- Toast 固定在顶栏之下（`top: calc(var(--topbar-height) + 12px)`），不得遮挡账号区。

### 4.5 内置 API 文档基线（2026-12-10 起）

- **唯一数据源是 `web/static/api-docs.json`**（中英双语，按 group 分 Tab）：只登记**只读**接口；每个接口必须写清 method / path、请求参数（`in` / `type` / `required` / 说明）、响应示例与字段说明，以及 curl、Python（requests）、Java（HttpClient）三份样例。
- `web/static/js/api_docs.js` 只负责取数与渲染，**不得**把接口文案写死在 JS 里（`check_i18n.py` 会扫中文）；新增的界面 chrome 文案必须中英同步。
- 新增或修改只读接口后，**必须同步 JSON**，否则文档与实现不一致（文档 Tab 与实际接口一一对应）。
- 示例中的 Key 只能用占位值（`owk_your_key_here`），站点地址用运行时 `location.origin`；**禁止**把真实 Key 写进文档、截图或 Git。
- 回归：账号 E2E 已包含文档用例（6 个 Tab、路径可见、curl/Python/Java 样例渲染、语言切换刷新）。

---

## 5. 文档与遗留

- 本项目内**不新增文档**；仅维护 `README.md`（含 API Key 用法）与本文件。
- 开发过程记录写 `../docs/开发过程/<主题>/`；里程碑/亮点分享写 `../docs/技术分享/`（分章节）。
- 2026-12 本轮升级的对应文档：里程碑 `../docs/技术分享/ops-wiki-账号闭环与块级编辑器.md`；过程记录 `../docs/开发过程/ops-wiki/2026-12-10-账号体系闭环与编辑器2.0.md`。
- `README.md` / `README.en.md` 中仍有作者机器的 Linux 示例路径，属历史文档，修改代码时不必顺手改文档路径，除非用户要求。

---

## 6. 红线

- ❌ 给 API Key 增加任何写能力或写白名单；移除/削弱只读守卫。
- ❌ 让 API 读取受文档保护的节点/子树或锁定文章内容。
- ❌ 允许受保护子树被分享 / 批量授权 / 转让，或让非所有者通过历史授权查看受保护内容。
- ❌ 让 API 写入绕过 Web 界面（包括管理接口、导入接口、图片上传）。
- ❌ 修改鉴权/守卫时引入匿名请求 500（守卫内只能用 `current_user.get_id()`，不能用 `.id`）。
- ❌ 明文 Key 落库、落日志、进前端、进 Git。
- ❌ 破坏内容加密、权限过滤、锁定文章排除逻辑。
- ❌ 破坏 Session 登录兼容性。
- ❌ 把语音、会话、面试记录塞进 ops-wiki。
- ❌ 在项目内新增 README/AGENTS 以外的文档。
- ❌ 修改文案不跑 `check_i18n.py`。
- ❌ 把数据文件、密钥、模型提交到 Git。
- ❌ 恢复源码里的固定 SECRET_KEY，或把 `.env` 提交到 Git。
- ❌ 未经用户确认修改监听地址：当前 `0.0.0.0:5100` 是用户明确配置（家庭直连），不得改回 loopback。
- ❌ 移除/削弱登录限流、CSRF 同源校验、安全响应头、上传大小/魔数校验。
- ❌ 重新开启公开注册而不要求 `OPS_WIKI_SETUP_TOKEN` 并做限流。
- ❌ 允许创建/移动/批量导入挂到他人节点下，或让 API 检索泄露 `api_hidden` 子树的子节点。
- ❌ 移除/绕过初始密码写拦截（`_enforce_initial_password_change`），或把强制改密降级为可关闭的前端弹窗。
- ❌ 允许解绑邮箱、允许取消自己的管理员、允许取消未绑定邮箱管理员的角色（否则账号锁死）。
- ❌ 绕过 `provision_user()` 建号（漏掉 RSA 密钥对 / 强制改密标记 / API Key 预置）。
- ❌ 把**只读**逐块渲染回退成整页重渲染，或移除阅读路径的 DOMPurify / Mermaid 消毒 / DOMPurify 缺失时的 fail closed。
- ❌ 从 CDN 引入 Vditor（必须本地 vendor），或移除 CSP 里的三个 sha256 哈希、改用 `unsafe-inline`/`eval`。
- ❌ 通过任何接口把 API Key 明文返回给非本人（包括管理端列表、日志、前端缓存）。
- ❌ 在 API 文档（JSON / 界面 / README）里宣称可写能力，或文档所列接口与实际权限不一致；❌ 把真实 API Key 写进示例、截图或仓库。
- ❌ 在顶栏恢复多个并列操作按钮，或绕过设计令牌散落硬编码配色。
- ❌ 伪造验证结果。
