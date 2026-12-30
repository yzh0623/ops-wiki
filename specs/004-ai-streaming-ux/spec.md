# 特性规格：AI 功能体验迭代（配置上限 / 流式 / 工具栏 / 同步滚动 / 气泡）

- **编号**：004
- **状态**：已实现
- **作者**：项目负责人 / AI 执行
- **创建日期**：2026-12-30
- **更新日期**：2026-12-30
- **关联 ADR**：`docs/adr/0012-ai-provider-polish-verify.md`（后续更新段）

## 1. 背景与问题

用户实测反馈 7 点：
1. `max_tokens=100000` 可能不足，需要按库内文章长度评估并取消硬上限。
2. 思考级别默认 `high` 足够，不提供界面修改，通过 `.env` 配置。
3. 上下文窗口默认 1M，通过 `.env` 配置。
4. 「全文润色 / 全文校验 / 锁定」不应额外占标题上方一行，移入 Vditor toolbar 以图标展示。
5. 全文分屏左右滚动不同步。
6. 右侧结果不是流式输出。
7. 选区云朵气泡定位不准、滚动会覆盖 toolbar，且内容增长时气泡未随之变大。

### 1.1 事实、证据与假设

| 类型 | 描述 | 证据 | 验证状态 |
|---|---|---|---|
| 既有事实 | 生产库 755 节点（684 加密文章），最大正文约 312KB（约 6–10 万 tokens），P99 约 56KB | 只读聚合查询 `/home/ubuntu/prod/data/ops-wiki/db/wiki.sqlite` | 已验证 |
| 既有事实 | `reasoning_effort` 可通过 OpenAI SDK `chat.completions.create` 传参 | `openai==3.76.1` | 待验证（mock） |
| 既有事实 | 外层 `#toolbar` 在 rich-mode 下仍占 40px；Vditor 工具栏在 `.rich-editor .vditor-toolbar` | `web/static/css/style.css`、`editor.js` | 已验证 |
| 既有事实 | AI 端点此前仅同步 JSON；前端 `ai.js` 无滚动同步与气泡边界约束 | `routes/ai.py`、`web/static/js/ai.js` | 已验证 |
| 假设 | 流式块标记 `<<<BLOCK n>>> ... <<<END>>>` 可兼容各 OpenAI 兼容模型；解析器可容忍分片 | `services/ai_provider.py::_iter_marker_events` | 已用流式 mock 测试 |

## 2. 目标与非目标

### 2.1 目标

- `max_tokens` 上限改为受 `Config.AI_CONTEXT_WINDOW`（默认 1000000）约束，取消 100000 硬上限；输入估算 + max_tokens 超过上下文窗口时拒绝。
- 新增 `.env` 配置：`OPS_WIKI_AI_REASONING_EFFORT=high`（空则不传）、`OPS_WIKI_AI_CONTEXT_WINDOW=1000000`；`GET/PUT /api/ai/config` 返回 `context_window` 供前端 input max 使用。
- 全文润色 / 全文校验 / 选中润色支持 SSE 流式输出；前端逐块 / 逐字增量渲染；流式不可用时保留 JSON 回退。
- 外层 `#toolbar` 在富文本模式隐藏；AI 按钮（图标）+ 锁定图标 + 保存提示移入 Vditor 工具栏右侧（`.vditor-rich-controls`），解锁/切换/语言重建时自动 undock/dock。
- 分屏左右 pane 滚动按比例同步（互不循环触发）；虚线重算。
- 选区云朵气泡定位：按选区 Range client rects 计算；限制在 topbar + Vditor toolbar 以下的编辑器可视区域内，滚动出视口隐藏；z-index 下调到 900（不盖过 overlay/context）；内容流式增长时气泡随内容增高（`max-height: 55vh`）并实时重定位。

### 2.2 非目标

- 不提供 reasoning effort / context window 的界面配置。
- 不改变 AI 接口权限、API Key 加密、限流、搜索源。
- 不新增浏览器自动化框架。

## 3. 用户与使用场景

| 角色 | 场景 | 期望结果 |
|---|---|---|
| 所有者 | 配置 max_tokens > 100000（≤ context_window） | 保存成功；超出上下文窗口或预算不足时报错 |
| 所有者 | 点击全文润色 / 校验 | 右侧逐块流式出现内容，完成后可应用/取消；左右滚动同步 |
| 所有者 | 选中文字右键 AI 润色 | 气泡流式增长、跟随选区、不覆盖工具栏、不越层 |
| 所有者在富文本模式 | 查看顶部 | 外层工具栏整行隐藏，AI/锁定图标位于 Vditor 工具栏右侧 |

## 4. 功能需求（FR）

| ID | 需求描述 | 优先级 |
|---|---|---|
| FR-1 | `Config.AI_REASONING_EFFORT`（默认 high，空不传）与 `Config.AI_CONTEXT_WINDOW`（默认 1M）读取 `.env` | 必须 |
| FR-2 | `max_tokens ∈ [1, context_window]`；输入 token 估算 + max_tokens > context_window 返回 400 | 必须 |
| FR-3 | `/api/ai/polish`、`/verify`、`/polish-selection` 支持 `stream: true` SSE；错误以 error 事件返回；非流式保持兼容 | 必须 |
| FR-4 | 流式块标记解析（`<<<BLOCK n>>>` / `<<<END>>>`），漏块以原文补齐；校验流式引用占位符转 `[E#]` 并在最后发 evidence 事件 | 必须 |
| FR-5 | 前端 SSE 解析 + 流式块渲染 + 流式气泡渲染 + abort 支持 | 必须 |
| FR-6 | 富文本模式禁用外层 toolbar；AI 图标/锁定/保存状态 dock 进 `.vditor-toolbar`，销毁/重建时恢复 | 必须 |
| FR-7 | 分屏左右 pane 按滚动比例双向同步（带防循环 70ms 忽略窗口） | 必须 |
| FR-8 | 气泡基于 Range rects 定位、边界约束在 topbar/toolbar 以下、越界隐藏、z-index 900、内容增长自动重排 | 必须 |
| FR-9 | 测试、文档、ADR/spec、observations 同步 | 必须 |

## 5. 安全、权限与宪法合规

- 未改变 `/api/ai/*` 仅 Web 会话、拒绝 API Key、所有者未锁定、限流与 DOMPurify 渲染基线。
- SSE 流式响应只在 Web 会话鉴权通过后建立；错误文本经 i18n 翻译；不泄露 Key/请求体。
- 新配置仅来自 `.env`，不提供前端写入入口；新增 `.env.example` 项与文档。

## 6. 验收标准（AC）

- [x] AC-1：`OPS_WIKI_AI_REASONING_EFFORT=high` 传入 `chat.completions.create`；空值不传；`OPS_WIKI_AI_CONTEXT_WINDOW` 限制 max_tokens 与输入预算
- [x] AC-2：max_tokens 200000 在 context 500000 下合法；500001 报错；输入超出上下文窗口报错
- [x] AC-3：3 个接口 `stream:true` 返回 `text/event-stream` 事件流，mock 流式测试通过；非流式测试保持通过
- [x] AC-4：流式润色/校验/选区在 mock 下产生 block_start/delta/block_end/evidence/done 事件，引用重排正确
- [x] AC-5：富文本模式 `#toolbar` 隐藏，AI/锁定/保存控件 dock 到 `.vditor-toolbar`（JS 语法检查 + 代码审查；浏览器细节待人工）
- [x] AC-6：分屏双向同步滚动、气泡边界/层级/增长逻辑实现（代码审查；浏览器细节待人工）
- [x] AC-7：`./run.sh python -m pytest` 35 passed；`./scripts/verify.sh` 7/7；`check_i18n.py`、`node --check` 通过
- [x] AC-8：文档、ADR 后续更新、spec 004、observations 更新

## 7. 风险与边界

- 流式块标记依赖模型遵循格式；无标记/解析失败返回错误事件（不改动原文）；非流式 JSON 仍保留作为回退。
- 同步滚动使用比例映射，极端不同高度比例体验可能不完美；防循环窗口可能忽略极短连续滚动。
- 浏览器交互（toolbar docking、气泡跟随、流式渲染）无可视化自动化测试，需人工浏览器确认。
- 上下文窗口仅用于估算与上限校验，实际模型限制仍由服务商决定；max_tokens 超过模型输出上限会被服务商拒绝。

## 8. 变更记录

| 日期 | 变更 | 作者 |
|---|---|---|
| 2026-12-30 | 初始版本（用户反馈 7 点迭代） | 项目负责人 / AI |
| 2026-12-30 | 二次实测反馈：分屏左右等高（Grid + 固定标题栏高度）、AI 按钮纯 SVG 无中文提示、编辑区尾部留白改为半屏、气泡定位改为选区上方约两行并增加虚线、箭头与选区虚线框 | 项目负责人 / AI |
| 2026-12-30 | 三次反馈：SVG 图标补充中英 hover 说明（data-i18n-title 恢复）；移除气泡左侧两个小圆装饰；`OPS_WIKI_AI_MAX_TOKENS`（默认 131072）由管理员 `.env` 配置并从设置弹窗移除 max_tokens 输入 | 项目负责人 / AI |
