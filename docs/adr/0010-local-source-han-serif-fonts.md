# 0010. 本地化思源宋体并移除 Google Fonts 运行时请求

- **状态**：已接受
- **日期**：2026-12-30
- **决策者**：项目负责人（用户明确指令）
- **关联**：宪法 §5.3、§7.1、§13.2；架构 §2.1、§4.2、§12.2；`specs/002-local-source-han-serif-fonts/`

---

## 背景

- 页面此前在 `web/templates/index.html` 运行时加载 Google Fonts（Plus Jakarta Sans / Fraunces），CSP 放行 `fonts.googleapis.com` / `fonts.gstatic.com`。
- 这属于运行时第三方请求：离线时字体不可用，且浏览器会向第三方暴露访问信息；负责人要求全部改为开源的思源宋体并取消字体联网获取。
- 仓库此前无本地中文字体文件（`web/static/vendor/fonts/` 仅有 KaTeX 数学字体）。

## 决策

1. **字体来源**：使用开源思源宋体的 Google 发行版 **Noto Serif SC**（与 Adobe Source Han Serif 同源、同设计，SIL Open Font License 1.1）。
2. **本地 vendor**：
   - 开发期从 Google 静态字体 CDN（`fonts.gstatic.com`）下载完整 `NotoSerifSC-Regular.ttf`（14.8MB）与 `NotoSerifSC-Bold.ttf`（14.8MB）到独立临时目录，校验 TTF 魔数后本地转换为 woff2（5.5MB / 5.7MB）；
   - 仅将 `NotoSerifSC-Regular.woff2`、`NotoSerifSC-Bold.woff2`、`OFL.txt` 放入 `web/static/vendor/fonts/source-han-serif/`；运行时只读本地静态文件。
3. **样式**：
   - `web/static/css/style.css` 顶部新增 `@font-face`（`font-family: 'Noto Serif SC'`，400 / 700，`font-display: swap`，路径 `../vendor/fonts/source-han-serif/*.woff2`）；
   - `--font-family` 与 `--font-display` 改为 `'Source Han Serif SC', 'Noto Serif SC', 'Songti SC', 'SimSun', serif`；代码块保留 monospace 栈；不改其他设计令牌。
4. **移除外部请求**：
   - `index.html` 删除 Google Fonts 的 preconnect 与 stylesheet 引用；
   - `core/app.py::_APP_CSP` 收紧为 `style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self'`，其余指令（含 Vditor 3 个 sha256 哈希）不变。
5. **验证**：
   - pytest 断言页面 / CSS / CSP 不含 `fonts.googleapis.com` / `fonts.gstatic.com`，字体文件为合法 woff2 且存在；
   - `scripts/verify.sh` 新增本地字体检查步骤（无外部字体域名 + 字体与许可文件存在）。

## 后果

### 正面

- 运行时零外部字体请求，离线 / 内网可用；不向 Google 暴露客户端访问信息。
- CSP 收紧为字体仅 `'self'`，减少外部域名攻击面。
- 字体许可（SIL OFL 1.1）随 vendor 文件保存，来源可追溯。

### 负面 / 权衡

- 仓库增加约 11.6MB 字体文件；Git 体积增大，但换取离线与隐私。
- 仅包含 400 / 700 两个字重；500 / 600 由浏览器按 CSS 字体匹配规则回退到 400 / 700。
- 更新字体需重新下载、校验、转 woff2 并替换 vendor 文件与测试 / 门禁常量（需 spec 记录）。

## 约束与合规

- 不引入 CDN / Google Fonts / 任何外部字体域名；CSP 字体来源仅 `'self'`。
- 不改其他外部依赖边界（可选 SMTP、用户触发的外链图片下载、初始化阶段的模型 / 依赖下载）。
- 不修改设计令牌中的颜色 / 字号体系。

## 参考

- `web/static/css/style.css`（`@font-face`、`--font-family`、`--font-display`）
- `web/templates/index.html`
- `src/ops_wiki/core/app.py::_APP_CSP`
- `web/static/vendor/fonts/source-han-serif/`（字体 + `OFL.txt`）
- `tests/test_core_security.py::test_local_source_han_font_assets`
- `scripts/verify.sh::check_local_fonts`
- `specs/002-local-source-han-serif-fonts/`
