# 编辑器与渲染模块规则

- **适用范围**：`web/static/js/editor.js`、`web/templates/index.html` 编辑区、`web/static/css/style.css` 编辑区样式、`src/ops_wiki/core/app.py::_APP_CSP`。
- **必读**：宪法 §5.5、§6、§7；架构 §9。

## 模块事实与证据入口

| 主题 | 文件依据 |
|---|---|
| 块模型 / 只读渲染 / Vditor / 阅读位置 / 保存 | `web/static/js/editor.js` |
| 编辑区 DOM / 隐藏源缓存 | `web/templates/index.html`（`#doc-title-bar`、`#html-preview`、`#block-list`、`#vditor-editor`、`#markdown-editor`） |
| 编辑区布局与设计令牌 | `web/static/css/style.css` |
| CSP 三个 Vditor sha256 哈希 | `src/ops_wiki/core/app.py::_APP_CSP` |
| 阅读位置 API | `src/ops_wiki/routes/views.py`（`GET /api/nodes/{id}`、`PUT /api/nodes/{id}/read-position`） |
| AI 编辑接口（分屏应用 / 证据 / 选区替换） | `web/static/js/editor.js`（`getContent` / `splitBlocks` / `getAiState` / `applyAiBlock` / `appendAiEvidence` / `notifyExternalAiEdit` / `replaceSelectionFallback`）、`web/static/js/ai.js` |
| 本地 vendor | `web/static/vendor/vditor/`、`mermaid.min.js`、`katex.*`、`purify.min.js` |

## 不变量（必须保持）

- Markdown 是唯一存储格式；`#markdown-editor` 是隐藏源缓存；`WikiEditor.loadContent(...)` 8 参数签名与 4 处外部调用点保持同步。
- 所有者编辑面 = 本地 Vditor 3.10.8 IR，懒加载，`cdn: '/static/vendor/vditor'`，禁止 CDN。
- 非所有者只读面 = 逐块渲染 `marked → KaTeX → DOMPurify → Mermaid`，单块降级 `.block-error`，禁止整页重渲染。
- 每块过 DOMPurify；DOMPurify 缺失时 fail closed；Mermaid `securityLevel: 'antiscript'`、`htmlLabels: false`（顶层 + flowchart），SVG 再过 DOMPurify。
- CSP 仅放行 `icons/ant.js`、`i18n/zh_CN.js`、`i18n/en_US.js` 的 sha256；升级 Vditor 后按 README / 架构 §14.3 重算替换，禁止 `unsafe-inline` / `eval`。
- 阅读位置仅 Web 会话可写（API Key 被只读守卫 403）；切换前 flush、渲染后恢复、手动滚动取消异步恢复。
- 编辑区布局：`.rich-editor` 占满剩余视口；`pre.vditor-reset` 隐藏滚动条、聚焦不变白；工具栏 880px 居中同宽。
- 表格就地编辑写回 Markdown；粘贴 Markdown 切块渲染、`Ctrl/⌘+Shift+V` 保留源码；`performSave()` 前 `commitActive()`。

## 验证

```bash
./scripts/verify.sh
```

并回归宪法 §11.2「编辑器 / 只读渲染」：分块消毒与单块降级、Mermaid、DOMPurify 缺失 fail closed、阅读位置、表格与粘贴、非所有者只读；涉及界面时人工检查中 / 英与主题布局。
