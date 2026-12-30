# 0003. 编辑面 Vditor IR + 只读面分块渲染

- **状态**：已接受
- **日期**：2026-12-29（整理自 2026-12-11 编辑器 2.0 基线）
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §5.5、§6；架构 §9

---

## 背景

- 旧编辑器基于整页 Markdown 重渲染，输入体验差且单块错误会影响整页。
- 需求：所有者获得接近 Word 的富文本编辑体验（标题、列表、表格、公式、Mermaid、图片粘贴 / 上传），非所有者看到安全、稳定的只读渲染。
- 安全约束：严格 CSP（`script-src 'self'`）、禁止 `unsafe-inline` / `eval`、所有 Markdown 渲染结果必须消毒、离线可用（无 CDN）。
- 存储约束：Markdown 是唯一可移植格式，不能被编辑器的内部格式替代。

## 决策

1. **唯一存储格式**：继续以 Markdown 存储；隐藏的 `#markdown-editor` 作为源缓存。
2. **编辑面（所有者）**：本地化 Vditor 3.10.8，`mode: 'ir'`，懒加载 `/static/vendor/vditor/dist/index.min.js` 与 CSS；`cdn: '/static/vendor/vditor'`。
   - `getValue()` 为唯一内容源，`setValue()` 灌入；`input` 事件标记 `isDirty`、60s 防抖自动保存、600ms 同步回隐藏源缓存。
   - 初始化异步：`after` 回调前缓存 `pendingMarkdown`；`setValue` 期间抑制 input 回环。
   - 图片上传走 `upload.handler` → `/api/images/upload`，由 handler 自行插入 Markdown。
3. **只读面（非所有者）**：保留自研分块渲染。
   - 按空行切块（代码围栏、独立 `$$` 行内部不切）；`blocks[]` 即文档；`serializedContent()` 序列化。
   - 统一入口 `paintBlock(el, md, html?)`：`marked → KaTeX → DOMPurify → Mermaid`。
   - 单块异常只降级该块（`.block-error`），禁止整页重渲染。
4. **安全**：
   - 每块渲染必须过 DOMPurify；DOMPurify 缺失时 fail closed。
   - Mermaid `securityLevel: 'antiscript'`、`htmlLabels: false`（顶层 + flowchart）、SVG 再过 DOMPurify。
   - CSP `script-src` 仅放行 Vditor 的 `icons/ant.js`、`i18n/zh_CN.js`、`i18n/en_US.js` 三个 sha256 哈希，不使用 `unsafe-inline` / `eval`。
5. **阅读位置**：新增 `reading_position` 表；`loadContent` 扩展第 7（标题）/ 第 8（阅读位置）参数；切换前 flush、渲染后恢复、手动滚动取消异步恢复。
6. **交互细节**：表格单元格就地编辑并重建 Markdown 行；粘贴文本 Markdown 切块渲染，`Ctrl/⌘+Shift+V` 保留源码；高亮仅只读视图可用。

## 后果

### 正面

- 所有者获得现代富文本体验，非所有者保持轻量、安全、逐块隔离的只读视图。
- Markdown 仍是唯一数据格式，便于导入 / 导出 / 语义索引 / 迁移。
- 安全边界明确：只读路径 DOMPurify fail closed；CSP 不放松。

### 负面 / 权衡

- 两套渲染管线需要分别维护（Vditor 编辑面 + 分块只读面），行为需保持一致。
- 升级 Vditor 必须重算并替换 3 个 CSP sha256 哈希，否则图标 / 语言包被拦。
- Vditor 与块模型之间通过 `getValue()` / `setValue()` 桥接，切换文档时必须用 token 防止异步竞态。

## 约束与合规

- 不得把只读分块渲染回退为整页重渲染；不得移除 DOMPurify / Mermaid 消毒 / fail closed；不得使用 CDN 或放宽 CSP；不得移除阅读位置 API 的 Web-only 限制。
- 修改编辑器后按宪法 §11.2 回归分块消毒、Mermaid、阅读位置、表格、粘贴、非所有者只读。

## 参考

- `web/static/js/editor.js`
- `web/templates/index.html`（`#doc-title-bar`、`#html-preview`、`#vditor-editor`、`#markdown-editor`）
- `src/ops_wiki/core/app.py::_APP_CSP`
- `src/ops_wiki/routes/views.py`（`read_position` / `read-position`）
