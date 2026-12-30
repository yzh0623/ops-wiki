# 0009. Vibe Coding 治理、规则晋升、功能拆分与问题观察

- **状态**：已接受
- **日期**：2026-12-30
- **决策者**：项目负责人（用户明确指令）
- **关联**：宪法 §9、§13、§14；`AGENTS.md`；`docs/observations.csv`；`.codebuddy/rules/`；`scripts/check_docs.py`；`scripts/verify.sh`

---

## 背景

- 项目已建立宪法 / 架构 / ADR / spec 模板 / PR 模板的文档体系，但缺少 vibe coding 所需的治理闭环：
  - 启动前必须明确的五个问题（不做什么、本地与第三方边界、客户数据 / 密钥 / 支付 / 生产、平台 / 部署 / 预算、人工审批动作）；
  - AI 扫描与读取边界、架构事实证据要求、「架构提案」与「既定事实」的区分；
  - 规则晋升标准、规则落位映射（宪法 / AGENTS / 模块规则 / 机械检查 / 权限系统 / 审批配置）；
  - 功能拆分原则、独立分支 / worktree 循环、失败处理与检查点；
  - 集中问题观察 CSV 与阈值 / 审批 / 生命周期；
  - 机械门禁与仓库卫生（此前 `.gitignore` 未覆盖 `data/`、`.run/`、`.venv/`、SQLite 等，且仓库无自动化测试）。
- 本轮要求：先扫描并补齐规则与文档，本阶段不修改业务代码。

## 决策

1. **五问事实与审批矩阵**写入宪法 §13：
   - 明确不做范围；本地存储 vs 第三方接口（Google Fonts、可选 SMTP、外链图片、模型 / 依赖初始化下载、本地 LibreOffice；无支付 / 统计 / 遥测 / LLM API）；
   - 客户数据不涉及、支付不涉及、密钥与生产环境涉及（生产 `0.0.0.0:5100`、`/home/ubuntu/prod/data/ops-wiki`）；
   - 平台 / 部署事实与预算约束（预算上限待负责人确认，付费需审批）；
   - 人工审批矩阵（生产部署、不可逆数据、安全 / 权限、依赖升级、第三方接入、付费、读取密钥 / 数据、修改规则、合并受保护分支、网络暴露）。
2. **Vibe Coding 工作纪律**写入宪法 §14：
   - 扫描与证据：先本地只读扫描；最小上下文；架构事实标注文件依据；无依据写「架构提案 / 待验证」；禁止读取 `.env`、密钥、生产数据、数据库、备份与无关目录；规则提案阶段不改业务代码。
   - 规则晋升五条件（反复出现 / 原因稳定 / 不能由机械检查或权限更好解决 / 跨任务 / 负责人同意）与落位映射（宪法 / AGENTS / `.codebuddy/rules/` 或 Skill / 测试 / linter / hook / verify.sh / sandbox / settings / IAM / 代理 / 密钥管理器 / CI 受保护环境 / 部署审批 / 分支保护）。
   - 功能拆分原则（独立实现 / 测试 / 演示 / 接受）、独立分支或 worktree 六步循环、局部集成到完整集成、失败处理决策。
   - 问题观察 CSV：路径 `docs/observations.csv`，固定 10 字段，fingerprint 归并，P0/P1 立即处理，P2/P3 累计 ≥3 次达阈值，AI 只提修改建议、负责人审批，状态 `open / suggested / promoted / closed`，不删除记录。
3. **短规则**同步到 `AGENTS.md`（读取边界、证据、审批、拆分循环、规则与观察、版本记录）。
4. **模块专用规则**放 `.codebuddy/rules/`（README + backend-api / editor-rendering / frontend-i18n / security-accounts / docs-governance），只引用宪法与架构，不重复规范正文。
5. **机械门禁**：
   - `scripts/check_docs.py` 增加：宪法 §13–§14 与 AGENTS 关键引用检查、`docs/observations.csv` 表头 / 列数 / 枚举值校验、`.codebuddy/rules/` 存在性检查、Markdown 链接扫描覆盖 `.codebuddy/`、密钥扫描覆盖 CSV；
   - `scripts/verify.sh` 增加仓库卫生检查（`git ls-files` 不得包含 `.env`、`data/`、`imgs/`、`models/`、`.run/`、`*.sqlite*`）；
   - `.gitignore` 覆盖 `.env` / `.env.*`（保留 `.env.example`）、`.venv/`、`data/`、`.run/`、`models/`、`*.sqlite*`。
6. **已知缺口登记**：
   - 仓库当前无自动化测试目录 / 用例（已在架构 §3.1、§15 记录）；
   - GitLab 分支保护、受保护环境 / 部署审批、CODEOWNERS 审批与 CI 必过 `verify.sh` 需在平台侧启用（仓库当前无 CI 配置，已在宪法 §13.5 记录）；
   - Google Fonts 运行时第三方请求已记录为现有例外，本地化字体列为候选改进（需另开 spec，本轮不改业务代码）。

## 后果

### 正面

- 规则、事实、审批与观察各有唯一归属，AI 与人类可按层读取，减少上下文噪音与规则漂移。
- 读取边界与脱敏观察记录降低密钥 / 生产数据泄露风险。
- 功能拆分与失败处理规则降低大改动失控与不可逆风险。
- 机械门禁（文档 / CSV / 卫生 / 语法 / i18n）可重复执行且可审计。

### 负面 / 权衡

- 增加流程成本：每个拆分功能需复盘并维护观察 CSV、每个非 trivial 变更需 spec / plan / tasks。
- 观察阈值、审批和规则落位需要负责人持续参与；AI 不得自行修改长期规则。
- 部分规则依赖平台设置（GitLab 分支保护 / CI）或宿主权限（sandbox / IAM / 密钥管理器），仓库内只能声明与检查文档，无法本体强制执行。
- 当前缺少自动化测试框架，短期仍需依赖 `verify.sh` 与回归清单；后续需按功能逐步补测试。

## 约束与合规

- 本决策属于负责人明确指示的规则体系增补，不修改业务代码；改动范围限于文档、模板、规则、检查脚本与 `.gitignore`。
- 新增红线（读取密钥 / 生产数据、无证据冒充事实、未经审批执行高风险动作或直接改规则）纳入宪法 §10。
- 后续规则修改必须走宪法 §12 修订流程或负责人当次明确授权。

## 参考

- `docs/constitution.md` §13、§14、§10、§11
- `AGENTS.md`
- `docs/architecture.md` §2.1–§2.2、§3.1、§15
- `docs/observations.csv`
- `.codebuddy/rules/`
- `scripts/check_docs.py`、`scripts/verify.sh`、`.gitignore`

## 后续更新（2026-12-30）

负责人进一步确认并处理了本 ADR 记录的缺口（宪法升级至 v2.2.0）：

- **预算**：暂时没有预算上限；新增付费资源仍需 CODEOWNERS 负责人批准并记录。
- **审批 / GitLab**：审批人按仓库 `CODEOWNERS`；**不修改 GitLab 任何配置**（原「平台侧启用 GitLab CI / 分支保护 / 部署审批」要求取消）。
- **自动化测试**：已引入 `pytest==9.2.0` 与 `tests/` 套件并接入 `scripts/verify.sh`（见 ADR 0011 / `specs/001-automated-tests/`）。
- **Google Fonts**：已移除并改为本地 vendor 思源宋体（Noto Serif SC，见 ADR 0010 / `specs/002-local-source-han-serif-fonts/`）。
- **P2/P3 阈值**：保持同一 `fingerprint` 累计 ≥ 3 次。
