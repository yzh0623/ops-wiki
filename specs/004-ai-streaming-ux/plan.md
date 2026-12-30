# 实施计划：AI 功能体验迭代

- **Spec**：`specs/004-ai-streaming-ux/spec.md`（同目录）
- **作者**：项目负责人 / AI 执行
- **日期**：2026-12-30
- **状态**：已实现
- **关联 ADR**：`docs/adr/0012-ai-provider-polish-verify.md`

## 1. 宪法合规检查

- [x] 未削弱只读 API Key / 文档保护 / 锁定文章 / 加密 / 权限
- [x] AI 端点仍仅 Web 会话、拒绝 API Key、所有者未锁定、限流 10/min
- [x] AI 输出仍经 DOMPurify fail closed；搜索仍固定 Bing 公网校验
- [x] 未引入未登记第三方资源；新增 `.env` 配置有模板与文档
- [x] 新增文案同步 en/zh + 后端 EN；`check_i18n.py` 通过
- [x] 仅使用当前任务必要文件与真实证据；未读取 `.env` / 密钥 / 生产数据正文（DB 仅只读聚合统计长度）
- [x] 架构事实标注文件依据
- [x] 用户反馈即本次实现授权；无需额外审批

## 2. 影响范围

### 2.0 架构事实与证据

| 事实 | 文件依据 |
|---|---|
| 生产库节点长度统计（仅聚合） | 只读 SQLite 查询 `/home/ubuntu/prod/data/ops-wiki/db/wiki.sqlite`（755 节点 / 最大 312KB / P99 56KB） |
| 配置读取位置 | `src/ops_wiki/core/config.py` |
| AI 服务/路由 | `src/ops_wiki/services/ai_provider.py`、`routes/ai.py` |
| 工具栏/编辑器 DOM 与布局 | `web/templates/index.html`、`web/static/css/style.css`、`web/static/js/editor.js` |
| 前端 AI 交互 | `web/static/js/ai.js` |

### 2.1 文件清单

| 文件 | 变更 |
|---|---|
| `src/ops_wiki/core/config.py` | 新增 `AI_REASONING_EFFORT` / `AI_CONTEXT_WINDOW` |
| `.env.example` | 新增 AI 配置说明项 |
| `src/ops_wiki/services/ai_provider.py` | 上下文窗口校验、`reasoning_effort` 参数、流式生成（polish/verify/selection）、块标记解析、token 流式替换 |
| `src/ops_wiki/routes/ai.py` | SSE 响应封装；三个动作接口支持 `stream:true` |
| `src/ops_wiki/services/i18n.py` | 新增「文章内容超出上下文窗口」EN |
| `web/templates/index.html` | AI 按钮改图标 + title/aria；max_tokens max 1M |
| `web/static/css/style.css` | rich-mode 隐藏外层 toolbar；`.vditor-rich-controls`；气泡 z-index/边界/增长样式；流式光标 |
| `web/static/js/editor.js` | dock/undock Rich 控件（AI 工具栏 / 锁定 / 保存提示）到 Vditor 工具栏 |
| `web/static/js/ai.js` | SSE 流式解析与渲染、分屏双向同步滚动、气泡边界/增长/流式/abort |
| `web/static/js/i18n.js` | 新增 `ai.toolbar / ai.searching / ai.revising` |
| `tests/conftest.py` | 设置测试 AI env 默认值 |
| `tests/test_ai.py` | 新增 reasoning/context/流式 3 类测试 |
| 文档 | 宪法、架构、README、ADR 0012、规则、spec 004 |

### 2.2 数据模型 / 接口

- 无新表；`GET/PUT /api/ai/config` 响应增加 `context_window`；动作接口在 `stream:true` 时返回 SSE，默认仍 JSON。
- SSE 事件：`status` / `block_start` / `delta` / `block_end` / `evidence` / `done` / `error`。

## 3. 技术方案

- **配置**：`Config.AI_CONTEXT_WINDOW` / `Config.AI_REASONING_EFFORT` 从 `.env` 读取；`_context_window()` 最小 4096。
- **预算**：`_estimate_tokens`（CJK 1 token/字，其他 4 chars/token）；`input_tokens + max_tokens <= context_window`。
- **流式**：`chat.completions.create(..., stream=True)`；润色/校验修订使用 `<<<BLOCK n>>>` 标记输出；`_iter_marker_events` 容忍任意分片；校验流式实时替换 `[[Sx]] → [E#]` 并在末尾发 evidence。
- **前端**：`streamAiRequest` 解析 SSE（`data:` 帧）；`handleSplitStreamEvent` 增量创建 block / delta / block_end 加操作按钮 / evidence；`AbortController` 清理。
- **滚动同步**：`syncScrollBetween` 比例映射 + 70ms 目标 pane 忽略窗口防循环；左右 scroll 事件触发。
- **工具栏**：`dockRichControls/undockRichControls` 在 Vditor `after` 与 destroy 时搬移现有 DOM（保留监听）；CSS `body.rich-mode #toolbar{display:none}`。
- **气泡**：`getClientRects` 合并锚点；`bubbleBounds` 以 topbar/Vditor toolbar 底部与 editor 容器为边界；越界隐藏；rAF 节流重排/渲染；`z-index: 900`；内容 `max-height:55vh` 随流式增长。

## 4. 测试与回归计划

| 类型 | 用例 / 命令 | 结果 |
|---|---|---|
| 必跑门禁 | `./scripts/verify.sh` | 通过（7/7） |
| 自动化 | `./run.sh python -m pytest` | 35 passed |
| 流式 | mock OpenAI stream：polish / verify / selection SSE 事件 | 通过 |
| 配置 | reasoning_effort / context window / max_tokens 校验 | 通过 |
| i18n / JS | `check_i18n.py`、`node --check` | 通过 |
| 浏览器 | 工具栏图标、同步滚动、气泡跟随与增长 | 需人工浏览器验证 |

## 5. 文档同步清单

- [x] `docs/constitution.md`（版本 / 修订历史，§13.2 AI 配置补充）
- [x] `docs/adr/0012-ai-provider-polish-verify.md`（后续更新）
- [x] `docs/architecture.md`（§2.1 / §9.8 / §13.4 / §14.1 / §15 / ADR）
- [x] `README.md` / `README.en.md`（AI 配置 env、流式、同步滚动、图标、键数）
- [x] `.codebuddy/rules/ai-features.md`
- [x] `specs/004-ai-streaming-ux/`
- [x] `docs/observations.csv`（如适用）

## 6. 风险与回滚

- 流式标记格式不被模型遵循时返回 error 事件；可回退请求 `stream:false` 的 JSON 路径。
- 回滚：`git revert` 相关改动；移除 `.env` 配置不影响默认行为。

## 7. 待决问题

无。
