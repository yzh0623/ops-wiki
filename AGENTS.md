# AGENTS.md —— ops-wiki 开发入口

> **冲突顺序**：用户当前指令 > [docs/constitution.md](docs/constitution.md)（项目宪法） > 本文件 > [docs/architecture.md](docs/architecture.md) / ADR / 模板 > 现有代码。
> **修订**：2026-12-30（增补 Vibe Coding 治理；引入 pytest 自动化测试、本地思源宋体；新增用户级 AI 供应商与全文润色 / 校验 / 选中润色；完整条文见宪法 §13–§14）。
> **说明**：本文件只做导航与工作流约定，**不再承载大段规范正文**；任何约束冲突以宪法为准。

---

## 1. 一句话定位

ops-wiki 是**知识与长期记忆的唯一真相源**：账号体系、权限、加密文章、语义检索。对外只向机器调用方（如 ai-coach）提供**只读 API**；写入只能由用户经 Web 界面完成。

**绝对规则：API 调用只拥有只读权限。任何让 API 获得写能力的改动都是违规。**

不纳入本项目的领域：语音、会话、面试记录。

**项目事实速览（详见宪法 §13）**

- **本地存储**：SQLite（业务 + 向量）、图片、本地 embedding、前端依赖与字体（思源宋体 Noto Serif SC）全部本地化；**第三方 / 外部调用**仅：可选 SMTP 邮件、外链图片下载、模型 / 依赖下载（仅初始化阶段）、用户配置的 AI 供应商接口（OpenAI SDK）、全文校验的 Bing 网页搜索。运行时无 Google Fonts / 外部字体请求；不涉及客户数据、支付、统计 / 遥测 / 其他 LLM API。
- **生产环境**：涉及。当前生产 `0.0.0.0:5100`、`OPS_WIKI_DATA_DIR=/home/ubuntu/prod/data/ops-wiki`；生产数据与密钥默认禁止 AI 读取。
- **平台 / 部署 / 预算**：Linux 单机 + `./run.sh`（gunicorn 单 worker 8 线程）；**暂时没有预算上限**（负责人 2026-12-30 确认），新增付费资源仍须审批；不修改 GitLab 任何配置（无 GitLab CI / 分支保护 / 部署审批）。
- **审批 / 需要人批准的动作**：审批人按根目录 `CODEOWNERS`。生产部署 / 不可逆数据 / 权限安全变更 / 依赖升级 / 第三方接入 / 付费 / 读取密钥或生产数据 / 修改长期规则 / 合并受保护分支须负责人批准（spec / PR 记录），见宪法 §13.5 审批矩阵。

---

## 2. 文档地图（按需阅读）

| 文档 | 何时必读 | 权威内容 |
|---|---|---|
| [docs/constitution.md](docs/constitution.md) | **任何变更前**；安全 / 权限 / 账号 / 编辑器 / 前端 / API 文档相关改动 | 不可变边界、全部基线、回归矩阵、红线、治理与版本规则 |
| [docs/architecture.md](docs/architecture.md) | 修改模块、接口、数据模型、鉴权 / 权限、编辑器管线、检索、导入、运维前 | 现行架构、模块职责、数据模型、流程、接口总览 |
| [docs/adr/](docs/adr/) | 做出或质疑重大架构决策前 | 决策背景、决定、后果、约束（0001–0009） |
| [specs/README.md](specs/README.md) | 开始 non-trivial 变更时 | 规格目录结构、编号 / 状态流转、最小工作流 |
| [templates/](templates/) | 创建 spec / plan / tasks / ADR 时 | 四类模板 |
| [README.md](README.md) / [README.en.md](README.en.md) | 用户可见行为、配置项、命令变化时同步 | 使用、部署、配置说明（中英同步） |
| [web/static/api-docs.json](web/static/api-docs.json) | 新增 / 修改只读接口时同步 | 只读 API 契约唯一数据源 |
| [docs/observations.csv](docs/observations.csv) | 每个拆分功能复盘后记录 | 脱敏问题观察与规则晋升依据（宪法 §14.4） |
| [.codebuddy/rules/](.codebuddy/rules/) | 修改对应模块前 | 模块专用规则（只放局部约定，不复制宪法正文） |
| [scripts/verify.sh](scripts/verify.sh)、[scripts/check_docs.py](scripts/check_docs.py)、[scripts/check_i18n.py](scripts/check_i18n.py) | 每次变更收尾前运行 | 自动化门禁 |

> 项目内文档只允许落在上表规定的目录；历史外部归档（开发过程 / 技术分享）仍可写 `../docs/`，不随仓库发布。

---

## 3. 硬约束速查（完整条文与红线以宪法为准）

- **只读 API**：带 Key 的 `POST/PUT/DELETE/PATCH` 一律 403；守卫在 `core/app.py::before_request`，不得删除 / 白名单 / 改路由依赖；Key 只存 sha256 与明文仅一次性展示；不得明文落库 / 日志 / 前端 / Git。见宪法 §2。
- **文档保护与锁定**：`api_hidden` 按完整祖先链判定，仅所有者 Web 可读；受保护子树禁止分享 / 批量授权 / 转让；锁定文章详情 403、检索排除；不得让 API 或非所有者通过历史授权读取。见宪法 §2.3–§2.4、§3。
- **权限与加密**：AES-256-GCM + RSA-2048；article 自动加密；创建 / 移动 / 导入只能挂自己节点；删除含他人子节点拒绝。见宪法 §3。
- **账号闭环**：建号只走 `provision_user()`；初始密码账号受后端写拦截；`admin` 别名绑定邮箱后失效；邮箱不可解绑；角色保护；公开注册默认关闭。见宪法 §4。
- **安全基线**：`SECRET_KEY` 仅来自 `.env`；监听地址当前 `0.0.0.0:5100`（改前必须问用户）；CSRF 同源校验、安全响应头、限流、上传 64MB/20MB/魔数、SSRF、DOMPurify（缺失 fail closed）、Mermaid `antiscript` + `htmlLabels:false` 不得削弱。见宪法 §5。
- **编辑器**：Markdown 唯一存储格式；所有者 = 本地 Vditor 3.10.8 IR（禁止 CDN，懒加载）；非所有者 = 逐块渲染（`marked → KaTeX → DOMPurify → Mermaid`，单块降级，禁止整页重渲染）；CSP 三个 sha256 哈希不得移除 / 改 `unsafe-inline`；阅读位置仅 Web 可写。见宪法 §6。
- **前端与国际化**：Ink & Paper 令牌禁止硬编码色值；顶栏仅语言胶囊 + 账号下拉（不得平铺按钮）；文案走 i18n，中英同步并通过 `check_i18n.py`；Toast 固定顶栏下方；字体统一为本地 vendor 思源宋体（Noto Serif SC），禁止 Google Fonts / 外部字体域名，CSP `font-src 'self'`。见宪法 §7、§13.2。
- **API 文档**：只登记只读接口；唯一数据源 `web/static/api-docs.json`；`api_docs.js` 不写死文案；示例 Key 只用 `owk_your_key_here`。见宪法 §7.5。
- **AI 功能**：`/api/ai/*` 仅 Web 会话可用，API Key 一律拒绝；AI 供应商配置按用户隔离，API Key 用 RSA 公钥加密存储且不回显明文；AI URL 必须 http/https 公网地址（禁止内网/本机）；仅节点所有者且未锁定文章可用；动作限流 10/min；LLM 输出渲染必须经 DOMPurify fail closed。见宪法 §13.2、§10。
- **读取与证据**：只读当前任务所需文件与真实证据；禁止读取 `.env`、密钥、生产数据库 / 数据目录、客户数据、备份与无关目录（除非用户当次明确批准并脱敏）；每条架构事实标注文件依据，无依据写「架构提案 / 待验证」。见宪法 §14.1。
- **规则与观察**：同一 `fingerprint` 归并；P0/P1 立即处理，P2/P3 累计 ≥3 次达阈值；达阈值后 AI 只生成「修改建议」，由负责人审批，不得直接改规则；处理完标 `promoted` / `closed`，不删除记录；去向映射见宪法 §14.2。见宪法 §14.4。
- **红线清单**：见宪法 §10（违反即拒绝合并 / 回滚）。

---

## 4. 工作流（Spec-Driven）

### 4.1 判定变更级别

- **Trivial**（可跳过 spec）：错别字、注释、纯样式微调、不改变行为的重构。仍必须跑 `./scripts/verify.sh`。
- **Non-trivial**（必须走完整流程）：新功能、跨模块修改、接口 / 数据模型 / 迁移、认证 / 权限 / 安全 / 文档保护、编辑器 / 渲染管线、依赖升级、运行方式变化。边界模糊按 non-trivial 处理。
- **提案阶段**：生成规则 / README / 目录建议时只改文档与规则，**不修改业务代码**；确认后按 spec 流程实施。

### 4.2 标准步骤

1. **读约束**：`docs/constitution.md` → `docs/architecture.md` → 相关 ADR → 相关代码。
2. **Spec**：复制 `templates/spec-template.md` 为 `specs/NNN-kebab-slug/spec.md`（编号递增，见 `specs/README.md`），写清背景、目标 / 非目标、FR、宪法合规、验收标准。
3. **Plan**：复制 `templates/plan-template.md` 为同目录 `plan.md`，完成「宪法合规检查」、影响范围、迁移 / 回滚、测试与回归计划、文档同步清单。
4. **Tasks**：复制 `templates/tasks-template.md` 为同目录 `tasks.md`，拆成可验证原子任务。
5. **Implement**：按任务实施；发现约束冲突先更新 spec / 宪法（走修订流程），不得静默偏离。
6. **Verify**：运行 `./scripts/verify.sh` 与宪法 §11.2 对应回归矩阵；把实际结果记录到 `tasks.md` 的「验证记录」。**禁止伪造验证结果**。
7. **Sync docs**：按下方同步表更新架构 / ADR / `api-docs.json` / README / spec 状态。
8. **PR**：使用 `.github/pull_request_template.md` 自检并附验证命令与结果。

### 4.3 拆分功能执行循环（独立分支 / worktree）

每个拆分的功能须可独立实现、独立测试、独立演示、独立接受；每个功能做局部集成，全部完成后做完整集成。每次只在一个独立分支或 worktree 中完成：

1. 建立失败测试或验收证据；
2. 做最小实现；
3. 自行运行快速检查并迭代；
4. 在独立环境运行相关集成测试；
5. 通过后形成可恢复检查点；
6. 自动进入下一个功能。

失败处理：工作量小 → 回到本功能起点检查点；能继续修且不扩范围 → 修到通过；涉及数据 / 权限 / 不可逆动作 → 立即停止并请负责人；连续多次无新证据 → 停止并重新规划。详见宪法 §14.3。

### 4.4 规则晋升与问题观察

- 每个拆分功能完成后复盘，把问题脱敏后写入 `docs/observations.csv`（字段见宪法 §14.4）。
- 只有「反复出现 / 原因稳定 / 不能由测试或权限更好解决 / 跨任务适用 / 负责人同意」才可提升为长期规则。
- 达阈值后 AI 只生成修改建议，由负责人（CODEOWNERS）审批后落位：长期原则 → 宪法；短规则 → 本文件；模块规则 → `.codebuddy/rules/` 或 Skill；机械检查 → 测试 / linter / hook / `verify.sh`；权限 → sandbox / settings / IAM / 代理 / 密钥管理器；审批动作 → 负责人确认 + spec / PR 记录（不修改 GitLab 配置）。

### 4.5 变更域 → 必须同步

| 变更类型 | 必须同步 |
|---|---|
| 只读接口新增 / 修改 | `web/static/api-docs.json`、`docs/architecture.md` 接口总览、宪法 §2.6 相关回归 |
| 架构选择 / 重大取舍 | 新增或更新 `docs/adr/NNNN-*.md`；必要时修订宪法并升版本 |
| 数据模型 / 迁移 | `docs/architecture.md` §5、`core/app.py::_migrate_schema()` |
| 安全 / 权限 / 守卫 / 账号 | 宪法对应条款（修订走流程）、宪法 §11.2 回归实测 |
| 前端文案 / 交互 | `services/i18n.py` 的 `EN` / `PATTERNS`、`index.html` / JS、`check_i18n.py` |
| 用户可见行为 / 配置项 | `README.md` 与 `README.en.md` 同步 |
| 文档体系 / 模板 | `scripts/check_docs.py` 通过；宪法 §12 流程 |

---

## 5. 常用命令

```bash
# 服务生命周期
./run.sh start|stop|restart|status|setup|model|python

# 统一门禁（文档 + i18n + pytest + 语法 + 仓库卫生 + 本地字体）
./scripts/verify.sh

# 单项检查
./run.sh python -m pytest
./run.sh python scripts/check_docs.py
./run.sh python scripts/check_i18n.py

# 账号 / API Key 运维
./run.sh python scripts/manage_users.py list
./run.sh python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
./run.sh python scripts/manage_users.py passwd --email user@example.com
./run.sh python scripts/manage_api_key.py list [--user user@example.com]
./run.sh python scripts/manage_api_key.py revoke <key_id>

# 语义索引 / 模型 / 密钥
./run.sh python scripts/build_vectors.py [--rebuild|--node-id N --force|--prune]
./run.sh python scripts/download_model.py
./run.sh python scripts/init_security_env.py --force
```

- 升级 Vditor 后重算 CSP 哈希的命令见 `README.md`「升级 Vditor 后更新 CSP 哈希」与 `docs/architecture.md` §14.3。
- 项目解释器统一用 `./run.sh python <脚本>`（无需手动激活 conda / venv）。

---

## 6. 文档维护纪律

- **单一事实来源**：同一事实只在一处维护，其他位置用链接引用，禁止复制规范正文。
- **不随意新增文档**：新文档必须落在 `docs/`（宪法 / 架构 / ADR / `observations.csv`）、`specs/`（特性）、`templates/`（模板）、`.codebuddy/rules/`（模块规则）或 `.agents/skills/`（流程技能）；其他位置禁止新增说明文档。
- **长期规则需负责人批准**：修改宪法 / 本文件 / 模块规则 / 检查脚本必须走宪法 §12 修订流程或负责人当次明确指示，AI 只能提出修改建议。
- **修改代码即评估文档**：凡涉及模块职责、数据模型、接口、鉴权 / 权限、编辑器管线、配置项、用户可见行为，必须同步对应文档，否则视为未完成。
- **宪法修订**：采用语义化版本 `MAJOR.MINOR.PATCH`；修订需在 `spec.md` 写动机 + ADR（如涉及架构取舍）+ 更新版本 / 修订历史 + 同步检查脚本，详见宪法 §12。
- **外部归档**：开发过程记录 / 技术分享可继续写入仓库外 `../docs/开发过程/<主题>/` 与 `../docs/技术分享/`（个人归档约定）。

---

## 7. 验收纪律

- 验证结果必须来自实际执行；失败或跳过的检查必须如实报告，禁止伪造。
- 违反宪法 §10 任一红线的变更一律拒绝合并 / 回滚。
- 发现文档与实现不一致时，以安全 / 权限语义为底线先修复实现或文档，不得放任漂移。

---

## 8. 版本记录

| 版本 | 日期 | 说明 |
|---|---|---|
| 1.x | 2026-11-30 ～ 2026-12-11 | 原单体 `AGENTS.md`：公网安全基线、账号闭环、Vditor 编辑面、设计基线、API 文档基线 |
| 2.0 | 2026-12-29 | 拆分为 `docs/constitution.md`、`docs/architecture.md`、`docs/adr/`、`specs/`、`templates/`；本文件收敛为入口与工作流 |
| 2.1 | 2026-12-30 | 增补项目事实速览、读取边界与证据、规则晋升与问题观察、拆分功能循环与审批速查 |
| 2.2 | 2026-12-30 | 确认预算无上限 / 审批按 CODEOWNERS / 不修改 GitLab；加入 pytest 自动化测试；字体改为本地思源宋体、移除 Google Fonts |
| 2.3 | 2026-12-30 | 新增用户级 AI 供应商配置与全文润色 / 全文校验 / 选中文字 AI 润色（OpenAI SDK + Bing 搜索 + 加密 Key + DOMPurify） |
| 2.3.1 | 2026-12-30 | AI 体验迭代：reasoning_effort / 上下文窗口配置化、SSE 流式输出、工具栏图标移入 Vditor、分栏同步滚动、气泡边界与增长修复 |
