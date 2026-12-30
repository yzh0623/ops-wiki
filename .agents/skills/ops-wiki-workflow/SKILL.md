---
name: ops-wiki-workflow
description: Use when changing ops-wiki code, documentation, interfaces, permissions, security, editor pipeline, or architecture; guides through the project constitution, read boundaries and evidence rules, architecture, ADR, spec/plan/tasks, feature slicing, verification gate, observations CSV, approvals, and documentation sync.
---

# ops-wiki Spec-Driven Workflow

在 ops-wiki 仓库中做任何变更时使用本技能。约束的最终权威是 `docs/constitution.md`（尤其 §10 红线、§13 事实与审批、§14 工作纪律），本技能只提供执行顺序。

## 0. 读取边界与证据（先做）

1. 先读 `docs/constitution.md`（含 §13 审批矩阵、§14 工作纪律）、`docs/architecture.md`、相关 `docs/adr/` 与 `.codebuddy/rules/` 模块规则。
2. 先做**本地只读扫描**：目录、入口、依赖、测试、模块清单以 `docs/architecture.md` §3.1 为入口；只读取当前任务需要的文件与真实证据。
3. **禁止读取**：`.env`、密钥 / 证书 / 令牌、生产数据库 / 数据目录、`data/`、`../prod/data/`、`../bak-lite/`、`imgs/`、`models/`、日志、客户数据与无关目录；除非用户当次明确批准，且只读、最小范围、脱敏。
4. 每条架构事实标注文件依据（路径 / 符号）；无仓库依据的内容标注「架构提案 / 待验证」，不得写成既定事实。
5. 规则 / README / 目录提案阶段只改文档与规则，**不修改业务代码**。

## 1. 判定是否需要 spec

- **Trivial**（错别字、注释、纯样式微调、不改变行为的重构）：可跳过 spec，必须跑验证门禁。
- **Non-trivial**（新功能、跨模块修改、接口 / 数据模型 / 迁移、认证 / 权限 / 安全 / 文档保护、编辑器 / 渲染管线、依赖升级、运行方式变化）：必须创建 `specs/NNN-kebab-slug/`，复制 `templates/` 下的 `spec-template.md`、`plan-template.md`、`tasks-template.md`。

边界模糊时按 non-trivial 处理；编号递增且不复用，规则见 `specs/README.md`。

## 2. 标准流程

1. **Spec**：写清背景、事实 / 证据 / 假设（无依据标提案）、目标 / 非目标、FR、宪法合规、读取边界、需要的审批、验收标准（AC）。
2. **Plan**：完成「宪法合规检查」、架构事实与证据表、影响范围（文件 / 数据 / 接口 / i18n）、功能拆分与分支计划、迁移与回滚、测试计划、文档同步清单。
3. **Tasks**：拆成可验证原子任务，并包含失败测试 / 验收证据、快速检查、独立环境集成测试、检查点与复盘记录。
4. **Implement**：按宪法 §14.3 在独立分支或 worktree 中完成每个拆分功能：失败测试 / 验收证据 → 最小实现 → 快速检查迭代 → 独立环境集成测试 → 可恢复检查点 → 下一功能；每个功能做局部集成，最后做完整集成。
5. **Verify**：运行 `./scripts/verify.sh` 与宪法 §11.2 对应回归矩阵；如实记录，禁止伪造。
6. **复盘**：每个拆分功能完成后把问题脱敏写入 `docs/observations.csv`（字段见宪法 §14.4），同 fingerprint 归并；P0/P1 立即处理，P2/P3 累计 ≥3 次达阈值；达阈值后只生成修改建议，由负责人审批，不直接改规则；处理后标 `promoted` / `closed`，不删除。
7. **Sync docs**：按 AGENTS.md §4.5 同步架构 / ADR / `api-docs.json` / README / spec 状态 / observations。
8. **PR**：使用 `.github/pull_request_template.md` 自检。

## 3. 失败处理

- 工作量小 → 回到本功能起点检查点；
- 能继续修且不扩大范围 → 修到通过；
- 涉及数据、权限或不可逆动作 → 立即停止并请负责人批准；
- 连续多次没有产生新证据 → 停止并重新规划。

## 4. 规则晋升与落位

只有同时满足以下条件才可提升为长期规则：反复出现；原因稳定（非一次环境问题）；不能由测试 / linter / hook / 权限系统更好解决；跨任务适用；负责人同意。

| 规则类型 | 放置位置 |
|---|---|
| 长期原则 | `docs/constitution.md` |
| 每次工作短规则 | `AGENTS.md` |
| 模块专用规则 | `.codebuddy/rules/` 或本 Skill 目录 |
| 机械可检查 | 测试 / linter / hook / `scripts/verify.sh` / `scripts/check_docs.py` |
| 关键权限 | sandbox / settings / IAM / 网络代理 / 密钥管理器 |
| 审批动作 | CODEOWNERS 负责人审批 + spec / PR 记录（不修改 GitLab 配置） |

## 5. 红线速查（完整见宪法 §10）

- API Key 只读：禁止任何写能力 / 白名单 / 削弱守卫；不得明文落库 / 日志 / 前端 / Git。
- 文档保护：受保护子树仅所有者 Web 可读；禁止分享 / 批量授权 / 转让；API 列表、详情、检索、事件、图片全部隔离。
- 锁定文章：每次打开需密码；API 详情 403、检索排除；不得返回明文。
- 账号：建号只走 `provision_user()`；初始密码写拦截不可绕过；邮箱不可解绑；角色保护；注册默认关闭。
- 安全：`SECRET_KEY` 仅来自 `.env`；监听地址 `0.0.0.0:5100` 未经用户确认不得改；CSRF / 安全头 / 限流 / 上传校验 / SSRF / DOMPurify / Mermaid 防线不得削弱；禁止 CDN 与 `unsafe-inline` / `eval`；字体为本地 vendor 思源宋体（Noto Serif SC），CSP `font-src 'self'`，禁止 Google Fonts / 外部字体域名。
- 编辑器：Markdown 唯一存储；编辑面 Vditor IR；只读面逐块渲染且单块降级，禁止整页回退；CSP 三个 sha256 哈希不可移除。
- 前端：Ink & Paper 令牌；顶栏仅语言胶囊 + 账号下拉；文案 i18n 中英同步。
- 文档：只读接口以 `web/static/api-docs.json` 为准；不得宣称写能力；示例 Key 只能是 `owk_your_key_here`。
- AI：`/api/ai/*` 仅 Web 会话，API Key 一律拒绝；用户 AI 配置按用户隔离、API Key 加密存储不回显；AI URL 禁止内网/本机；LLM 输出必须经 DOMPurify fail closed；仅所有者未锁定节点可用。
- 读取与审批：不读取 `.env` / 密钥 / 生产数据 / 数据库 / 无关目录；高风险动作需负责人批准（宪法 §13.5）；不得未经审批直接改长期规则。
- 仓库卫生：不提交 `.env`、密钥、数据文件、模型。

## 6. 常用命令

```bash
./scripts/verify.sh
./run.sh python -m pytest
./run.sh python scripts/check_docs.py
./run.sh python scripts/check_i18n.py
./run.sh python scripts/build_vectors.py --rebuild
./run.sh status
```

修改守卫 / 鉴权 / 文档保护后，必须实测宪法 §2.6 的 9 项 curl 用例。
