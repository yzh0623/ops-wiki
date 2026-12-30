# AI 功能模块规则

- **适用范围**：`src/ops_wiki/routes/ai.py`、`src/ops_wiki/services/ai_provider.py`、`src/ops_wiki/services/web_search.py`、`src/ops_wiki/models/models.py::AiProviderConfig`、`web/static/js/ai.js`、`web/static/js/editor.js` AI 接口、`web/templates/index.html` AI 区域、`web/static/css/style.css` AI 样式。
- **必读**：宪法 §2、§3、§5、§8、§11、§13.2；架构 §2.1、§5、§6、§9.8、§13.4。

## 模块事实与证据入口

| 主题 | 文件依据 |
|---|---|
| 每用户 AI 配置（加密 API Key / 模型 / max_tokens） | `models/models.py::AiProviderConfig`、`services/ai_provider.py` |
| OpenAI SDK 调用 / 润色 / 校验 / 选中润色 / 引用重排 | `services/ai_provider.py` |
| Bing 网页搜索 | `services/web_search.py` |
| AI 路由（仅 Web 会话） | `routes/ai.py` |
| 前端分屏 / 虚线 / 云朵气泡 / 配置弹窗 | `web/static/js/ai.js`、`web/templates/index.html`、`web/static/css/style.css` |
| 编辑器 AI 接口 | `web/static/js/editor.js`（`getContent` / `splitBlocks` / `applyAiBlock` / `appendAiEvidence` / `notifyExternalAiEdit` / `replaceSelectionFallback`） |

## 执行清单

- `/api/ai/*` 必须拒绝 API Key（含 GET `/api/ai/config`），动作仅所有者且未锁定节点可用，保持 10/min 限流与输入上限。
- API Key 只用用户 RSA 公钥加密存储，不返回明文、不日志、不写入文档/测试；`public_config` 只暴露 `has_apikey`。
- AI 供应商 URL 必须 http/https 公网地址（禁止内网/本机/userinfo）；搜索固定 Bing 域名并做超时/大小/公网校验。
- 所有 AI 输出渲染必须经 `WikiEditor.renderMarkdownHtml` / `renderReadonlyBlock`（marked + DOMPurify fail closed）；禁止直接 innerHTML 未消毒内容。
- 配置：`OPS_WIKI_AI_REASONING_EFFORT`（默认 `high`，空则不传）、`OPS_WIKI_AI_CONTEXT_WINDOW`（默认 `1000000`）与 `OPS_WIKI_AI_MAX_TOKENS`（默认 `131072`）只在 `.env` 配置，不暴露 UI；`max_tokens` 实际值取 `min(OPS_WIKI_AI_MAX_TOKENS, context_window)`，输入估算 + max_tokens ≤ context window；PUT `/api/ai/config` 不接受 max_tokens 覆盖。
- 流式：三个动作接口支持 `stream:true` SSE（事件 `status/block_start/delta/block_end/evidence/done/error`）；块标记 `<<<BLOCK n>>>`/`<<<END>>>` 解析需容忍任意分片；校验流式需把 `[[Sx]]` 实时转 `[E#]` 并保持首次出现顺序；保留非流式 JSON 回退。
- 工具栏：富文本模式外层 `#toolbar` 隐藏；AI 图标 / 锁定 / 保存提示通过 `editor.js::dockRichControls/undockRichControls` 移入 `.vditor-toolbar`，Vditor 销毁 / 重建时必须先 undock 再 dock；不要在顶栏恢复多按钮；图标仅 SVG 视觉显示但必须保留 `data-i18n-title` 本地化 hover 提示与 `aria-label`。
- 分屏：`#ai-split-view` 使用 CSS Grid 等高、两侧 `.ai-pane-header` 固定 38px；左右滚动按比例双向同步（防循环忽略窗口）；SVG 虚线随滚动 / 流式渲染重算；流式块完成后才加「应用 / 取消」。
- 气泡：基于选区 Range `getClientRects` 定位，默认位于选区上方约两行文本高度（空间不足才回退下方），限制在 topbar / Vditor toolbar 下方编辑器区域内，滚出视口隐藏；z-index 900 低于 overlay/context；独立 SVG 连接层（z-index 899）绘制虚线 + 箭头 + 选区虚线框；无左侧小圆思考装饰；内容流式增长时随内容变高（`max-height:55vh`）并重排；`AbortController` 在取消/关闭时中止流。
- 修改 OpenAI 调用后：跑 `tests/test_ai.py`（mock SDK 含 SSE）；修改搜索解析后：跑 `tests/test_web_search.py`。
- 修改前端 AI 交互后：`node --check web/static/js/ai.js web/static/js/editor.js`，并保持 `editor.js` 接口与 `ai.js` 调用点同步。
- 新增文案同步 `web/static/js/i18n.js`（en/zh）与 `services/i18n.py`（EN）；`check_i18n.py` 需通过。

## 验证

```bash
./scripts/verify.sh
./run.sh python -m pytest tests/test_ai.py tests/test_web_search.py
node --check web/static/js/ai.js
```
