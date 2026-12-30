# 特性规格：引入自动化测试（pytest）

- **编号**：001
- **状态**：实施中
- **作者**：项目负责人 / AI 执行
- **创建日期**：2026-12-30
- **更新日期**：2026-12-30
- **关联 ADR**：拟新增 `docs/adr/0011-automated-tests.md`

## 1. 背景与问题

- 宪法 §14.3 要求每个拆分功能先建立失败测试或验收证据；但仓库当前没有 `tests/`、没有 pytest 依赖，`scripts/verify.sh` 只覆盖文档 / i18n / 语法 / 仓库卫生检查。
- 需要可重复、隔离、不会读取 `.env` 或生产数据（`/home/ubuntu/prod/data/ops-wiki`）的自动化回归，覆盖只读 API Key、账号闭环、文档保护、CSP/本地字体等核心安全红线。

### 1.1 事实、证据与假设

| 类型 | 描述 | 证据 | 验证状态 |
|---|---|---|---|
| 既有事实 | 仓库无测试目录与 pytest 依赖 | `requirements.txt`、`scripts/verify.sh` | 已验证 |
| 既有事实 | `create_app()` 读取 `OPS_WIKI_ENV_FILE` / `OPS_WIKI_DATA_DIR` / `OPS_WIKI_SECRET_KEY`，可注入临时环境 | `src/ops_wiki/core/config.py` | 已验证 |
| 既有事实 | 引导管理员 `admin/123456` 首次登录 `must_change_password=True` | `src/ops_wiki/core/app.py::_bootstrap_admin`、`routes/auth.py` | 已验证 |
| 既有事实 | 只读守卫拦截 API Key 所有非 GET/HEAD/OPTIONS | `src/ops_wiki/core/app.py::_enforce_api_key_read_only` | 已验证 |
| 假设 | 测试只使用临时数据目录与独立进程内状态，不触碰生产数据 | 测试隔离设计 | 待验证（由实现验证） |

## 2. 目标与非目标

### 2.1 目标

- 引入 `pytest` 并纳入 `scripts/verify.sh`。
- 建立隔离测试环境（临时 `OPS_WIKI_DATA_DIR`、临时 `OPS_WIKI_ENV_FILE`、独立测试 `SECRET_KEY`、关闭 warmup）。
- 初始覆盖：只读 API Key 守卫、账号闭环、文档保护 / 锁定文章、加密工具、阅读位置 Web-only、CSP 与本地字体、基础安全头/同源校验。
- 不修改业务代码；仅新增测试、配置与门禁接入。

### 2.2 非目标

- 不接入 GitLab CI / 分支保护（负责人明确不修改 GitLab）。
- 不做浏览器 Playwright E2E、embedding 模型推理 / 语义检索全链路（模型体积大且可选）。
- 不修改现有业务逻辑。

## 3. 用户与使用场景

| 角色 | 场景 | 期望结果 |
|---|---|---|
| 开发者 / AI | 修改守卫、权限、账号、字体/CSP 后运行 `./scripts/verify.sh` | 自动执行测试并失败即阻断 |
| 项目负责人 | 本地确认回归结果 | 输出真实通过 / 失败结果，不伪造 |

## 4. 功能需求（FR）

| ID | 需求描述 | 优先级 |
|---|---|---|
| FR-1 | 新增 `pytest.ini` 与 `tests/`，导入路径指向 `src/` | 必须 |
| FR-2 | 测试环境使用临时数据目录、临时 `OPS_WIKI_ENV_FILE`，禁止读取 `.env` / 生产数据 | 必须 |
| FR-3 | 测试覆盖 API Key 只读守卫（GET 放行、写方法 403、无 Key / 无效 Key 401） | 必须 |
| FR-4 | 测试覆盖账号闭环（强制改密写拦截、初始密码、管理员自我保护、别名绑定邮箱后失效） | 必须 |
| FR-5 | 测试覆盖文档保护（祖先链、收回授权、API 隐藏 / 403、搜索排除、禁止分享 / 授权 / 转让）与锁定文章 API 403 | 必须 |
| FR-6 | 测试覆盖加密工具 roundtrip、阅读位置仅 Web 会话可写、CSP 无外部字体域名、思源宋体本地字体存在 | 必须 |
| FR-7 | `scripts/verify.sh` 增加 pytest 步骤；`requirements.txt` 固定 pytest 版本 | 必须 |
| FR-8 | 同步文档（宪法 / 架构 / ADR / README / 规则） | 必须 |

## 5. 安全、权限与宪法合规

- 不涉及生产数据读取；测试使用临时目录与临时密钥；测试中不写入真实 API Key / 生产账号。
- 对应宪法 §2.6、§4.6、§11、§14.3；不偏离宪法。
- 读取边界：仅使用当前任务所需文件与真实证据；未读取 `.env`、生产数据库 / 数据目录或无关目录。
- 人工审批：无需额外审批；负责人已明确要求加入自动化测试。

## 6. 验收标准（AC）

- [x] AC-1：`./run.sh python -m pytest` 全部通过（20 passed）
- [x] AC-2：`./scripts/verify.sh` 通过且包含 pytest 步骤（7/7）
- [x] AC-3：测试进程结束后不残留 / 不修改生产数据目录（临时 `OPS_WIKI_DATA_DIR`）
- [x] AC-4：不修改 `src/` / `web/` 业务代码
- [x] AC-5：文档与 `docs/observations.csv` 记录已同步（OBS-001）

## 7. 风险、边界与兼容性

- 风险：`Config` 在导入时读取环境变量 → 必须在 `conftest.py` 导入应用模块前设置临时环境变量。
- 风险：每个测试重建管理员会生成 RSA 密钥对 → 控制测试数量，确保耗时可控。
- 兼容性：仅测试新增，不影响运行时依赖（除 requirements 新增 pytest）。

## 8. 待澄清问题

无。

## 9. 变更记录

| 日期 | 变更 | 作者 |
|---|---|---|
| 2026-12-30 | 初始版本 | 项目负责人 / AI |
