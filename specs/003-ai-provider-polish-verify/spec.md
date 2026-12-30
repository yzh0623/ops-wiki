# 特性规格：AI 供应商配置与全文润色 / 校验 / 选中润色

- **编号**：003
- **状态**：已实现
- **作者**：项目负责人 / AI 执行
- **创建日期**：2026-12-30
- **更新日期**：2026-12-30
- **关联 ADR**：`docs/adr/0012-ai-provider-polish-verify.md`

## 1. 背景与问题

- 需要为每个租户（当前系统无独立租户模型，按现有 `user` 账号隔离：每个用户一条配置）保存 AI 供应商字段：`url`、`apikey`、`model`、`max_tokens`，并通过 OpenAI SDK 以这些参数调用 OpenAI 兼容推理接口。
- 配置完成后，编辑区需要提供三类能力：
  1. **全文润色**：工具条右侧按钮；编辑区分屏左原文 / 右润色结果；右侧段落块与左侧原文段落用虚线连接；每块右下「取消 / 应用」；应用写入原文并自动保存。
  2. **全文校验**：同样分屏与逐块交互；LLM 拆解文章并触发互联网搜索，对不正确内容修订；文中标注联网搜索数据源按本文重排序的引用编码（如 `[E1]`），文末罗列证据清单。
  3. **选中文字 AI 润色**：编辑区内选中文字后右键「AI 润色」；结果以带阴影的云朵浮动气泡显示，不遮挡选中文字；滚动时跟随选中文字移动；「应用」替换选区并自动保存，「取消」关闭。
- 当前配置只有四个字段，没有独立搜索服务字段；因此全文校验的互联网搜索由后端调用公开 Bing 网页搜索（无需额外 Key）实现，检索结果交给用户配置的 LLM 修订；后续可扩展其他搜索源。

### 1.1 事实、证据与假设

| 类型 | 描述 | 证据 | 验证状态 |
|---|---|---|---|
| 既有事实 | 当前无租户模型，账号隔离实体为 `user` | `src/ops_wiki/models/models.py::User` | 已验证 |
| 既有事实 | 账号具备 RSA 密钥对，可复用 `crypto.encrypt_content/decrypt_content` 加密敏感字段 | `src/ops_wiki/services/crypto.py`、`services/users.py::provision_user` | 已验证 |
| 既有事实 | 所有者编辑面为 Vditor IR；助手 API 位于 `WikiEditor` 内部闭包 | `web/static/js/editor.js`、`web/templates/index.html` | 已验证 |
| 既有事实 | 全局只读守卫拦截 API Key 写请求；图片路由额外拒绝 API Key 读 | `src/ops_wiki/core/app.py::_enforce_api_key_read_only` | 已验证 |
| 既有事实 | 唯一建表方式 `db.create_all()`；新表随模型自动创建 | `src/ops_wiki/core/app.py`、`models/models.py` | 已验证 |
| 假设 | OpenAI SDK 兼容 `base_url` + `chat.completions.create`；`max_tokens` 传给接口 | `openai==3.76.1` | 待测试（通过 mock 客户端验证调用参数） |
| 假设 | 生产环境可访问 `cn.bing.com` 搜索页面（当前测试可达） | 实测 HTTP 200 且可解析 | 已验证（当前环境） |

## 2. 目标与非目标

### 2.1 目标

- 用户级 AI 配置持久化：`url`、`apikey`（加密存储、不回显明文）、`model`、`max_tokens`；提供 Web 会话专用 `GET/PUT /api/ai/config`。
- 后端通过 OpenAI SDK 调用配置服务，提供 `POST /api/ai/polish`、`/api/ai/verify`、`/api/ai/polish-selection`；统一限流、超时、输入长度限制、URL 安全校验与中文可翻译错误。
- 编辑区 UI：工具条右侧「全文润色」「全文校验」（仅配置完整且当前文章可编辑时显示）；账号菜单「AI 设置」弹窗；分屏对比 + 虚线映射 + 逐块应用/取消；选中文字右键「AI 润色」浮动云朵气泡并随滚动跟随。
- 全文校验引用体系：后端把联网搜索结果按首次引用顺序重排为 `E1`、`E2`…，文中内联 `[E1]`，返回证据清单 Markdown 块（文末应用）。
- 自动化测试覆盖配置加密/隔离、权限拒绝、润色/校验/引用重排、搜索解析、输入校验；更新文档 / ADR / observations。

### 2.2 非目标

- 不引入独立租户实体（沿用现有 user 账号）。
- 不新增只读 API 文档接口（AI 功能仅 Web 会话使用，API Key 禁止）。
- 不实现流式输出（本轮使用同步请求 + 明确加载态）。
- 不接入独立付费搜索 API（当前用公开 Bing 网页搜索；后续按需替换）。
- 不改动现有 Vditor 编辑/自动保存/文档保护/只读 API 守卫语义。

## 3. 用户与使用场景

| 角色 | 场景 | 期望结果 |
|---|---|---|
| 已登录用户（租户） | 账号菜单 → AI 设置 → 保存 URL / API Key / Model / Max tokens | 保存成功；API Key 不回显明文，库内为密文 |
| 未配置 AI 的用户 | 打开编辑区 | 工具条不显示全文润色/校验；右键不出现 AI 润色项 |
| 已配置所有者 | 点击全文润色 | 编辑区分屏；右侧生成每段润色块，虚线指向对应原文块；可逐块应用/取消 |
| 已配置所有者 | 点击全文校验 | 分屏显示校验修订与 `[E#]` 引用编码；文末证据清单块可应用；逐块应用/取消 |
| 已配置所有者 | 选中文字后右键 → AI 润色 | 云朵浮动气泡显示润色结果；滚动跟随；应用替换选区并自动保存；取消关闭 |
| 非所有者 / 锁定文章 / API Key | 调用 AI 接口 | 403 拒绝（API Key GET 与所有写操作均拒绝） |
| 其他用户 | 读取/覆盖 AI 配置 | 各自独立，互不可见 |

## 4. 功能需求（FR）

| ID | 需求描述 | 优先级 |
|---|---|---|
| FR-1 | 新增 `ai_provider_config` 表（`user_id` 唯一、url、加密后的 API Key 密文与包裹密钥、model、max_tokens、updated_at） | 必须 |
| FR-2 | `GET /api/ai/config` 返回本人配置元信息（`configured/url/model/max_tokens/has_apikey/updated_at`），不返回明文 Key；拒绝 API Key 鉴权 | 必须 |
| FR-3 | `PUT /api/ai/config` 保存四字段；首次必须提供 apikey，后续留空保留原 Key；校验 URL（http/https、禁止内网/本机/用户信息）、model 非空、max_tokens 正整数及范围；加密存储；返回保存成功 | 必须 |
| FR-4 | `POST /api/ai/polish`：校验所有者、未锁定、blocks 合法；通过 OpenAI SDK 调用配置模型逐块润色并返回 `{items:[{index,original,revised}]}`；空块不发送；保留块映射 | 必须 |
| FR-5 | `POST /api/ai/verify`：LLM 拆解检索词 → 后端 Bing 网页搜索 → LLM 基于结果修订并内联 `[[Sx]]` / 或 `sources` 字段 → 后端按首次出现重排为 `[E1]`… 返回 items + evidence + evidence_markdown；搜索失败/无结果明确报错 | 必须 |
| FR-6 | `POST /api/ai/polish-selection`：校验所有者/未锁定/文本非空且不超长；通过 LLM 返回润色文本 `{text}` | 必须 |
| FR-7 | AI 动作接口按用户限流（10 次/分钟），返回 429 + Retry-After；异常统一返回不泄露 Key 的错误 | 必须 |
| FR-8 | 前端 `ai.js`：读取配置并显示/隐藏工具条按钮；AI 设置弹窗（保存后刷新状态）；分屏对比（左原文块 / 右结果块、SVG 虚线映射、每块右下取消/应用、应用自动保存、取消移除块与虚线、退出按钮、加载态与错误提示） | 必须 |
| FR-9 | 全文校验 UI：渲染修订块与 `[E#]` 编码；文末证据清单块支持应用/取消；应用写入文末并自动保存 | 必须 |
| FR-10 | 选中文字右键 AI 润色：仅所有者/未锁定/已配置且选区内有效文本时显示自定义菜单项；点击请求并显示云朵浮动气泡（不遮挡选区、有阴影）；滚动/缩放跟随选区；应用替换选区并自动保存、取消/外部点击/Esc 关闭 | 必须 |
| FR-11 | 所有 AI 返回内容渲染前必须经 DOMPurify（缺失 fail closed），不得引入未消毒 HTML；Markdown 渲染沿用现有安全管线 | 必须 |
| FR-12 | 多语言：新增前端文案同步 en/zh，后端新消息同步 `services/i18n.py`（EN/PATTERNS），通过 `check_i18n.py`；`check_i18n.py` 扫描新增路由文件 `routes/ai.py` | 必须 |
| FR-13 | 自动化测试与文档同步：spec/plan/tasks、ADR 0012、宪法 §13.2、架构、README、观察记录更新 | 必须 |

## 5. 安全、权限与宪法合规

- 不削弱只读 API Key 守卫；AI 接口全部检查 `api_key.is_api_request()` 并拒绝 API Key（GET 配置也拒绝）；API Key 写请求仍由全局守卫 403。
- API Key 明文仅用于后端调用 OpenAI SDK，不落日志、不返回前端、不写入响应；数据库仅存 RSA 混合加密密文与包裹密钥；测试断言明文不出现在 DB / 响应中。
- AI 供应商 URL 仅 http/https，拒绝 userinfo、内网/回环/链路本地地址（SSRF 防护）；Bing 搜索固定官方域名并校验响应状态/大小/超时。
- AI 返回文本渲染必须经 DOMPurify fail closed；不执行模型返回的 HTML/脚本。
- 仅所有者可对本人未锁定节点使用 AI；所有其他人（含被分享者）禁止；锁定文章禁止。
- 新增第三方调用（用户配置的 AI 服务、Bing 搜索）与 `openai` 依赖已由负责人本次需求明确授权，需在宪法 §13.2 / 架构 §2.1 登记。
- 读取边界：不读取 `.env` / 生产数据 / 无关目录；测试使用临时目录与 mock OpenAI/搜索客户端，不发起真实外部请求。
- 对应宪法 §3、§5、§8、§11.5、§12；不偏离宪法。

## 6. 验收标准（AC）

- [x] AC-1：AI 配置可按用户保存/读取，API Key 库内加密且响应/日志无明文；未配置 API Key 首次保存 400；更新留空保留旧 Key（`tests/test_ai.py`）
- [x] AC-2：API Key 鉴权访问 `/api/ai/config` 返回 403；非所有者/锁定文章调用动作返回 403；限流 429（`tests/test_ai.py`）
- [x] AC-3：`polish` 返回完整块映射并保留原始/修订对应；空块跳过（`tests/test_ai.py`）
- [x] AC-4：`verify` 拆解查询、搜索、修订、引用编码按首次引用重排（`[E1]`/`[E2]`），证据清单含标题与 URL（`tests/test_ai.py`）
- [x] AC-5：`polish-selection` 返回润色文本并校验长度/空文本（`tests/test_ai.py`）
- [x] AC-6：前端工具条按钮按配置与所有权显示/隐藏；AI 设置弹窗保存刷新；右键菜单项、分屏虚线、逐块应用/取消、自动保存、证据清单应用、云朵气泡跟随滚动等交互已实现；`node --check` 与代码审查通过；**精细浏览器交互需人工验证（当前环境无浏览器自动化）**
- [x] AC-7：`./run.sh python -m pytest`（31 passed）与 `./scripts/verify.sh`（7/7）全绿；`check_i18n.py` 通过；Node 语法检查通过
- [x] AC-8：文档、ADR 0012、spec/plan/tasks 与 `docs/observations.csv` 更新

## 7. 风险、边界与兼容性

- **搜索源稳定性**：Bing HTML 结构可能变化或网络不可达；解析器失败返回明确错误，测试使用固定 HTML 样本；后续可替换搜索服务。
- **模型输出格式**：LLM 可能返回非 JSON；后端做代码围栏/首尾对象提取并校验，缺失块回退原文；无法解析返回 502 且不破坏原文。
- **长文耗时**：同步请求可能较慢；设置 OpenAI 超时、前端加载态；输入限制 500 块 / 50000 字符。
- **API Key 安全**：密钥使用用户 RSA 公钥加密；若账号缺少密钥对返回错误而非明文存储。
- **本地模型/内网地址**：出于 SSRF 防护禁止内网/本机 URL；如后续需要本地推理服务需单独评估。
- **前端选区替换**：Vditor contenteditable 选区替换依赖浏览器 input 事件；提供 Markdown 文本回退与自动保存兜底，需人工浏览器验证。
- **兼容性**：不改动现有接口/数据库旧表；新表由 `db.create_all()` 自动创建；测试环境需安装 `openai` 但服务层懒加载，缺少时返回明确错误。

## 8. 待澄清问题

无（已按合理默认：租户 = user 账号；搜索 = 后端 Bing；内网 URL 禁止）。

## 9. 变更记录

| 日期 | 变更 | 作者 |
|---|---|---|
| 2026-12-30 | 初始版本 | 项目负责人 / AI |
