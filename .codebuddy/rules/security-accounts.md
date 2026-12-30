# 安全、账号与权限模块规则

- **适用范围**：`src/ops_wiki/core/app.py`（守卫 / 响应头 / 引导）、`routes/auth.py`、`routes/admin.py`、`services/{security,api_key,users,crypto,protection}.py`、`scripts/{manage_users,manage_api_key,init_security_env}.py`。
- **必读**：宪法 §2–§5、§10、§11、§13.5；架构 §4、§6、§7、§14。

## 模块事实与证据入口

| 主题 | 文件依据 |
|---|---|
| 只读守卫 / 初始密码写拦截 / 同源校验 / 安全头 / CSP | `src/ops_wiki/core/app.py` |
| 引导管理员 / 迁移 / 默认 Key 补齐 | `src/ops_wiki/core/app.py::_bootstrap_admin`、`_migrate_schema` |
| API Key 生成 / 校验 / 轮换 | `src/ops_wiki/services/api_key.py` |
| 统一建号 / 初始密码 | `src/ops_wiki/services/users.py::provision_user`、`DEFAULT_PASSWORD` |
| 加密 | `src/ops_wiki/services/crypto.py` |
| 受保护子树 | `src/ops_wiki/services/protection.py` |
| 限流 / 同源 / 密码策略 | `src/ops_wiki/services/security.py` |
| 账号 / 管理路由 | `src/ops_wiki/routes/auth.py`、`routes/admin.py` |

## 执行清单

- 修改守卫 / 鉴权 / 文档保护后：**必须**实测宪法 §2.6 的 9 项 curl 用例（带 Key `/auth/me`、`/nodes?flat=true`、受保护 / 锁定 403、标题 / 语义搜索排除、写方法 403、无 Key / 无效 Key 401、Session 兼容、受保护节点分享 / 批量授权 / 转让 403）。
- 账号改动：回归宪法 §4.6（引导弹窗首登消失、别名绑定后失效、邮箱不可解绑、重置强制改密、初始密码写拦截 403、角色保护、停用后 Session 与 Key 立即失效）。
- 建号只走 `provision_user()`；不得绕过 RSA 密钥对 / 强制改密 / 默认 Key 预置。
- 不得删除 / 绕过 `_enforce_initial_password_change`；不得给只读守卫开白名单或提前返回；守卫内只用 `current_user.get_id()`。
- 密钥：`SECRET_KEY` 仅来自 `.env` / 环境变量；不得恢复源码兜底、不得提交 `.env`；API Key 只存 sha256 与前缀，明文仅一次性展示；用户 AI 供应商 API Key 用 RSA 公钥加密存储且不回显明文，AI 接口拒绝 API Key 且仅所有者未锁定节点可用（细则见 `ai-features.md`）。
- 生产配置 / 监听地址（当前 `0.0.0.0:5100`）/ `SECRET_KEY` 轮换 / 权限模型变更：需负责人审批（宪法 §13.5）。
- 读取边界：不读取 `.env`、数据库、生产数据、备份；测试使用临时数据目录与临时 Key，禁止真实凭据进文档 / 日志 / Git。

## 验证

```bash
./scripts/verify.sh
./run.sh python scripts/check_i18n.py
```

并执行宪法 §11.2 的安全相关回归（限流 / CSRF / 安全头 / 上传 / 权限隔离）与 §2.6 九项 curl 用例。
