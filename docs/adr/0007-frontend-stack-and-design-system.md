# 0007. 零构建原生前端与 Ink & Paper 设计系统

- **状态**：已接受
- **日期**：2026-12-29（整理自 2026-12-10 前端设计基线）
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §5.5、§7；架构 §12

---

## 背景

- 项目要求零外部服务、离线可用、无构建步骤；团队规模小，避免 Node 工具链与打包复杂度。
- 视觉需要统一、克制的阅读体验；多语言（中 / 英）必须覆盖全部界面文案与内置 API 文档。
- 需要严格 CSP 与本地依赖，避免 CDN 与任意内联脚本。

## 决策

1. **技术形态**：原生 JS（IIFE 命名空间模块）+ 单页 `web/templates/index.html`；无框架、无构建；第三方依赖全部 vendor 到 `web/static/vendor/`（marked / KaTeX / DOMPurify / Mermaid / Vditor）。
2. **设计语言 Ink & Paper**：
   - 主色：墨蓝 `#14202e`、暖纸 `#faf7f1`、黄铜 `#a9762c`；
   - 颜色 / 字号 / 字体必须通过 `style.css` 的 CSS 变量（`--color-*`、`--font-size-*`、`--font-display`）引用，组件内禁止散落硬编码色值。
3. **顶栏与账号区**：顶栏只保留语言胶囊 + 账号胶囊；账号相关操作（账号、API 使用说明、修复图片、用户管理、登出）收进 `#user-menu` 下拉（`aria-expanded`、`Esc` / 外部点击收起），禁止重新平铺。
4. **国际化**：
   - 前端静态文案用 `data-i18n*` / `I18n.t()`；语言存 `localStorage` + cookie `ops-wiki-lang`；
   - 后端以中文原文为 msgid，`services/i18n.py` 的 `EN` + `PATTERNS` 覆盖，`I18nJSONProvider` 在 JSON 出口翻译 `error` / `message`；
   - `scripts/check_i18n.py` 纳入门禁。
5. **Toast**：固定在顶栏下方 `top: calc(var(--topbar-height) + 12px)`，不遮挡账号区。
6. **内置 API 文档**：唯一数据源 `web/static/api-docs.json`（中英双语，6 个 group）；`api_docs.js` 只取数渲染，不写死文案；示例 Key 固定占位 `owk_your_key_here`；站点地址用 `location.origin`。

## 后果

### 正面

- 无构建依赖，部署即静态文件；审计成本低；离线完全可用。
- 设计令牌集中管理，视觉一致；顶栏简化减少误触与视觉噪音。
- 双语文案与 API 文档可被脚本检查，降低中英漂移。

### 负面 / 权衡

- 无组件框架与类型检查，模块边界依赖 IIFE 与约定；大型功能需自觉拆分。
- 设计改动需同步 CSS 变量与多语言字典；`check_i18n.py` 会拦截遗漏。
- 不支持 CDN 意味着 vendor 升级需手工替换（Vditor 还需重算 CSP 哈希）。

## 约束与合规

- 禁止在顶栏恢复多个并列按钮、禁止绕过设计令牌硬编码配色、禁止把 API 文案写死在 JS、禁止在文档 / 示例中出现真实 Key。
- 前端文案变更必须中英同步并通过 `check_i18n.py`；API 文档变更必须同步 JSON 并通过 6 Tab 回归。

## 参考

- `web/templates/index.html`
- `web/static/css/style.css`
- `web/static/js/*.js`
- `web/static/api-docs.json`
- `scripts/check_i18n.py`
