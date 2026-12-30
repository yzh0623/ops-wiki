# 0001. 全局只读 API Key 与默认 Key 预置

- **状态**：已接受
- **日期**：2026-12-29（整理自 2026-12-10 / 2026-12-11 已实现基线）
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §2、§10；架构 §6、§13

---

## 背景

- ops-wiki 需要向机器调用方（如 ai-coach）开放只读文档访问，但写入必须始终由用户在 Web 界面完成。
- 早期实现允许按需创建 API Key；账号闭环后需要每个账号开箱即用、可自助轮换、可审计。
- 文档保护（最高保密）与锁定文章必须在 API 视角下完全不可读，避免通过列表 / 详情 / 标题搜索 / 语义检索 / 索引事件 / 图片等旁路泄露。

## 决策

1. **身份与存储**：`api_key` 表只存 `sha256(plaintext)`、前缀、状态、过期时间与最后使用时间；明文只在创建 / 轮换响应中出现一次。
2. **携带方式**：`X-API-Key: owk_...` 或 `Authorization: Bearer owk_...`。
3. **全局只读守卫**：`core/app.py::before_request` 中 `_enforce_api_key_read_only` 在路由分发前统一拦截：只要请求携带 Key（`g.auth_via_api_key=True`），非 `GET/HEAD/OPTIONS` 一律 `403`。守卫不依赖具体路由，也不允许白名单。
4. **默认 Key 预置**：`provision_user()` 建号时调用 `ensure_default_key()` 预置 `default` Key；启动时为存量用户补齐。轮换走 `POST /api/auth/api-key/regenerate`（限流 5/h），旧 Key 立即失效。
5. **最小暴露**：`GET /api/auth/api-key` 只返回本人前缀 / 时间；管理端只返回 `has_api_key` 布尔；日志只记录前缀。
6. **不可读范围**：受保护子树（按完整祖先链）在列表隐藏、详情 403、标题与语义检索排除、索引事件排除、图片读取 403；锁定文章详情 403、标题与语义检索排除。
7. **回归门禁**：修改守卫 / 鉴权 / 文档保护后必须执行宪法 §2.6 的 9 项 curl 回归。

## 后果

### 正面

- 写能力在架构层面不存在，无法通过新增路由意外开放写接口。
- 每个账号天然具备只读接入能力，无需管理员手工发 Key。
- 哈希存储使数据库泄露不直接暴露可用凭据；轮换可即时止损。

### 负面 / 权衡

- 用户无法再次查看已有 Key 明文，只能轮换；属于有意的安全取舍。
- 只读守卫依赖 `before_request` 顺序；未来新增请求钩子需保持其最先执行。
- 单进程内存限流在轮换接口上有效，多 worker 部署需先重构限流存储。

## 约束与合规

- 红线：不得删除 / 削弱守卫，不得给 API Key 增加写能力或白名单，不得明文存储或向非本人返回 Key 材料，不得在 API 文档宣称可写能力。
- 契约文档唯一数据源为 `web/static/api-docs.json`，只登记只读接口。

## 参考

- `src/ops_wiki/services/api_key.py`
- `src/ops_wiki/core/app.py::_enforce_api_key_read_only`
- `src/ops_wiki/routes/auth.py`（`/api-key`、`/api-key/regenerate`）
- `scripts/manage_api_key.py`
