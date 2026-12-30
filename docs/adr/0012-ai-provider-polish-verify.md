# 0012. 用户级 AI 供应商配置、全文润色 / 校验与选中文字润色

- **状态**：已接受
- **日期**：2026-12-30
- **决策者**：项目负责人（用户明确需求）
- **关联**：宪法 §2、§5、§8、§11、§13.2；架构 §2.1、§5、§9、§13；`specs/003-ai-provider-polish-verify/`

---

## 背景

- 需要为每个租户保存 `url`、`apikey`、`model`、`max_tokens` 并以这些参数通过 OpenAI SDK 调用 OpenAI 兼容推理接口。
- 配置完成后编辑区需要：全文润色（分屏 + 段落虚线映射 + 逐块应用/取消）、全文校验（LLM 拆解 + 互联网搜索 + `[E#]` 引用重编码 + 文末证据清单）、选中文字右键 AI 润色（云朵浮动气泡随滚动跟随）。
- 当前系统无独立租户模型，账号隔离实体为 `user`；当前 AI 配置只有四个字段，无独立搜索服务配置。
- 宪法要求：API Key 只读守卫不可削弱、密钥不落明文 / 不回显、所有外部调用需登记并做安全校验、LLM 输出需经 DOMPurify 消毒。

## 决策

1. **租户与配置模型**：以现有 `user` 为租户边界，新增 `ai_provider_config` 表（`user_id` 唯一，FK cascade），保存 `url`、`api_key_ciphertext`、`api_key_wrapped`、`model`、`max_tokens`、`updated_at`。
2. **密钥加密与最小暴露**：
   - API Key 使用用户 RSA 公钥经现有 `crypto.encrypt_content` 加密存储（密文 + 包裹 AES key）；调用时用用户私钥解密；
   - `GET/PUT /api/ai/config` 仅返回 `configured / url / model / max_tokens / has_apikey / updated_at`，绝不返回明文 Key；更新时 `apikey` 留空保留原密文；
   - 首次保存必须提供 `apikey`；URL 仅 http/https、禁止 userinfo、禁止内网 / 本机 / 链路本地地址（复用 SSRF 公网主机校验）。
3. **OpenAI SDK 调用**：新增 `openai==3.76.1`；`services/ai_provider.py` 懒加载 `OpenAI(base_url=url, api_key=decrypted, timeout=90, max_retries=0)`，以 `model`、`messages`、`max_tokens` 调用 `chat.completions.create`；请求错误统一返回可翻译中文错误，不记录请求体 / Key / 完整异常。
4. **接口与权限**：
   - `routes/ai.py`（`/api/ai`）提供 `GET/PUT /config`、`POST /polish`、`POST /verify`、`POST /polish-selection`；
   - 全部仅 Web Session 可用，**API Key 一律 403（含 GET 配置）**；动作接口要求节点属于当前用户且未锁定；
   - 每用户 AI 动作限流 10/min（超过 429 + Retry-After）；输入限制 500 块 / 50000 字符、选中文本 4000 字符。
5. **全文润色**：按前端传入的块数组（索引 0..N）调用 LLM 逐块润色，返回 `{items:[{index, original, revised}]}`；空块跳过；模型缺失块回退原文；不改变 Markdown 结构。
6. **全文校验与联网搜索**：
   - 因配置无独立搜索服务，采用后端 Bing 公开搜索页（`https://cn.bing.com/search`，`services/web_search.py`）实现；固定域名、公网校验、超时 (5,15)、响应 ≤1.5MB、只解析标题 / URL / 摘要、去重、最多 12 个来源；
   - 流程：LLM 生成 ≤8 个检索词 → 后端并发/顺序抓取 Bing 结果 → LLM 基于 sources 修订文章并在行内输出 `[[Sx]]` 占位符（兼容 `item.sources`）→ 后端按首次出现顺序重排为 `[E1]`、`[E2]`…，生成 `evidence` 与 `evidence_markdown`（标题 + URL 清单）；搜索失败或无结果返回 502，不改动原文。
7. **前端**：
   - 新增 `web/static/js/ai.js` 与 `editor.js` 暴露的 AI 接口（`getContent/splitBlocks/getAiState/renderReadonlyBlock/applyAiBlock/appendAiEvidence/notifyExternalAiEdit/replaceSelectionFallback`）；
   - 账号菜单「AI 设置」弹窗；工具条右侧「全文润色 / 全文校验」仅在配置完整且当前用户是所有者的未锁定文章时显示；
   - 分屏对比：左原文块、右结果块（+ 校验证据清单块），SVG 虚线按块索引连接；块右下「取消 / 应用」；应用调用 editor 接口替换原文块 / 追加证据清单并自动保存；取消移除块与虚线；滚动 / 缩放重算虚线；
   - 选中文字：Vditor 编辑区内选中文本右键「AI 润色」；`position: fixed` 云朵气泡（大圆角 + 小圆气泡 + 阴影），优先放在选区下方/上方避免遮挡；滚动 / 缩放跟随选区；应用使用 Range/`execCommand` 替换并触发编辑器同步保存，失败回退 Markdown 首匹配替换；取消 / Esc / 外部点击关闭；
   - 所有 AI 返回内容渲染经过 `WikiEditor.renderMarkdownHtml`（marked + KaTeX + DOMPurify fail closed），不引入未消毒 HTML。
8. **文案与依赖**：新增前端 en/zh key 与后端 `services/i18n.py` EN 映射；`scripts/check_i18n.py` 扫描新增 `routes/ai.py`。

## 后果

### 正面

- 每个用户独立配置 OpenAI 兼容 AI 服务，API Key 加密存储、不回显；不影响既有只读 API 守卫与权限模型。
- 全文润色 / 校验 / 选中润色提供可逐块审查、可撤销的应用流程；校验有可追溯的引用编码与文末证据清单。
- 搜索不依赖额外付费 Key，后端实现可测试（固定解析器 + mock）。

### 负面 / 权衡

- 联网搜索依赖 Bing 页面结构与网络可达性；页面变更或网络失败会返回明确错误（可通过新增搜索源扩展）。
- 全文操作使用同步请求（无流式），长文耗时取决于模型；已设超时、输入上限与加载态。
- 选区 DOM 替换依赖浏览器 contenteditable / Vditor input 事件，已提供 Markdown 回退；需人工浏览器验证交互细节。
- 当前禁止内网 / 本机 AI URL（SSRF 防护）；本地推理服务需后续单独评估配置项。
- 仓库新增 `openai` 运行依赖（较大但官方 SDK）。

## 约束与合规

- 不得削弱只读 API Key 守卫；AI 接口拒绝 API Key（含 GET 配置）；不得记录 / 返回明文 API Key。
- AI 供应商 URL 必须 http/https 且解析到公网地址；Bing 搜索固定官方域名并校验响应大小 / 超时。
- AI 输出渲染必须经 DOMPurify fail closed；锁定文章 / 非所有者不得使用 AI 功能。
- 新增第三方调用（用户配置 AI 服务、Bing 搜索）与 `openai` 依赖已在本需求中获负责人批准并登记至宪法 §13.2 / 架构 §2.1。

## 后续更新（2026-12-30 用户实测反馈 / 2026-12-30）

用户实测后追加 7 项体验迭代（详见 `specs/004-ai-streaming-ux/`）：

1. **max_tokens 上限**：取消 100000 固定上限，改为 `1..Config.AI_CONTEXT_WINDOW`；输入 token 估算 + max_tokens 超过上下文窗口时 400。生产库统计显示 755 节点（684 加密文章），最大正文约 312KB（估算约 6–10 万 tokens），P99 约 56KB。
2. **思考级别**：新增 `OPS_WIKI_AI_REASONING_EFFORT=high`（空则不传 `reasoning_effort`），不提供界面修改。
3. **上下文窗口**：新增 `OPS_WIKI_AI_CONTEXT_WINDOW=1000000`，可修改；`GET/PUT /api/ai/config` 返回 `context_window`。
4. **工具栏**：富文本模式隐藏外层 `#toolbar` 整行；`editor.js::dockRichControls()` 将 AI 图标（全文润色 / 全文校验）、锁定图标、保存状态移入 `.vditor-toolbar` 右侧 `.vditor-rich-controls`，销毁 / 语言重建时自动 undock/dock。
5. **分屏同步滚动**：`ai.js::syncScrollBetween` 按比例双向同步左右 pane（70ms 防循环忽略窗口）。
6. **流式输出**：三个 AI 动作接口支持 `stream: true` SSE（JSON 仍兼容）；润色 / 校验修订采用 `<<<BLOCK n>>>` / `<<<END>>>` 标记流式解析，校验流式实时把 `[[Sx]]` 换成 `[E#]` 并发 `evidence` 事件；选中润色流式返回 `delta`。
7. **云朵气泡**：基于 Range `getClientRects` 定位，限制在 topbar / Vditor toolbar 底部与编辑器容器范围内，滚出视口隐藏；z-index 900（低于 overlay / context）；`max-height: 55vh` 随流式内容增长并实时重排。

## 参考

- `src/ops_wiki/models/models.py::AiProviderConfig`
- `src/ops_wiki/services/ai_provider.py`、`src/ops_wiki/services/web_search.py`
- `src/ops_wiki/routes/ai.py`、`src/ops_wiki/core/app.py`
- `web/static/js/ai.js`、`web/static/js/editor.js`、`web/templates/index.html`、`web/static/css/style.css`
- `tests/test_ai.py`、`tests/test_web_search.py`
- `specs/003-ai-provider-polish-verify/`
