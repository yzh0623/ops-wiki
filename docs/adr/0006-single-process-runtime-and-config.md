# 0006. 单 worker 运行时与 `.env` 集中配置

- **状态**：已接受
- **日期**：2026-12-29（整理自 2026-11-30 公网安全基线及既有实现）
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §1.2、§5.1–§5.2、§8；架构 §2、§4、§14

---

## 背景

- 目标部署是个人 / 小团队单机，要求零外部服务、一键启动、配置集中、可迁移。
- 进程内存在 embedding 单例、后台索引队列、事件 deque、滑动窗口限流器；多进程会破坏这些状态。
- 公网访问需要强制的密钥管理、安全响应头、CSRF、限流与上传约束，同时仍要便于本地运行。

## 决策

1. **运行方式**：`run.sh` 负责 `.env` 初始化、Python 环境探测 / 依赖安装、启停与日志 / PID；gunicorn 固定 `-w 1 -k gthread --threads 8` 启动 `wsgi:app`。
2. **配置集中**：所有用户可调项放根目录 `.env`（模板 `.env.example`），`core/config.py::_load_env_file()` 用 `os.environ.setdefault` 读取（支持 `OPS_WIKI_ENV_FILE` 指向测试文件）；相对路径按项目根解析；数据目录默认 `./data`，生产使用 `/home/ubuntu/prod/data/ops-wiki`。
3. **密钥管理**：`OPS_WIKI_SECRET_KEY` 必须来自 `.env` / 环境变量；缺失时 `Config` 直接抛错，源码不保留固定兜底；`scripts/init_security_env.py` 首次生成（权限 600，`.gitignore` 排除）。
4. **数据与代码分离**：SQLite（WAL）、图片、embedding 模型都位于 `OPS_WIKI_DATA_DIR`；不进入 Git。
5. **安全默认**：
   - 绑定地址由 `OPS_WIKI_HOST` 控制（代码默认 `127.0.0.1`；当前生产按用户要求 `0.0.0.0:5100`，修改前必须确认）；
   - 默认关闭公开注册；
   - 非 GET 请求同源校验；CSP + 安全响应头；上传 64MB 请求体 / 20MB 图片 / 魔数校验；
   - `ProxyFix` 默认开启（`OPS_WIKI_TRUST_PROXY=1`），反向代理需限制可达性。
6. **单 worker 约束**：任何改为多 worker 的需求，必须先重构限流器、索引队列 / 事件、embedding 单例为共享状态。

## 后果

### 正面

- 部署简单：一条 `./run.sh start` 完成初始化与启动；备份只需 `.env` + 数据目录。
- 状态一致性高：限流、索引队列、事件、模型单例都在同进程内。
- 密钥与代码分离，克隆仓库即可运行（无隐藏本地路径）。

### 负面 / 权衡

- 无法水平扩展；并发上限受单进程 8 线程与 SQLite 写锁限制。
- 限流、事件在重启后丢失（可接受：仅影响短时体验 / 防护窗口）。
- 绑定地址与 `ProxyFix` 等安全默认需要运维理解；公开暴露时仍需 HTTPS 反代 / 强口令 / 安全组。

## 约束与合规

- 禁止恢复源码固定 `SECRET_KEY`、提交 `.env` 或数据 / 模型；禁止未经用户确认修改监听地址；禁止移除 / 削弱限流、CSRF、安全响应头、上传校验。
- 修改运行方式或依赖栈需通过 spec / ADR 流程。

## 参考

- `run.sh`、`wsgi.py`
- `src/ops_wiki/core/config.py`、`src/ops_wiki/core/app.py`
- `scripts/init_security_env.py`
- `.env.example`
