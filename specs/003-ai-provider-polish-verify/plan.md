# 实施计划：AI 供应商配置与全文润色 / 校验 / 选中润色

- **Spec**：`specs/003-ai-provider-polish-verify/spec.md`（同目录）
- **作者**：项目负责人 / AI 执行
- **日期**：2026-12-30
- **状态**：实施中
- **关联 ADR**：拟新增 `docs/adr/0012-ai-provider-polish-verify.md`

## 1. 宪法合规检查

- [x] 未削弱只读 API Key 守卫；AI 接口明确拒绝 API Key（GET 也拒绝）
- [x] 未破坏文档保护 / 锁定文章 / 内容加密；AI 仅所有者未锁定节点可用
- [x] 未削弱 CSRF / 安全响应头 / CSP / 限流 / 上传校验 / 消毒 / SSRF；AI 输出过 DOMPurify
- [x] 未放宽 CSP；不引入 CDN / 外部字体
- [x] 新增中文提示同步 `services/i18n.py` EN/PATTERNS + 前端 i18n 字典
- [x] 未提交 `.env` / 密钥 / 数据 / 模型 / 真实令牌；API Key 加密存储不回显
- [x] 已识别文档同步（宪法 §13.2、架构、ADR 0012、README、rules、observations.csv）
- [x] 只使用当前任务必要文件与真实证据；未读取 `.env` / 生产数据 / 无关目录
- [x] 架构事实已标注文件依据；无依据假设标注「待验证」
- [x] 已识别本次需求即负责人对第三方 AI / 搜索调用与 `openai` 依赖的批准
- [x] 本阶段是功能实现（已明确授权），非规则提案阶段

## 2. 影响范围

### 2.0 架构事实与证据

| 事实 / 假设 | 文件依据 | 状态 |
|---|---|---|
| 账号模型 / RSA 密钥对 | `src/ops_wiki/models/models.py::User`、`services/users.py::provision_user` | 已验证 |
| 混合加密工具 | `src/ops_wiki/services/crypto.py` | 已验证 |
| 只读守卫 / 路由注册 / 建表 | `src/ops_wiki/core/app.py` | 已验证 |
| 编辑区 / Vditor / 块模型 / 保存 | `web/static/js/editor.js` | 已验证 |
| 工具栏 / 账号菜单 / 弹窗 DOM | `web/templates/index.html` | 已验证 |
| 账号初始化与菜单逻辑 | `web/static/js/auth.js` | 已验证 |
| i18n 字典与后端翻译出口 | `web/static/js/i18n.js`、`services/i18n.py` | 已验证 |
| Bing 搜索结果 HTML 可解析 | 当前环境 `cn.bing.com` 实测 | 已验证 |
| OpenAI SDK 调用兼容 | `openai==3.76.1` | 待测试（mock 客户端） |

### 2.1 文件清单

| 文件 | 变更类型 | 说明 |
|---|---|---|
| `src/ops_wiki/models/models.py` | 修改 | 新增 `AiProviderConfig` 模型 |
| `src/ops_wiki/models/__init__.py` | 修改 | 导出新模型 |
| `src/ops_wiki/services/ai_provider.py` | 新增 | 配置加密存取、URL/字段校验、OpenAI SDK 调用、润色/校验/引用重排、选中润色 |
| `src/ops_wiki/services/web_search.py` | 新增 | Bing HTML 搜索（超时 / 大小 / 解析 / 去重） |
| `src/ops_wiki/routes/ai.py` | 新增 | `/api/ai/config`、`/api/ai/polish`、`/api/ai/verify`、`/api/ai/polish-selection` |
| `src/ops_wiki/core/app.py` | 修改 | 注册 `ai_bp` 蓝图 |
| `src/ops_wiki/services/i18n.py` | 修改 | 新增中文消息 EN 翻译 |
| `scripts/check_i18n.py` | 修改 | 扫描 `routes/ai.py` |
| `requirements.txt` | 修改 | 新增 `openai==3.76.1` |
| `web/templates/index.html` | 修改 | AI 工具条按钮 / AI 设置弹窗 / 分屏容器 / 选区菜单 / 加载 ai.js |
| `web/static/js/ai.js` | 新增 | AI 设置、分屏润色/校验、虚线映射、应用/取消、云朵气泡 |
| `web/static/js/editor.js` | 修改 | 暴露 AI 所需编辑接口、内容替换、保存与状态通知 |
| `web/static/js/auth.js` | 修改 | 登录/会话恢复后刷新 AI 配置，登出重置 AI 状态 |
| `web/static/js/i18n.js` | 修改 | 新增 en/zh 文案 key |
| `web/static/css/style.css` | 修改 | 工具条 AI 按钮、分屏、虚线 SVG、块操作、云朵气泡样式（设计令牌） |
| `tests/conftest.py` | 修改 | 清理新表、重置 AI 限流器 |
| `tests/test_ai.py`、`tests/test_web_search.py` | 新增 | 配置加密隔离、接口权限、润色/校验/引用、搜索解析 |
| 文档 | 修改 | 宪法 §13.2 / AGENTS / 架构 / README / rules / ADR 0012 / observations |

### 2.2 数据模型与迁移

- 新表 `ai_provider_config` 由 `db.create_all()` 自动创建，无需旧库补列；`user_id` 唯一且 FK cascade。
- 回滚：删除模型/表即可，不影响既有表；配置丢失仅需用户重新填写。

### 2.3 接口契约

- 新增 Web 会话接口（不进入只读 API 文档）：
  - `GET /api/ai/config`
  - `PUT /api/ai/config` `{url, apikey?, model, max_tokens}`
  - `POST /api/ai/polish` `{node_id, blocks: string[]}` → `{items:[{index, original, revised}]}`
  - `POST /api/ai/verify` `{node_id, blocks: string[]}` → `{items, evidence, evidence_markdown}`
  - `POST /api/ai/polish-selection` `{node_id, text}` → `{text}`
- 只读 API 契约不变（AI 接口拒绝 API Key）。

### 2.4 前端与 i18n

- 涉及 `ai.js`、`editor.js`、`auth.js`、`index.html`、`style.css`、`i18n.js`。
- 新 UI 文案全部走 `data-i18n` / `I18n.t()`；中英 key 同步。

### 2.5 功能拆分与分支计划

| 拆分功能 | 独立验收标准 | 分支 / worktree | 失败测试 / 验收证据 | 独立集成环境 | 检查点 / 回滚 |
|---|---|---|---|---|---|
| F1 后端配置模型与加密 API | 配置 CRUD、加密、回显保护、403/400 | 当前工作分支 | `tests/test_ai.py` 配置用例 | 临时 SQLite | 回滚模型/路由 |
| F2 后端润色 / 校验 / 搜索 / 选中润色 | mock OpenAI + mock 搜索，引用重排正确 | 当前工作分支 | `tests/test_ai.py`、`test_web_search.py` | 临时 SQLite | 回滚服务/路由 |
| F3 前端 AI 设置与分屏润色/校验 | 页面结构、按钮显示、分屏、虚线、应用/取消、JS 语法 | 当前工作分支 | `node --check` + 代码审查 + 前端断言测试 | 测试客户端 / 静态检查 | 回滚 ai.js/HTML/CSS |
| F4 选中文字右键云朵润色 | 右键菜单、浮层、跟随滚动、应用/取消 | 当前工作分支 | `node --check` + 代码审查 + 静态断言 | 同上 | 回滚 ai.js/CSS |
| F5 文档与门禁收尾 | verify.sh + pytest + check_i18n + check_docs + node check | 当前工作分支 | 实际命令输出 | 本地 | 回滚文档 |

## 3. 技术方案

### 3.1 后端

- `AiProviderConfig`：`user_id` unique FK cascade、`url`、`api_key_ciphertext`、`api_key_wrapped`、`model`、`max_tokens`、`updated_at`。
- 加密：`crypto.encrypt_content(apikey, user.rsa_public_key)` 得密文 + 包裹 AES key；解密使用 `user.rsa_private_key`。
- `ai_provider.py`：
  - `validate_url`（http/https、无 userinfo、`_host_is_public`）；`save_config`（首次 key 必填；留空保留）；`public_config`（不回显明文）。
  - `_get_client` 懒加载 `OpenAI(base_url=url, api_key=decrypted, timeout=90, max_retries=0)`；`_call_chat_json` 调 `chat.completions.create(model, messages, max_tokens)` 并解析 JSON（容忍代码围栏/首尾对象）。
  - `polish_blocks`：按输入块索引逐块润色，返回完整映射；空块跳过。
  - `verify_blocks`：LLM 生成 queries → `web_search.search_web` → 汇总去重 sources → LLM 修订输出 `[[Sx]]` tokens 或 `sources` 字段 → 后端按首次出现重排 `E1…`，生成 `evidence` 与 `evidence_markdown`。
  - `polish_selection`：返回 `{text}`。
- `web_search.py`：请求 `https://cn.bing.com/search?q=...`，浏览器 UA、超时 (5,12)、最多 1.5MB、检查状态/公网主机；正则/HTML 清洗解析 `b_algo` 的标题/链接/摘要，去重、最多返回 limit 条。
- `routes/ai.py`：会话保护、拒绝 API Key、所有者/未锁定校验、块/文本校验、限流 10/min→429 + Retry-After、错误映射 400/403/429/502 与 i18n。
- `i18n.py`：新增所有中文错误/成功文案的 EN 映射。

### 3.2 前端

- `editor.js` 暴露：`getContent`、`splitBlocks`、`getAiState`、`renderReadonlyBlock`、`renderMarkdownHtml`、`applyAiBlock`、`appendAiEvidence`、`notifyExternalAiEdit`、`replaceSelectionFallback`；在 `loadContent` / `showPlaceholder` 调用 `AI.onEditorStateChange()`。
- `ai.js`：
  - 配置读取/显示按钮/设置弹窗；
  - 全文操作：获取 blocks → 分屏 loading → 渲染左侧原文块、右侧结果块（含证据块）→ SVG 虚线映射（滚动/缩放重算）→ 每块「取消/应用」→ 应用调用 editor 接口自动保存 → 全处理完关闭分屏；
  - 选中润色：editor 区 `contextmenu` 检测选区并显示菜单项；请求后创建 `position:fixed` 云朵气泡（优先选区下方/上方，避免遮挡）；监听滚动/缩放重算位置；应用用 Range/`execCommand` 替换并同步保存，失败回退 Markdown 文本替换；取消关闭。
  - 所有 LLM 返回渲染经 `WikiEditor.renderMarkdownHtml`（marked + DOMPurify fail closed）。
- `index.html` / `style.css`：新增 DOM 与样式，使用 Ink & Paper 令牌与现有阴影变量。

### 3.3 数据与迁移

- 新表仅 `db.create_all()`；不迁移旧表；测试清理列表加入新表。

### 3.4 安全与权限

- 所有 `/api/ai/*` 拒绝 API Key；动作限流、URL 公网校验、输入上限、不日志密钥、响应不回显密钥；LLM 输出消毒；搜索固定域名与大小/超时校验。

## 4. 实施步骤

1. 模型 / 服务 / 路由 / i18n / check_i18n 更新。
2. 前端编辑器接口 / ai.js / HTML / CSS / i18n / auth 钩子。
3. 自动化测试（mock OpenAI 与搜索，禁止真实外部请求）。
4. 文档、ADR、spec 状态、observations 更新。
5. 运行 pytest、verify.sh、check_i18n、Node 语法检查并修复。

## 5. 测试与回归计划

| 类型 | 用例 / 命令 | 预期 |
|---|---|---|
| 必跑门禁 | `./scripts/verify.sh` | 全部通过 |
| 自动化测试 | `python3 -m pytest` | 通过（新增 AI / 搜索测试） |
| i18n | `./run.sh python scripts/check_i18n.py` | 通过 |
| 文档 | `./run.sh python scripts/check_docs.py` | 通过 |
| JS 语法 | `node --check web/static/js/ai.js ...` | 通过 |
| 安全回归 | API Key 写/读 AI 接口 403；非所有者/锁定 403；限流 429；明文密钥不落库/不回显 | 通过（自动化覆盖） |
| 前端交互 | 分屏、虚线、应用/取消、云朵气泡跟随滚动、自动保存 | 代码审查 + 人工浏览器验证（环境无浏览器自动化） |

## 6. 文档同步清单

- [x] `docs/constitution.md`：§13.2 外部依赖表新增 AI 供应商与 Bing 搜索；版本/修订历史
- [x] `docs/adr/0012-ai-provider-polish-verify.md`
- [x] `docs/architecture.md`：模型 / 路由 / 服务 / 前端模块 / 外部依赖 / 测试现状 / ADR 索引
- [x] `README.md` / `README.en.md`：AI 功能与配置说明
- [x] `AGENTS.md`：项目事实速览 / 安全短规则 / 版本记录
- [x] `.codebuddy/rules/`、Skill：AI 模块规则
- [x] `docs/observations.csv`：复盘记录

## 7. 风险与回滚

| 风险 | 概率 / 影响 | 缓解 | 回滚 |
|---|---|---|---|
| LLM 输出非 JSON / 缺块 | 中 / 中 | 容错解析、缺块回退原文、返回 502 不动原文 | 重试或用户手改 |
| Bing 页面结构变化 / 网络失败 | 中 / 中 | 固定解析器、错误提示、测试样本；后续可替换搜索源 | 功能降级报错，不影响其他功能 |
| 选区 DOM 替换与 Vditor 状态不同步 | 中 / 中 | `execCommand` + input 事件 + `vditor.getValue()` 同步 + Markdown 回退替换 | 回退文本替换 |
| API Key 泄露 | 低 / 高 | RSA 加密存储、不回显、不日志；测试断言 | 用户重填密钥 |
| 同步等待超时 | 中 / 中 | OpenAI 超时/重试控制、前端 loading、输入上限 | 重试；后续可改流式 |

## 8. 待决问题

无。
