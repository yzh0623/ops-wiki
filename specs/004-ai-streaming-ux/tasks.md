# 任务清单：AI 功能体验迭代

> **Spec**：`specs/004-ai-streaming-ux/spec.md`　**Plan**：`specs/004-ai-streaming-ux/plan.md`
> **拆分功能**：F1 配置上限与 env / F2 SSE 流式后端 / F3 前端流式 / F4 工具栏图标 / F5 同步滚动 / F6 气泡修复 / F7 文档与门禁

---

## 阶段 0：准备与约束确认

- [x] T001 阅读相关文件与数据库只读长度统计（仅聚合，不读取正文/密钥）
- [x] T002 确认用户反馈 7 点与实现方案
- [x] T003 确认上下文窗口 / reasoning effort 配置与流式协议

## 阶段 1：后端配置与流式实现

- [x] T101 `core/config.py` 增加 `AI_REASONING_EFFORT=high`、`AI_CONTEXT_WINDOW=1000000`
- [x] T102 `.env.example` 增加 AI 配置项
- [x] T103 `ai_provider.py` max_tokens 校验 / 输入预算 / reasoning_effort
- [x] T104 `ai_provider.py` 流式函数与块标记解析 / 引用流式替换
- [x] T105 `routes/ai.py` SSE 响应与 `stream:true`
- [x] T106 `services/i18n.py` 新增翻译

## 阶段 2：前端实现

- [x] T201 `index.html` AI 按钮改图标 + title/aria，max_tokens max 1M
- [x] T202 `editor.js` 富文本控件 dock/undock 到 Vditor toolbar
- [x] T203 `style.css` rich-mode 隐藏外层 toolbar、图标样式、气泡层级/边界/增长、流式光标
- [x] T204 `ai.js` SSE 流式解析与渲染、分屏双向同步滚动、气泡边界/增长/abort

## 阶段 3：测试与验证

- [x] T301 `tests/conftest.py` AI env 默认值
- [x] T302 `tests/test_ai.py` 新增 reasoning/context/流式测试
- [x] T303 运行 pytest（35 passed）、verify.sh（7/7）、check_i18n、node --check
- [x] T304 形成检查点

## 阶段 4：文档同步与收尾

- [x] T401 更新宪法 / 架构 / ADR 0012 / README 中英文 / rules
- [x] T402 新增 spec 004；更新 observations（如有）
- [x] T403 更新验证记录

---

## 验证记录

| 日期 | 命令 / 用例 | 结果 | 备注 |
|---|---|---|---|
| 2026-12-30 | `./run.sh python -m pytest` | 通过 | 35 passed |
| 2026-12-30 | `./scripts/verify.sh` | 通过 | 7/7 |
| 2026-12-30 | `node --check web/static/js/ai.js ...` | 通过 | JS 语法 |
| 2026-12-30 | 浏览器人工交互 | 待人工 | 工具栏图标 / 同步滚动 / 气泡跟随增长 |
