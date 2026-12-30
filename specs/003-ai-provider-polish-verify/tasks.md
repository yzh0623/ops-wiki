# 任务清单：AI 供应商配置与全文润色 / 校验 / 选中润色

> **Spec**：`specs/003-ai-provider-polish-verify/spec.md`　**Plan**：`specs/003-ai-provider-polish-verify/plan.md`
> **拆分功能**：F1 配置模型与加密 API / F2 润色校验搜索服务 / F3 前端设置与分屏 / F4 选中润色气泡 / F5 文档与门禁
> **分支 / worktree**：当前工作分支（单人项目）
> **读取边界确认**：仅使用当前任务所需文件与真实证据；未读取 `.env` / 密钥 / 生产数据 / 数据库 / 无关目录

---

## 阶段 0：准备、读取边界与约束确认

- [x] T001 阅读宪法 / 架构 / 相关 ADR 与编辑器 / 路由 / 账号实现
- [x] T002 完成 spec / plan 评审
- [x] T003 只读扫描 AI 配置与编辑器相关文件，列出架构事实与证据
- [x] T004 确认拆分功能、检查点与第三方 AI / 搜索 / 依赖审批

## 阶段 1：失败测试 / 验收证据

- [x] T101 编写配置加密/隔离、权限拒绝、润色/校验/引用重排、搜索解析的失败测试 / 验收断言
- [x] T102 确认测试使用临时数据库、mock OpenAI 与 mock 搜索，不访问真实外部服务/生产数据

## 阶段 2：最小实现

- [x] T201 新增 `AiProviderConfig` 模型与导出
- [x] T202 新增 `services/ai_provider.py` 与 `services/web_search.py`
- [x] T203 新增 `routes/ai.py`、注册蓝图、i18n 翻译与 `check_i18n.py` 扫描
- [x] T204 `requirements.txt` 增加 `openai==3.76.1`

## 阶段 3：前端实现与交互

- [x] T301 `editor.js` 暴露 AI 编辑接口与状态通知
- [x] T302 新增 `web/static/js/ai.js`（配置、分屏润色/校验、虚线、应用/取消、选区云朵气泡）
- [x] T303 `index.html` / `style.css` / `i18n.js` / `auth.js` 集成
- [x] T304 验证 DOMPurify fail closed 与设计令牌使用

## 阶段 4：检查与集成测试

- [x] T401 运行 `./run.sh python -m pytest` 并迭代
- [x] T402 运行 `node --check` 检查 JS 语法
- [x] T403 运行 `./scripts/verify.sh` 全绿并形成检查点

## 阶段 5：复盘与问题观察（必须）

- [x] T501 复盘问题并脱敏记录 `docs/observations.csv`
- [x] T502 阈值 / 审批规则检查（未达阈值）

## 阶段 6：文档同步与收尾

- [x] T601 更新宪法 §13.2 / 版本、AGENTS、架构、README 双语、rules / Skill
- [x] T602 新增 ADR 0012 与架构索引
- [x] T603 更新 spec 状态与验证记录

---

## 验证记录

| 日期 | 命令 / 用例 | 结果 | 备注 |
|---|---|---|---|
| 2026-12-30 | `./run.sh python -m pytest` | 通过 | 31 passed（后续迭代 004 后总数为 35 passed） |
| 2026-12-30 | `./scripts/verify.sh` | 通过 | 7/7 全绿（文档 / i18n / pytest / 语法 / 卫生 / 本地字体） |
| 2026-12-30 | `node --check web/static/js/ai.js editor.js auth.js i18n.js` | 通过 | JS 语法检查通过 |
