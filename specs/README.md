# specs —— 特性规格目录

本目录保存 non-trivial 变更的规格、实施计划与任务清单，是 **Spec-Driven 工作流**在 ops-wiki 的落地位置。约束依据见 [docs/constitution.md](../docs/constitution.md) 第 9 节。

---

## 目录与命名

每个特性一个目录，位于 `specs/` 下：

```text
specs/
└── NNN-kebab-slug/
    ├── spec.md          # 必需：背景、目标、需求、验收标准
    ├── plan.md          # 必需：宪法合规检查、方案、影响范围、测试计划
    ├── tasks.md         # 必需：可验证的原子任务清单与验证记录
    ├── research.md      # 可选：调研记录、备选方案对比
    ├── data-model.md    # 可选：数据模型 / 迁移细节
    ├── contracts/       # 可选：接口契约（OpenAPI / 示例 JSON）
    └── quickstart.md    # 可选：验证步骤 / 手工测试脚本
```

- `NNN`：三位递增编号（`001`、`002`……），全局唯一，不复用已归档编号。
- `kebab-slug`：小写英文短横线，描述特性（例：`001-article-version-history`）。
- 创建时复制 `templates/` 下对应模板：
  - `templates/spec-template.md`
  - `templates/plan-template.md`
  - `templates/tasks-template.md`

---

## 状态流转

在 `spec.md` 顶部维护状态：

```text
草稿 → 待评审 → 已批准 → 实施中 → 已实现
                                  ↘ 已放弃（说明原因）
```

- 状态为「已实现」后，spec 目录保留作为历史依据；后续行为变更另起新 spec，并在新 spec 中引用旧编号。
- 若特性引入了长期架构决策，必须在 `docs/adr/` 新增 ADR，并在 `spec.md` 的「关联 ADR」中链接。

---

## 何时需要 spec

**需要**（non-trivial）：

- 新功能、跨模块修改；
- 只读 API / Web 接口、数据模型 / 迁移变化；
- 认证、权限、文档保护、加密、安全基线相关改动；
- 编辑器 / 渲染管线、CSP、前端架构、设计系统调整；
- 依赖升级（Vditor、PyTorch、sqlite-vec 等）或运行方式变化。

**可跳过**（trivial）：

- 错别字、注释、纯样式微调、不改变行为的重构；
- 即使跳过 spec，也必须通过 `./scripts/verify.sh` 与相关回归。

边界模糊时按 non-trivial 处理。

---

## 最小工作流

1. 阅读 `docs/constitution.md`、`docs/architecture.md` 与相关 ADR（含 §13 审批矩阵、§14 工作纪律）；
2. 只读扫描当前任务所需文件并列出证据（禁止读取 `.env` / 密钥 / 生产数据 / 数据库 / 无关目录）；
3. 新建 `specs/NNN-kebab-slug/`，填写 `spec.md`（每条架构事实标注文件依据，无依据写「架构提案 / 待验证」）；
4. 填写 `plan.md` 的「宪法合规检查」、影响范围、功能拆分 / 分支计划与测试计划；
5. 拆分 `tasks.md` 并实施：按宪法 §14.3 在独立分支或 worktree 中按「失败测试 / 验收证据 → 最小实现 → 快速检查 → 独立环境集成测试 → 检查点 → 下一功能」循环；每个功能做局部集成，全部完成后做完整集成；
6. 运行 `./scripts/verify.sh` 与计划中的回归项，把实际结果写入 `tasks.md` 的「验证记录」；
7. 每个拆分功能完成后复盘，把脱敏问题写入 `docs/observations.csv`（规则见宪法 §14.4）；
8. 同步文档（架构 / ADR / `api-docs.json` / README），更新 spec 状态；
9. 使用 `.github/pull_request_template.md` 提交 PR；涉及宪法 §13.5 审批动作时先取得负责人批准。

## 功能拆分、分支与失败处理

- 每个拆分的功能必须能**独立实现、独立测试、独立演示、独立接受**，且差异小到可以审查；每个功能做局部集成，最后再做完整集成。
- 每次只在一个独立分支或 worktree 中完成一个功能，形成可恢复检查点后再进入下一个。
- 失败处理：工作量小 → 回到本功能起点检查点；能继续修且不扩大范围 → 修到通过；涉及数据 / 权限 / 不可逆动作 → 立即停止并请负责人；连续多次没有产生新证据 → 停止并重新规划。
- 完整条文见 `docs/constitution.md` §14.3。

## 证据、读取边界与假设

- 只把当前任务需要的文件与真实证据交给 AI；每条架构事实标注文件依据（路径 / 符号）。
- 禁止读取 `.env`、密钥、客户 / 生产数据、数据库、备份与无关目录（除非用户当次明确批准并脱敏）。
- 新项目或缺失证据时，AI 提出的是「架构提案 / 待验证」，不能写成既定事实。
- 规则 / README / 目录提案阶段不修改业务代码。
- 完整条文见 `docs/constitution.md` §14.1。

## 问题观察与规则演进

- 每个拆分功能完成后复盘，把遇到的问题脱敏记录到 `docs/observations.csv`（公共集中记录，字段固定 10 列）。
- 同一问题用 `fingerprint` 归并并累加 `occurrences`；P0 / P1 立即处理；P2 / P3 累计 ≥3 次达阈值。
- 达阈值后 AI 只生成「修改建议」，由负责人审批后按性质落位（测试 / linter / hook、权限配置、模块规则、Skill、AGENTS、宪法）；不得直接改规则。
- 处理完成后标记 `promoted` 或 `closed`，不删除记录。
- 完整条文见 `docs/constitution.md` §14.2、§14.4。

---

## 示例骨架

```text
specs/001-example-feature/
├── spec.md
├── plan.md
└── tasks.md
```

> 模板占位符用尖括号标记，填写完成后请替换为实际内容。`scripts/check_docs.py` 会检查本目录、模板与 ADR 的基本结构。
