# 0008. Spec-Driven 文档体系与单一事实来源

- **状态**：已接受
- **日期**：2026-12-29
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §9、§12；`AGENTS.md`；`scripts/check_docs.py`；`scripts/verify.sh`

---

## 背景

- 所有项目约束（定位、安全、权限、账号、编辑器、设计、API 文档、红线、回归清单）此前全部堆在单个 `AGENTS.md` 中，体量大、职责混杂、难以随代码演进。
- 项目准备进入 vibe coding 阶段，需要参考 GitHub spec-kit 的分层模式：宪法 / 架构 / ADR / 特性规格 / 模板 / 自动化门禁。
- 旧规则「本项目内不新增文档；仅维护 README 与 AGENTS」会阻碍新的文档体系，必须被替换。

## 决策

1. **文档分层与单一事实来源**：
   - `docs/constitution.md`：不可变约束、安全 / 权限 / 编辑器 / 设计基线、红线、回归矩阵、治理与版本规则（最高约束）；
   - `docs/architecture.md`：现行系统架构、模块职责、数据模型、流程、接口总览；
   - `docs/adr/NNNN-*.md`：重大架构决策的背景、决策、后果、约束；
   - `specs/NNN-slug/{spec,plan,tasks}.md`：每个 non-trivial 特性的规格、计划与任务（模板在 `templates/`）；
   - `AGENTS.md`：精简入口，提供阅读顺序、工作流、命令与速查，不再承载大段规范正文；
   - `README.md` / `README.en.md`：用户视角使用与部署文档（中英同步）；
   - `web/static/api-docs.json`：只读 API 契约唯一数据源。
2. **工作流**：非 trivial 变更必须经历「读宪法 / 架构 / ADR → spec → plan（含宪法合规检查）→ tasks → 实施 → verify → 同步文档 → PR 模板」；trivial 变更可跳过 spec，但仍须通过门禁。
3. **自动化门禁**：
   - `scripts/check_docs.py`：检查必需文档存在性 / 非空、Markdown 相对链接、宪法必需条款、ADR 编号与必需章节、模板必需章节、文档与 API 示例中无真实 API Key；
   - `scripts/verify.sh`：统一执行 `check_docs.py`、`check_i18n.py` 与 Python 语法编译，任一失败即非零退出；
   - `.github/pull_request_template.md`：把宪法合规、验证结果、文档同步纳入 PR 自检。
4. **治理**：宪法采用语义化版本（MAJOR / MINOR / PATCH），修订需 spec 动机、ADR（如涉及架构取舍）、版本与修订历史更新，并同步模板 / 检查脚本；违反红线一票否决。
5. **旧规则废止**：以本节与宪法 §9 替代「不在项目内新增文档」；仓库外 `../docs/` 仍可作为个人开发过程 / 技术分享归档。

## 后果

### 正面

- 约束、架构、决策、特性方案各归其位，AI 与人类开发者可按需阅读，降低上下文负担。
- 文档漂移可被 `check_docs.py` 部分自动发现（缺失文件、断链、ADR / 模板结构、真实 Key 泄露）。
- 每个特性有可追溯的 spec / plan / tasks，便于评审、复盘与后续迭代。

### 负面 / 权衡

- 增加文档维护成本：代码 / 接口 / 架构变化必须同步对应文档，并在 PR 中勾选。
- 检查脚本只能校验结构性规则，语义准确性仍依赖评审与开发者自觉。
- 需要团队遵守编号与状态约定；`specs/` 会随时间累积，需要定期归档说明。

## 约束与合规

- 禁止在无归属目录新增文档；禁止复制规范正文造成多处真相；禁止伪造验证结果。
- 文档体系变更需通过宪法第 12 节修订流程；`scripts/verify.sh` 必须保持可通过。

## 参考

- `docs/constitution.md`（§9、§12）
- `docs/architecture.md`
- `specs/README.md`
- `templates/spec-template.md`、`templates/plan-template.md`、`templates/tasks-template.md`、`templates/adr-template.md`
- `scripts/check_docs.py`、`scripts/verify.sh`
- `.github/pull_request_template.md`
