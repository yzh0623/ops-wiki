# 0011. 引入 pytest 自动化测试与本地验证门禁

- **状态**：已接受
- **日期**：2026-12-30
- **决策者**：项目负责人（用户明确要求）
- **关联**：宪法 §11、§13.5、§14.3；架构 §3.1、§15；`specs/001-automated-tests/`

---

## 背景

- 宪法 §14.3 要求每个拆分功能先建立失败测试或验收证据，但仓库此前没有自动化测试目录 / 框架，`scripts/verify.sh` 只做文档、i18n、语法与仓库卫生检查。
- 关键安全红线（只读 API Key 守卫、账号强制改密、文档保护、锁定文章排除、CSP / 本地字体）需要可重复、隔离的回归手段。
- 负责人明确要求加入自动化测试，同时明确**不修改 GitLab 任何配置**（不添加 GitLab CI、分支保护或部署审批）。

## 决策

1. **框架与依赖**：采用 `pytest==9.2.0`（加入 `requirements.txt`）；`pytest.ini` 配置 `testpaths = tests`、`pythonpath = src`、`addopts = -q`。
2. **隔离夹具（`tests/conftest.py`）**：
   - 在导入 `ops_wiki.core.config` 之前设置 `OPS_WIKI_ENV_FILE`（指向不存在的临时文件）、`OPS_WIKI_DATA_DIR`（临时目录）、测试 `OPS_WIKI_SECRET_KEY`、`OPS_WIKI_COOKIE_SECURE=0`、`OPS_WIKI_EMBED_WARMUP=false`、`OPS_WIKI_ALLOW_REGISTRATION=0`；
   - 每个测试前清空业务表并重新执行 `_bootstrap_admin()`，重置进程内限流器；
   - 测试禁止读取 `.env`、生产数据、数据库、密钥。
3. **初始覆盖范围**：
   - `tests/test_core_security.py`：健康检查、安全响应头、CSP（无外部字体域名、保留 Vditor 哈希）、同源校验、本地思源宋体文件存在与合法 woff2；
   - `tests/test_api_key_readonly.py`：有效 Key GET 放行、Bearer 认证、写方法 / 图片 / 阅读位置拦截、无 Key / 无效 Key 401；
   - `tests/test_accounts.py`：引导管理员强制改密、初始密码写拦截、管理员自我保护、邮箱绑定后别名失效、新建用户预置 Key、停用后 Session 与 Key 即时失效；
   - `tests/test_document_protection.py`：受保护子树隐藏与历史授权收回、API 列表 / 详情 / 搜索排除、禁止分享 / 授权 / 转让、锁定文章 API 403、阅读位置仅 Web 可写；
   - `tests/test_crypto.py`：AES-256-GCM + RSA-2048 OAEP 混合加密 roundtrip 与错误私钥拒绝。
4. **门禁接入**：`scripts/verify.sh` 增加 `pytest` 步骤；本地验证即完整门禁，**不添加 / 修改 GitLab CI 或任何 GitLab 配置**。
5. **后续要求**：新功能按宪法 §14.3 先建立失败测试或验收证据，可复用用例优先加入 `tests/`；浏览器 E2E 与 embedding 模型推理测试暂不纳入本轮。

## 后果

### 正面

- 关键安全与权限行为获得可重复、隔离的自动化回归；`verify.sh` 失败即阻断。
- 测试使用临时数据目录与临时密钥，避免触碰 `.env` 与生产数据。
- 测试中发现「同一测试 client 带 Session Cookie 会掩盖 API Key 鉴权」的问题，已用独立无 Session client 固化正确测试方式（观察记录 OBS-001）。

### 负面 / 权衡

- 测试套件运行约 8 秒（每次测试重建管理员需生成 RSA 密钥对）。
- 初始覆盖不含浏览器 E2E、Playwright、embedding 模型推理 / 语义检索全链路，后续需按功能补充。
- pytest 加入运行依赖；新环境需 `./run.sh setup` 安装依赖。

## 约束与合规

- 测试不得读取 `.env` / 密钥 / 生产数据 / 无关目录；不得把真实 API Key 写入测试或文档。
- 不修改 GitLab 配置（无 GitLab CI / 分支保护 / 部署审批）；审批按 CODEOWNERS 负责人 + spec / PR 记录。
- 验证结果必须来自实际执行，禁止伪造。

## 参考

- `pytest.ini`、`tests/`、`requirements.txt`
- `scripts/verify.sh`
- `specs/001-automated-tests/`
- `docs/observations.csv`（OBS-001）
