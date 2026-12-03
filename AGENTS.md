# AGENTS.md —— ops-wiki 开发约束

> **上级文件：** `../AGENTS.md`（全局宪法）。本文件是它在 ops-wiki 的落地细则。
> **冲突时：** 用户当前指令 > `../AGENTS.md` > 本文件 > 现有代码。
> **修订：** 2026-11-17。

---

## 1. 定位

ops-wiki 是**知识与长期记忆的唯一真相源**：账号体系、权限、加密文章、语义检索。
对外只向机器调用方（ai-coach）提供**只读 API**；写入只能由用户经 Web 界面完成。

**绝对规则：API 调用只拥有只读权限。任何让 API 获得写能力的改动都是违规。**

---

## 2. 技术栈与路径（已确认）

| 项 | 约定 |
|---|---|
| 运行环境 | **conda `wiki`**（Python 3.12）；启动 `./run.sh start|stop|restart|status` |
| 后端 | Flask 3 + Flask-SQLAlchemy 3 + Flask-Login |
| 存储 | SQLite（WAL）：`../bak-lite/db/ops-wiki/wiki.sqlite`；图片 `../bak-lite/imgs/ops-wiki/` |
| 语义检索 | sqlite-vec + 本地 Qwen3-Embedding-0.6B（CPU，1024 维），模型在 `~/Documents/modelscope/qwen/embedding` |
| 内容加密 | AES-256-GCM + RSA-2048；article 自动加密；锁定文章排除出检索 |
| 端口 | 5100；**只绑定 `127.0.0.1`**；公网访问只允许经 cloudflared 快速隧道，**禁止直接监听 `0.0.0.0` 或路由器端口转发** |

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
  - 已开启**文档保护**（`node.api_hidden`）的节点及其整棵子树：列表隐藏、详情 403、标题/语义检索排除；
  - **锁定文章**：详情 403、标题/语义检索排除（语义索引本就跳过锁定文章）；
  - Web 端（Session）不受以上限制，所有者仍可正常读写。
- 文档保护开关：右键菜单「文档保护」（仅所有者可见），`PUT /api/nodes/{id}` `{"api_hidden": bool}`。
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
8. Session 登录路径不受影响（登录后读写正常，受保护文档会话可读）。

---

## 4. 工程约束

- 修改必须保持：内容加密、权限过滤、锁定文章排除、i18n 出口翻译、Session 登录兼容。
- 新增中文文案必须同步 `services/i18n.py` 的 `EN` 字典，并通过 `python scripts/check_i18n.py`。
- 新增表用 SQLAlchemy 模型 + `db.create_all()`；旧库补列走 `core/app.py::_migrate_schema()` 模式。
- 数据文件（`../bak-lite/`）不进 Git；`.env` / 密钥不进 Git。
- 配置集中在 `core/config.py`；模型路径支持环境变量覆盖。

### 4.1 公网访问安全基线（2026-11-30 起）

- 运行方式：`run.sh` 默认 gunicorn **单 worker** + gthread 8 线程，只监听 `127.0.0.1:5100`；公网只经 `./cloudflared` 快速隧道。
- `.env` 必须由 `scripts/init_security_env.py` 生成，至少包含 `OPS_WIKI_SECRET_KEY`；**禁止**在源码里恢复固定 SECRET_KEY 兜底。`OPS_WIKI_TOTP_SECRET` 为可选，留空即关闭 2FA（当前部署按用户决定关闭）。
- 公开注册默认关闭（`OPS_WIKI_ALLOW_REGISTRATION=0`）；新增用户/重置密码只用本机 `scripts/manage_users.py`。空库首次初始化必须提供 `OPS_WIKI_SETUP_TOKEN`。
- 登录 = 密码 + 可选 TOTP；失败限流（IP 20/5min、邮箱 10/15min）、会话 `Secure/HttpOnly/SameSite=Lax`、12 小时过期、停用账号即时失效。若启用 TOTP，必须先在本地把 `otpauth://` 加入 Authenticator，再开启；禁止在用户无法取得密钥时远程开启。
- 所有非 GET 请求必须经过同源 `Origin`/`Referer` 校验；安全响应头（CSP `script-src 'self'`、`nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`）不得移除。
- 上传：`MAX_CONTENT_LENGTH=64MB`、图片 ≤20MB、按魔数识别格式；图片文件名必须用 `secrets` 生成。
- Mermaid 必须保持 `securityLevel: 'antiscript'`（或更严格）并过 DOMPurify；DOMPurify 缺失时预览必须 fail closed。
- 数据权限：创建/移动/批量导入只能挂到自己的节点下；删除含他人子节点的父节点必须拒绝；API Key 的标题/语义检索必须按完整祖先链排除 `api_hidden` 子树。
- 回归：修改认证/安全头/权限代码后，必须重跑 `scripts/check_i18n.py`、API Key 只读 8 项、限流/CSRF/安全头/上传/权限隔离测试；如启用 TOTP，再跑 TOTP 登录回归。

---

## 5. 文档与遗留

- 本项目内**不新增文档**；仅维护 `README.md`（含 API Key 用法）与本文件。
- 开发过程记录写 `../docs/开发过程/<主题>/`；里程碑/亮点分享写 `../docs/技术分享/`（分章节）。
- `README.md` / `README.en.md` 中仍有作者机器的 Linux 示例路径，属历史文档，修改代码时不必顺手改文档路径，除非用户要求。

---

## 6. 红线

- ❌ 给 API Key 增加任何写能力或写白名单；移除/削弱只读守卫。
- ❌ 让 API 读取受文档保护的节点/子树或锁定文章内容。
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
- ❌ 直接监听 `0.0.0.0`、做路由器端口转发，或绕过 cloudflared 暴露 5100。
- ❌ 移除/削弱登录限流、CSRF 同源校验、安全响应头、上传大小/魔数校验；如启用 TOTP，也不得削弱 TOTP。
- ❌ 重新开启公开注册而不要求 `OPS_WIKI_SETUP_TOKEN` 并做限流。
- ❌ 允许创建/移动/批量导入挂到他人节点下，或让 API 检索泄露 `api_hidden` 子树的子节点。
- ❌ 伪造验证结果。
