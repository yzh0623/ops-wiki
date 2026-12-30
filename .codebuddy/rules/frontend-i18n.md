# 前端、i18n 与内置 API 文档模块规则

- **适用范围**：`web/templates/index.html`、`web/static/js/*`（除 editor 的专用规则见 `editor-rendering.md`）、`web/static/css/style.css`、`web/static/api-docs.json`、`src/ops_wiki/services/i18n.py`。
- **必读**：宪法 §5.5、§7、§13.2；架构 §12、§13。

## 模块事实与证据入口

| 主题 | 文件依据 |
|---|---|
| SPA 壳 / 弹窗 / 顶栏 / toast | `web/templates/index.html` |
| 设计令牌与全部样式 | `web/static/css/style.css` |
| 前端模块 | `web/static/js/{i18n,auth,editor,ai,tree,semantic,images,api_docs,app}.js` |
| 后端翻译出口 | `src/ops_wiki/services/i18n.py`、`core/app.py::I18nJSONProvider` |
| 只读 API 文档唯一数据源 | `web/static/api-docs.json`（6 个 group） |
| 渲染器 | `web/static/js/api_docs.js`（不得写死接口文案） |
| 本地字体（思源宋体 Noto Serif SC） | `web/static/vendor/fonts/source-han-serif/`（Regular/Bold woff2 + OFL.txt）、`web/static/css/style.css` `@font-face`；禁止 Google Fonts / 外部字体域名 |

## 执行清单

- 设计语言 Ink & Paper：颜色 / 字号 / 字体只通过 `style.css` 的 CSS 变量（`--color-*`、`--font-size-*`、`--font-display`）引用，禁止组件内硬编码色值。
- 顶栏只保留语言胶囊 + 账号胶囊；账号操作必须在 `#user-menu` 下拉（`aria-expanded`、`Esc` / 外部点击收起），禁止平铺。
- 全部界面文案走 i18n：`data-i18n*` / `I18n.t()`；新增中文同步 `services/i18n.py` 的 `EN` / `PATTERNS`；双语文案与 key 对齐。
- Toast 固定在顶栏之下 `top: calc(var(--topbar-height) + 12px)`，不遮挡账号区。
- 只读 API 文档：只登记只读接口；新增 / 修改接口同步 `api-docs.json`、`docs/architecture.md` §13；每个接口含参数、响应、curl / Python / Java 样例；示例 Key 只用 `owk_your_key_here`，站点地址用 `location.origin`；禁止在 JSON / 界面 / README 宣称可写能力。
- 字体统一本地 vendor 思源宋体（Noto Serif SC，SIL OFL 1.1）；禁止 Google Fonts / 外部字体域名；CSP 为 `style-src 'self' 'unsafe-inline'; font-src 'self'; connect-src 'self'`。
- 第三方 / 外部资源（含字体、SMTP、外部 API / 域名）新增前需 CODEOWNERS 负责人审批（宪法 §13.5）；不得使用 CDN。

## 验证

```bash
./scripts/verify.sh
./run.sh python scripts/check_i18n.py
```

回归宪法 §11.2「前端设计 / i18n」「只读 API 文档」：中英切换刷新、6 个 Tab、路径 / 参数 / 样例渲染、`api-docs.json` 与端点一致。
