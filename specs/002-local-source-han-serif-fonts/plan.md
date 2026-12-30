# 实施计划：本地化思源宋体并移除 Google Fonts

- **Spec**：`specs/002-local-source-han-serif-fonts/spec.md`（同目录）
- **作者**：项目负责人 / AI 执行
- **日期**：2026-12-30
- **状态**：实施中
- **关联 ADR**：拟新增 `docs/adr/0010-local-source-han-serif-fonts.md`

## 1. 宪法合规检查

- [x] 未削弱只读 API Key / 文档保护 / 锁定文章 / 内容加密
- [x] 未削弱限流 / CSRF / 安全响应头 / 上传 / DOMPurify / Mermaid / SSRF
- [x] 未从 CDN 引入资源；CSP 从允许 Google 字体收紧为仅 `'self'`（Vditor 3 个 sha256 保持不变）
- [x] 未提交 `.env` / 密钥 / 数据 / 模型 / 真实 API Key
- [x] 已识别文档同步（宪法 §13.2、架构 §2.1/§4.2/§12、ADR 0010、README）
- [x] 仅使用当前任务必要文件与真实证据；未读取 `.env` / 生产数据 / 无关目录
- [x] 每条架构事实标注文件依据
- [x] 需人工审批动作：引入新字体文件（负责人已明确指示改用思源宋体）
- [x] 本阶段修改业务前端/后端 CSP 属于负责人明确要求的实现变更

## 2. 影响范围

### 2.0 架构事实与证据

| 事实 / 假设 | 文件依据 | 状态 |
|---|---|---|
| Google Fonts 引用位置 | `web/templates/index.html:8-10` | 已验证 |
| CSP 外部域名位置 | `src/ops_wiki/core/app.py::_APP_CSP` | 已验证 |
| 字体 CSS 变量位置 | `web/static/css/style.css`（`--font-family`、`--font-display`） | 已验证 |
| 字体下载源 | 思源宋体 Google 发行版 Noto Serif SC（与 Adobe Source Han Serif 同源）：`fonts.gstatic.com` 完整 TTF（Regular/Bold，各 ~14.8MB）+ `google/fonts` `ofl/notoserifsc/OFL.txt`；本地转 woff2（5.5MB / 5.7MB） | 已验证（TTF `0x00010000` / woff2 `wOF2` 魔数与文件大小） |

### 2.1 文件清单

| 文件 | 变更类型 | 说明 |
|---|---|---|
| `web/templates/index.html` | 修改 | 移除 Google Fonts preconnect / stylesheet |
| `web/static/css/style.css` | 修改 | 添加 `@font-face`，字体变量改思源宋体栈 |
| `src/ops_wiki/core/app.py` | 修改 | CSP 移除 Google 域名，`font-src 'self'` / `connect-src 'self'` |
| `web/static/vendor/fonts/source-han-serif/*` | 新增 | `NotoSerifSC-Regular.woff2` / `NotoSerifSC-Bold.woff2` / `OFL.txt` |
| `tests/test_core_security.py` | 新增 / 修改 | 断言无外部字体域名、本地字体存在、CSP 正确 |
| `scripts/verify.sh` | 修改 | 增加本地字体检查（无外部字体域名 + 字体文件存在） |
| 文档 | 修改 | 宪法 / 架构 / ADR 0010 / 规则 / README / observations |

### 2.2 数据模型与迁移

- 无。

### 2.3 接口契约

- 无 API 变更。

### 2.4 前端与 i18n

- 不新增文案，不修改 i18n key；仅字体族与资源引用变化。

### 2.5 功能拆分与分支计划

| 拆分功能 | 独立验收标准 | 分支 / worktree | 失败测试 / 验收证据 | 独立集成环境 | 检查点 / 回滚 |
|---|---|---|---|---|---|
| F1 移除 Google Fonts + CSP 收紧 | 无外部字体域名，CSP `font-src 'self'` | 当前工作分支 | 自动化断言先失败再通过 | 本地 app / 测试 | git 还原三个文件 |
| F2 本地 vendor 思源宋体 + CSS | woff2 合法、@font-face 生效、变量切换 | 当前工作分支 | 文件存在与 CSS 断言 | 同上 | 删除 vendor 目录并还原 CSS |
| F3 门禁与文档同步 | verify.sh + pytest + check_docs 全绿 | 当前工作分支 | 实际命令输出 | 本地解释器 | 还原门禁/文档 |

## 3. 技术方案

### 3.1 后端

- `_APP_CSP`：
  - `style-src 'self' 'unsafe-inline'`
  - `font-src 'self'`
  - `connect-src 'self'`
  - `img-src` 保留现状（外链图片可显示；不是字体请求）。
- 不变更其余安全头。

### 3.2 前端

- `@font-face` 使用 `font-family: 'Noto Serif SC'`（文件为 Noto Serif SC woff2），400/700 两个 woff2，`font-display: swap`。
- `--font-family` / `--font-display` 改为 `'Source Han Serif SC', 'Noto Serif SC', 'Songti SC', 'SimSun', serif`；保留现有字号/颜色令牌与 monospace 代码栈。

### 3.3 数据与迁移

- 无。

### 3.4 安全与权限

- 收紧 CSP 外部字体域名；字体本地同源加载；补充字体许可文件；无新增网络请求。

## 4. 实施步骤

1. 下载并校验思源宋体 OTF 与 LICENSE 到独立临时目录，转 woff2 后移入 vendor。
2. 修改 `index.html`、`style.css`、`core/app.py`。
3. 添加自动化断言与 `verify.sh` 本地字体检查。
4. 运行 pytest 与 `./scripts/verify.sh`。
5. 同步文档与观察记录。

## 5. 测试与回归计划

| 类型 | 用例 / 命令 | 预期 |
|---|---|---|
| 必跑门禁 | `./scripts/verify.sh` | 全绿（含本地字体检查 + pytest） |
| 字体检查 | 断言无 `fonts.googleapis.com` / `fonts.gstatic.com`；字体文件存在 | 通过 |
| 安全头 | CSP 测试：`font-src 'self'`、`connect-src 'self'`、Vditor 3 哈希仍在 | 通过 |
| 手工 / 浏览器 | 离线加载页面，中文渲染为思源宋体，Network 无外部字体请求 | 通过（本地验证说明） |

## 6. 文档同步清单

- [x] `docs/constitution.md`：§13.2 外部依赖表移除 Google Fonts、新增本地字体；§5.3/§7 如涉及
- [x] `docs/adr/0010-local-source-han-serif-fonts.md`
- [x] `docs/architecture.md`：§2.1 / §4.2 / §12 / §17
- [x] `.codebuddy/rules/frontend-i18n.md`、Skill 红线速查
- [x] `README.md` / `README.en.md`（如提及字体 / vendor）
- [x] `docs/observations.csv`（OBS-002）

## 7. 风险与回滚

| 风险 | 概率 / 影响 | 缓解 | 回滚 |
|---|---|---|---|
| 字体文件过大影响仓库 / 加载 | 中 / 低 | woff2 压缩、仅 400/700、`font-display: swap` | 还原 vendor + CSS |
| 字体渲染与既有布局差异 | 中 / 低 | 设计令牌仅换字族；浏览器检查关键页 | 还原 CSS / HTML |
| 下载文件损坏 / 来源不符 | 低 / 中 | 独立临时目录下载、校验 woff2 魔数与大小、保留 LICENSE | 删除文件重下 |

## 8. 待决问题

无。
