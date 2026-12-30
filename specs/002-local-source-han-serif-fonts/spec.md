# 特性规格：本地化思源宋体并移除 Google Fonts

- **编号**：002
- **状态**：实施中
- **作者**：项目负责人 / AI 执行
- **创建日期**：2026-12-30
- **更新日期**：2026-12-30
- **关联 ADR**：拟新增 `docs/adr/0010-local-source-han-serif-fonts.md`

## 1. 背景与问题

- 当前 `web/templates/index.html` 运行时请求 Google Fonts（Plus Jakarta Sans / Fraunces），`core/app.py::_APP_CSP` 放行 `fonts.googleapis.com` / `fonts.gstatic.com`，属于运行时第三方请求，与本地化/离线可用目标不一致。
- 负责人要求：**不用 Google 字体，全部改用开源的思源宋体，字体不再联网获取**。

### 1.1 事实、证据与假设

| 类型 | 描述 | 证据 | 验证状态 |
|---|---|---|---|
| 既有事实 | 页面加载 Google Fonts 两个族 | `web/templates/index.html:8-10` | 已验证 |
| 既有事实 | CSP 放行 Google 字体域名 | `src/ops_wiki/core/app.py::_APP_CSP` | 已验证 |
| 既有事实 | CSS 字体变量使用 Plus Jakarta Sans / Fraunces | `web/static/css/style.css`（`--font-family`、`--font-display`） | 已验证 |
| 既有事实 | 仓库无本地思源宋体文件 | `web/static/vendor/fonts/` 仅 KaTeX 字体 | 已验证 |
| 既有事实（实现后） | 使用思源宋体 Google 发行版 Noto Serif SC（与 Adobe Source Han Serif 同源，SIL OFL 1.1）Regular + Bold；构建期从官方 gstatic 一次性下载完整 TTF，本地校验后转 woff2 vendor | `web/static/vendor/fonts/source-han-serif/`（Regular/Bold woff2 + OFL.txt）、ADR 0010 | 已验证 |

## 2. 目标与非目标

### 2.1 目标

- 移除 `index.html` 的 Google Fonts `<link>` 与 CSP 中的 Google 字体域名。
- 本地 vendor 思源宋体（Noto Serif SC，与 Source Han Serif 同源）Regular / Bold woff2 及 `OFL.txt`。
- `style.css` 用 `@font-face` 引入本地字体，`--font-family` 与 `--font-display` 全部使用思源宋体栈。
- 保持离线可用、无第三方字体请求；同步文档与门禁（检测外部字体域名 + 字体文件存在）。

### 2.2 非目标

- 不引入 Google 字体 / 任何 CDN 字体。
- 不改动其他设计令牌（颜色 / 字号 / 间距）。
- 不做字体子集化（保留 CN 区域完整字符集，避免缺字）。

## 3. 用户与使用场景

| 角色 | 场景 | 期望结果 |
|---|---|---|
| 用户 | 离线 / 内网打开页面 | 中文界面使用本地思源宋体，无外部字体请求 |
| 安全审计 | 检查 CSP 与网络请求 | 无 `fonts.googleapis.com` / `fonts.gstatic.com` |
| 项目负责人 | 升级/替换字体 | 字体文件与许可集中在 `web/static/vendor/fonts/source-han-serif/` |

## 4. 功能需求（FR）

| ID | 需求描述 | 优先级 |
|---|---|---|
| FR-1 | `index.html` 删除 Google Fonts preconnect / stylesheet 引用 | 必须 |
| FR-2 | `core/app.py::_APP_CSP` 改为 `style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self'` | 必须 |
| FR-3 | 本地 vendor `NotoSerifSC-Regular.woff2` / `NotoSerifSC-Bold.woff2` + `OFL.txt`，来源可追溯（思源宋体 Google 发行版 Noto Serif SC，SIL OFL 1.1） | 必须 |
| FR-4 | `style.css` 定义 `@font-face`（400/700，`font-display: swap`）并更新 `--font-family` / `--font-display` 为思源宋体栈 | 必须 |
| FR-5 | 回归：页面无外部字体域名；本地字体文件存在且非空；CSP 不含外部字体域名 | 必须 |
| FR-6 | 同步宪法 §13.2 外部依赖表、架构 §2.1 / §4.2 / §12、ADR 0010、README | 必须 |

## 5. 安全、权限与宪法合规

- 符合宪法 §5.3（CSP 安全响应头不得削弱，本变更收紧外部域名）、§7.1（设计令牌）。
- 不改动业务权限 / 账号 / 内容逻辑；不写入任何密钥 / 生产数据。
- 字体许可证（SIL OFL 1.1）随 vendor 文件保存；不把字体提交到数据目录。

## 6. 验收标准（AC）

- [x] AC-1：`web/templates/index.html`、`web/static/css/style.css`、`src/ops_wiki/core/app.py` 无 `fonts.googleapis.com` / `fonts.gstatic.com`
- [x] AC-2：`web/static/vendor/fonts/source-han-serif/` 含 Regular / Bold woff2 与 `OFL.txt`（许可文件实际命名为 OFL.txt），文件非空且为合法 woff2
- [x] AC-3：CSP 为 `font-src 'self'`、`connect-src 'self'`，无外部字体域名；其余安全头不变
- [x] AC-4：自动化测试验证本地字体与 CSP；`./scripts/verify.sh` 7/7 通过
- [x] AC-5：文档与观察记录已同步（ADR 0010、OBS-002）

## 7. 风险、边界与兼容性

- 字体文件体积较大（CN 全字集），使用 woff2 压缩并在 `@font-face` 用 `font-display: swap`。
- 仅加载 Regular/Bold 两个字重：500/600 由浏览器按 CSS 匹配规则映射到 400/700；如需更多字重后续再评估。
- 回滚：恢复 `index.html` / CSP / CSS 并移除 vendor 字体目录。

## 8. 待澄清问题

无（负责人已明确使用思源宋体并替换 Google 字体）。

## 9. 变更记录

| 日期 | 变更 | 作者 |
|---|---|---|
| 2026-12-30 | 初始版本 | 项目负责人 / AI |
