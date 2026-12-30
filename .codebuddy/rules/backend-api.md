# 后端与 API 模块规则

- **适用范围**：`src/ops_wiki/core/`、`models/`、`routes/`、`services/`、`scripts/` 后端脚本。
- **必读**：宪法 §2–§5、§8、§11、§14；架构 §4–§8、§10–§11、§13。

## 模块事实与证据入口

| 主题 | 文件依据 |
|---|---|
| 应用装配 / 全局守卫 / CSP / 引导 / 迁移 | `src/ops_wiki/core/app.py` |
| 配置与环境变量 | `src/ops_wiki/core/config.py`、`.env.example` |
| 数据模型 | `src/ops_wiki/models/models.py` |
| 文档保护 | `src/ops_wiki/services/protection.py` |
| 只读 API Key / 默认 Key | `src/ops_wiki/services/api_key.py` |
| 建号 / 初始密码 | `src/ops_wiki/services/users.py` |
| 加密 / 限流 / 同源 | `src/ops_wiki/services/crypto.py`、`security.py` |
| 路由 | `src/ops_wiki/routes/{auth,admin,views}.py` |
| 语义检索 | `src/ops_wiki/services/{embedding,chunker,vector_store,indexer,index_queue}.py` |

## 执行清单

- 修改守卫 / 鉴权 / 文档保护 / 账号代码后：实测宪法 §2.6 的 9 项 curl 用例 + §4.6 账号回归 + §11.2 对应项。
- 只读接口新增 / 修改：同步 `web/static/api-docs.json` 与 `docs/architecture.md` §13；`api-docs.json` 只登记 `GET/HEAD/OPTIONS`。
- 新增中文 `error` / `message`：同步 `services/i18n.py` 的 `EN` / `PATTERNS` 并跑 `check_i18n.py`。
- 数据模型 / 迁移：SQLAlchemy 模型 + `db.create_all()`；旧库补列走 `core/app.py::_migrate_schema()`。
- 外部调用 / 第三方接口 / 新依赖：先更新文档并获负责人审批（宪法 §13.2、§13.5）；不得把密钥 / 数据发给第三方。
- 读取边界：不读取 `.env`、数据库、数据目录、备份；每条架构事实引用文件路径 / 符号。

## 禁止事项（引用宪法 §10）

- 不得给 API Key 增加写能力 / 白名单 / 削弱只读守卫；不得明文落库 / 日志 / 前端 / Git。
- 不得让 API 或非所有者读取受保护子树 / 锁定文章；不得绕过 `provision_user()`、强制改密写拦截、`_enforce_initial_password_change`。
- 不得删除 / 削弱限流、CSRF 同源校验、安全响应头、上传校验、SSRF 防护。
- 不得提交 `.env`、密钥、数据文件、模型；不得引入固定 `SECRET_KEY` 兜底。

## 验证

```bash
./scripts/verify.sh
./run.sh python scripts/check_i18n.py
./run.sh python scripts/check_docs.py
```

以及宪法 §11.2 中与本变更域对应的回归项；结果如实记录到 `specs/.../tasks.md`。
