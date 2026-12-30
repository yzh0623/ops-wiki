# 任务清单：本地化思源宋体并移除 Google Fonts

> **Spec**：`specs/002-local-source-han-serif-fonts/spec.md`　**Plan**：`specs/002-local-source-han-serif-fonts/plan.md`
> **拆分功能**：F1 移除 Google Fonts + CSP 收紧 / F2 本地思源宋体 vendor + CSS / F3 门禁与文档同步
> **分支 / worktree**：当前工作分支（单人项目）
> **读取边界确认**：仅使用当前任务所需文件与真实证据；未读取 `.env` / 密钥 / 生产数据 / 数据库 / 无关目录

---

## 阶段 0：准备、读取边界与约束确认

- [x] T001 阅读宪法 / 架构 / 前端设计基线
- [x] T002 完成 spec / plan 评审
- [x] T003 只读扫描 `index.html`、`style.css`、`core/app.py` 外部字体引用
- [x] T004 确认字体来源与许可（Adobe Source Han Serif / SIL OFL 1.1）

## 阶段 1：失败测试 / 验收证据

- [x] T101 自动化断言：页面 / CSP 无 Google 字体域名，本地字体文件存在（初始失败）

## 阶段 2：最小实现

- [x] T201 下载思源宋体 Google 发行版 Noto Serif SC（Regular / Bold TTF）与 OFL.txt 到独立临时目录，校验魔数并转 woff2
- [x] T202 移入 `web/static/vendor/fonts/source-han-serif/`（Regular/Bold woff2 + OFL.txt）
- [x] T203 修改 `web/templates/index.html` 删除 Google Fonts
- [x] T204 修改 `web/static/css/style.css` 添加 @font-face 与思源宋体变量
- [x] T205 修改 `src/ops_wiki/core/app.py::_APP_CSP` 移除 Google 域名

## 阶段 3：快速检查与独立环境集成测试

- [x] T301 运行 pytest 与 `./scripts/verify.sh`；增加本地字体检查步骤
- [x] T302 确认无外部字体域名残留

## 阶段 4：下一拆分功能 / 局部集成

- [x] T401 完整集成并记录检查点

## 阶段 5：复盘与问题观察（必须）

- [x] T501 复盘问题并脱敏记录到 `docs/observations.csv`
- [x] T502 阈值 / 审批规则检查（未达阈值）
- [x] T503 无需规则修改建议

## 阶段 6：文档同步与收尾

- [x] T601 更新宪法 §13.2 / §5.3、架构 §2.1/§4.2/§12、ADR 0010
- [x] T602 更新 `.codebuddy/rules/frontend-i18n.md`、Skill、README（如适用）
- [x] T603 更新 `spec.md` 状态与变更记录

---

## 验证记录

| 日期 | 命令 / 用例 | 结果 | 备注 |
|---|---|---|---|
| 2026-12-30 | `./run.sh python -m pytest` | 通过 | 20 passed，含本地字体 / CSP 断言 |
| 2026-12-30 | `./scripts/verify.sh` | 通过 | 7/7 全绿，含本地字体检查 |
