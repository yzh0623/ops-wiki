# 文档、规格与规则治理模块规则

- **适用范围**：`docs/**`、`specs/**`、`templates/**`、`AGENTS.md`、`README.md` / `README.en.md`、`.codebuddy/rules/**`、`.agents/skills/**`、`scripts/check_docs.py`、`scripts/verify.sh`、`docs/observations.csv`。
- **必读**：宪法 §9、§12、§13、§14；架构 §15、§17。

## 单一事实来源（禁止复制正文）

| 内容 | 权威文件 |
|---|---|
| 长期原则 / 红线 / 五问 / 审批矩阵 | `docs/constitution.md` |
| 每次工作短规则 | `AGENTS.md` |
| 当前架构事实与证据 | `docs/architecture.md` |
| 架构决策背景 | `docs/adr/NNNN-*.md` |
| 特性规格 / 计划 / 任务 | `specs/NNN-slug/{spec,plan,tasks}.md` |
| 模板 | `templates/` |
| 模块专用规则 | `.codebuddy/rules/` |
| 流程技能 | `.agents/skills/` |
| 问题观察 | `docs/observations.csv` |
| 只读 API 契约 | `web/static/api-docs.json` |

## 执行清单

- 非 trivial 变更先读宪法 / 架构 / ADR，再按模板创建 `specs/NNN-slug/`；每个拆分功能在独立分支或 worktree 中按宪法 §14.3 六步循环执行（失败 / 验收证据 → 最小实现 → 快速检查 → 独立环境集成测试 → 检查点 → 下一功能）。
- 每条架构事实标注文件依据（路径 / 符号）；无证据的内容写「架构提案 / 待验证」；新项目不得把提案写成既定事实。
- 每个拆分功能完成后复盘，把脱敏问题写入 `docs/observations.csv`（字段：`id,first_seen,task_id,fingerprint,severity,occurrences,evidence,status,handled_by,rule_target`）；同 fingerprint 归并；P0/P1 立即处理；P2/P3 累计 ≥3 次达阈值；达阈值后只生成修改建议，由负责人审批，状态记 `promoted` / `closed`，不删除记录。
- 规则落位：长期原则 → 宪法；短规则 → AGENTS；模块规则 → `.codebuddy/rules/` 或 Skill；机械可检查 → 测试 / linter / hook / `verify.sh`；权限 → sandbox / settings / IAM / 代理 / 密钥管理器；审批 → CODEOWNERS 负责人审批 + spec / PR 记录（**不修改 GitLab 配置**）。
- 自动化测试：`tests/`（pytest）由 `verify.sh` 自动运行；新功能先建立失败测试 / 验收证据，优先把可复用用例加入 `tests/`。
- 只读接口变更必须同步 `web/static/api-docs.json`；用户可见行为 / 配置变更必须同步 `README.md` 与 `README.en.md`。
- 文档中禁止出现真实 API Key / 明文 SECRET_KEY；示例 Key 只用 `owk_your_key_here`。

## 验证

```bash
./scripts/verify.sh
./run.sh python scripts/check_docs.py
```

`check_docs.py` 会校验必需文档、相对链接、宪法 / AGENTS 关键条款、ADR / 模板结构、`docs/observations.csv` 字段与枚举、`.codebuddy/rules/`、占位 Key 扫描与 `api-docs.json` 只读方法。
