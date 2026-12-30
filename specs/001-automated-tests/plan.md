# 实施计划：引入自动化测试（pytest）

- **Spec**：`specs/001-automated-tests/spec.md`（同目录）
- **作者**：项目负责人 / AI 执行
- **日期**：2026-12-30
- **状态**：实施中
- **关联 ADR**：拟新增 `docs/adr/0011-automated-tests.md`

## 1. 宪法合规检查

- [x] 未削弱只读 API Key 守卫 / 未给 API 增加写能力
- [x] 未破坏文档保护 / 锁定文章 / 内容加密 / Session 兼容
- [x] 未削弱限流 / 同源校验 / 安全响应头 / 上传 / DOMPurify / Mermaid / SSRF
- [x] 未从 CDN 引入资源（字体改为本地 vendor，见 spec 002）
- [x] 新增中文文案已同步 `services/i18n.py`（本次不新增界面文案）
- [x] 未提交 `.env` / 密钥 / 数据文件 / 模型 / 真实 API Key
- [x] 已识别需同步的文档（宪法 / 架构 / ADR / README / observations）
- [x] 仅使用当前任务必要文件与真实证据；未读取 `.env` / 密钥 / 生产数据 / 数据库 / 无关目录
- [x] 每条架构事实已标注文件依据；无依据的假设已标为「架构提案 / 待验证」
- [x] 已判断并列出宪法 §13.5 需要人工批准的动作（负责人已明确要求加入测试）
- [x] 未在规则 / 目录提案阶段修改业务代码

## 2. 影响范围

### 2.0 架构事实与证据

| 事实 / 假设 | 文件依据 | 状态 |
|---|---|---|
| `create_app` 初始化贯穿 DB / 守卫 / 蓝图 / 引导 | `src/ops_wiki/core/app.py::create_app` | 已验证 |
| 配置在导入时读取环境，支持 `OPS_WIKI_ENV_FILE` / `OPS_WIKI_DATA_DIR` | `src/ops_wiki/core/config.py` | 已验证 |
| 默认管理员 `admin/123456` 由 `_bootstrap_admin` 创建 | `src/ops_wiki/core/app.py::_bootstrap_admin` | 已验证 |
| API Key 只读守卫在 `before_request` | `src/ops_wiki/core/app.py::_enforce_api_key_read_only` | 已验证 |

### 2.1 文件清单

| 文件 | 变更类型 | 说明 |
|---|---|---|
| `pytest.ini` | 新增 | pytest 配置（testpaths / pythonpath） |
| `tests/conftest.py` | 新增 | 临时环境、app / DB 重置、用户与 Key 辅助 fixtures |
| `tests/test_api_key_readonly.py` | 新增 | 只读守卫与搜索 / 图片 / 阅读位置拦截 |
| `tests/test_accounts.py` | 新增 | 强制改密、管理员自我保护、别名失效、停用失效 |
| `tests/test_document_protection.py` | 新增 | 文档保护、授权收回、锁定文章 API 403 |
| `tests/test_core_security.py` | 新增 | 健康检查、安全头、同源校验、CSP、本地字体 |
| `tests/test_crypto.py` | 新增 | AES-GCM + RSA-OAEP 加解密 roundtrip |
| `requirements.txt` | 修改 | 固定 `pytest` 版本 |
| `scripts/verify.sh` | 修改 | 增加 pytest 步骤 |
| 文档 | 修改 | 宪法 / 架构 / ADR / README / 规则 / observations |

### 2.2 数据模型与迁移

- 无生产数据模型变更；测试使用独立临时 SQLite（`sqlite:/// <tmp>/data/db/wiki.sqlite`）。

### 2.3 接口契约

- 无接口变更。

### 2.4 前端与 i18n

- 无前端文案变更。

### 2.5 功能拆分与分支计划

| 拆分功能 | 独立验收标准 | 分支 / worktree | 失败测试 / 验收证据 | 独立集成环境 | 检查点 / 回滚 |
|---|---|---|---|---|---|
| F1 测试框架与隔离环境 | pytest 可运行、临时数据目录 | 当前工作分支 | `tests/conftest.py` 先跑空测试 | 临时目录（测试启动时创建） | 删除 tests / pytest.ini |
| F2 核心安全 / 账号 / 文档保护测试 | 各类断言通过 | 当前工作分支 | 先写失败断言再验证实现 | 同上 | 还原对应测试文件 |
| F3 门禁与文档同步 | verify.sh 含 pytest 且全绿 | 当前工作分支 | `./scripts/verify.sh` 输出 | 本地项目解释器 | 还原 verify.sh / 文档 |

> 本次为同一天内的小型基础设施变更，按功能拆分校验但合并为一次提交前检查（当前为单人项目，无独立 worktree 也可追溯）。

## 3. 技术方案

### 3.1 后端 / 测试

- `conftest.py` 在导入 `ops_wiki` 前设置 `OPS_WIKI_ENV_FILE`（指向临时不存在文件）、`OPS_WIKI_DATA_DIR`（临时目录）、`OPS_WIKI_SECRET_KEY`（测试值）、`OPS_WIKI_COOKIE_SECURE=0`、`OPS_WIKI_EMBED_WARMUP=false`。
- session 级 `app` fixture 调用 `create_app()`；function 级 autouse fixture 清空业务表并重新 `_bootstrap_admin()`，保证隔离。
- 直接通过 `provision_user()` / `rotate_default_key()` 准备用户 / Key 明文；通过 Flask test client 发请求。
- 不触发 embedding / 网络请求；节点内容尽量留空避免后台索引线程。

### 3.2 前端

- 无业务变更；字体变更见 `specs/002-local-source-han-serif-fonts/`。

### 3.3 数据与迁移

- 无。

### 3.4 安全与权限

- 测试验证只读守卫、强制改密守卫、同源校验、CSP 安全头、文档保护与锁定文章排除；测试断言使用临时数据，不触碰生产。

## 4. 实施步骤

1. 安装并固定 pytest（本地验证环境 + `requirements.txt`）。
2. 创建 `pytest.ini`、`tests/conftest.py` 与核心用例。
3. 运行 pytest 修复隔离 / 断言问题。
4. 将 pytest 接入 `scripts/verify.sh`。
5. 同步文档与观察记录。

## 5. 测试与回归计划

| 类型 | 用例 / 命令 | 预期 |
|---|---|---|
| 必跑门禁 | `./scripts/verify.sh` | 全部通过（含 pytest） |
| 自动化测试 | `./run.sh python -m pytest` | 全部通过 |
| 隔离验证 | 检查临时目录外无写入；未读取 `.env` | 通过 |
| 安全回归 | 宪法 §2.6 相关 API Key 用例、§4.6 账号场景、文档保护 | 自动化覆盖子集通过 |

## 6. 文档同步清单

- [ ] `docs/constitution.md`：§11 自动化测试门禁、§13–§14 相关口径
- [ ] `docs/adr/0011-automated-tests.md`
- [ ] `docs/architecture.md`：§3.1 / §15 测试现状
- [ ] `README.md` / `README.en.md`：pytest 命令与目录说明
- [ ] `docs/observations.csv`：复盘记录

## 7. 风险与回滚

| 风险 | 概率 / 影响 | 缓解 | 回滚 |
|---|---|---|---|
| 测试误读 `.env` / 生产数据 | 低 / 高 | conftest 导入前注入临时 env；禁止使用真实路径 | 删除 tests/config |
| RSA 生成导致测试慢 | 中 / 低 | 控制用例数量、复用 session app | 调整 fixture / 用例 |
| verify.sh 在无 pytest 环境失败 | 中 / 中 | 同步 requirements；`run.sh setup` 安装依赖 | 临时移除 verify 步骤（不推荐） |

## 8. 待决问题

无。
