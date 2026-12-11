# Ops Wiki

[English](README.en.md) | 中文

一个基于 Flask 的轻量级团队 Wiki，单页应用架构，开箱即用。

树形结构组织文档，**块级所见即所得编辑**（像普通编辑器一样直接写，回车只换行，离开块时才渲染成排版结果），文章内容全程加密，分享给谁谁才能看，还带一套跑在本地 CPU 上的语义检索，以及按用户发放、可自助轮换的只读 API Key。不用部署复杂的 Wiki 系统，一个人能用，一整个团队也能用。

---

> ## ⚠️ 公网访问说明
>
> 本项目默认只监听 `127.0.0.1`。当前部署通过 **cloudflared 快速隧道 + 应用层加固**提供远程访问：登录失败限流/锁定、关闭公开注册、CSRF 同源校验、CSP/安全响应头、上传大小与魔数校验。TOTP 两步验证为**可选能力**，当前部署按用户决定关闭。
>
> 快速隧道没有 Cloudflare Access / WAF，也不是面向多租户的高安全方案；它适合个人自用，**不适合直接给不受信任的多人使用**。
>
> 使用前请确认：
> - `.env` 已由 `scripts/init_security_env.py` 生成，且 `OPS_WIKI_SECRET_KEY` 不是示例值；
> - 公开注册保持关闭（`OPS_WIKI_ALLOW_REGISTRATION=0`），新增用户走本机 `scripts/manage_users.py`；
> - 使用足够长且唯一的密码（建议 ≥12 位）；
> - 如需启用 TOTP，务必先在本机配置好 Authenticator 再开启，避免远程首次登录拿不到密钥；
> - 备份文件包含 RSA 私钥，必须与数据库同等保护。
>
> 如果需要固定域名和边缘身份验证，建议升级为 **命名隧道 + Cloudflare Access**，或改用 Tailscale/VPN。快速隧道地址每次重启都会变化；任何公网暴露都不存在“绝对安全”，请自行评估并承担风险。

---

## 2026-12-11 升级：富文本编辑器（Vditor IR）

> 块编辑版解决了「分段渲染 + 故障隔离」，但写清单时回车会切块、焦点来回跳，手感仍不像 Notion。这一版把**编辑面**换成现成的富文本引擎 Vditor（IR 即时渲染），只读视图保留原有的分块渲染。

### 1. 选型：用现成的，不自己写 contenteditable

| 候选 | 结论 |
|---|---|
| 自研 contenteditable | 输入法、撤销、表格、公式/图表光标都要自己处理，放弃 |
| Toast UI / Quill / TipTap | 富文本能力强，但 Markdown 存储、表格、公式、Mermaid 需要大量胶水或构建步骤 |
| **Vditor 3.10.8（MIT）** | 单文件可本地化、无构建；IR 模式输入即渲染；原生支持 KaTeX、Mermaid、表格、任务清单、代码高亮；`getValue()` 直接产出 Markdown |

Vditor 整包裁掉 mathjax/echarts/graphviz 等未用的懒模块后，本地化到 `web/static/vendor/vditor/`（约 11MB），完全离线，不走 CDN。

### 2. 交互（编辑态）

- 输入即渲染：`# ` 变标题、`- ` 变列表、`- [ ]` 变勾选框、`$$` 变公式、```` ```mermaid ```` 变图
- 回车就是新段落 / 新列表项（与 Notion 一致），不会重建编辑框、不会跳焦点
- 表格在单元格里直接改；工具栏含撤销/重做、标题、加粗/斜体/删除线、列表、任务、引用、代码、表格、链接、图片
- `Ctrl/⌘+S` 立即保存；60 秒自动保存、密码锁、分享、标题改名、图片上传全部沿用
- 图片粘贴 / 拖拽 / 工具栏上传都走本站 `/api/images/upload`

### 3. 只读视图不变

非所有者仍然走**逐块渲染**（`marked` → KaTeX → DOMPurify → Mermaid），坏块只坏自己。编辑态由 Vditor 整体渲染，格式与容错由它负责。

### 4. 安全与兼容

- CSP 仍是 `script-src 'self'`，只额外放行 **3 个 vendor 文件的 sha256 哈希**（Vditor 用内联注入加载图标与中英文语言包），没有开 `unsafe-inline` / `eval`
- 编辑面使用 Vditor 自带 `sanitize: true`；**阅读路径仍是 marked + DOMPurify**（存储型 XSS 的防线在阅读侧）
- 升级 Vditor 后哈希会变，需按 README 的命令重算，否则工具栏图标与语言包会被 CSP 拦截
- 编辑器资源**懒加载**：登录页与只读视图不加载 Vditor

### 5. 验证

富文本端到端 14/14（输入即渲染、列表、公式、Mermaid、表格、保存刷新、只读分流、CSP 无拦截、控制台无报错）；账号回归 33/33。

**限制**：编辑态是单文档渲染，不具备只读路径的逐块故障隔离；关键词高亮搜索只在只读视图可用；极少数 Mermaid 的 viewBox 偏小，已用 `overflow: visible` 兜底（可能与下方内容轻微重叠）。

## 2026-12-10 升级：账号体系闭环 · 编辑器 2.0 · 界面改版

> 这次升级解决三件长期别扭的事：**用户管理没有闭环**（建号/改密/换绑/交接全靠命令行）、**编辑体验偏"程序员向"**（左边源码右边预览，表格一改就露出整段 Markdown）、**界面缺乏设计感**（右上角堆了四个按钮）。
> 三条原则没变：内容加密、权限隔离、API 只读。

### 1. 账号体系闭环（多用户可用）

| 能力 | 旧版 | 新版 |
|------|------|------|
| 首次部署 | 空库要 `SETUP_TOKEN` + 命令行建号 | **自动建表 + 自动引导管理员**；管理员不存在时创建 `admin / 123456`，页面首次打开时弹窗提示，管理员首次登录后提示永久消失 |
| 新建用户 | 仅本机 `manage_users.py create` | 管理面板「新建用户」（**复用注册弹窗**，不用设密码，统一初始密码 123456），建号即预置 API Key |
| 首次登录 | 无强制 | **强制改密**：初始密码账号登录后必须先设新密码（≥12 位，且不得等于 123456 / 当前密码 / 账号），改完才能用 |
| 登录标识 | 仅邮箱 | 邮箱（大小写不敏感）或 `admin` 别名；**管理员绑定邮箱后别名自动失效**，与其他账号一样只能邮箱登录 |
| 邮箱 | 可空、无约束 | 邮箱即登录名；**绑定后不可解绑**（管理员可换绑），界面/接口双重拦截 |
| 改密 / 重置 | 仅本机 CLI | 账号弹窗自助改密；管理员可重置任意用户密码为 123456（**重置后同样强制改密**，不能重置自己） |
| 管理员交接 | 无 | 编辑用户弹窗勾选/取消「管理员权限」；**不能取消自己**，未绑定邮箱的管理员也不能被取消（否则该账号将无法登录） |
| API Key | 只能 CLI 发放 | 建号自动预置；用户在「账号」里看前缀、**重新生成并一次性复制**；管理员同样可管理自己的 Key；**任何接口都不会返回别人的 Key** |

配套安全：初始密码账号除「改密 / 登出 / 重新登录」外的**所有写请求后端直接 403**（防止脚本拿默认密码绕过前端强制改密）；改密、Key 轮换均有限流；邮箱、Key 明文不落日志。

**数据库迁移**：启动时自动补 `user.must_change_password`、`user.last_login_at` 两列，并为存量用户补齐默认 API Key，全部幂等。

### 2. 编辑器 2.0：分块所见即所得

| 维度 | 旧版（分屏） | 新版（块编辑） |
|------|--------------|----------------|
| 布局 | 左 Markdown / 右 HTML 双栏 + 拖拽分隔条 | **上方标题、下方编辑区**；Markdown 源码区不再展示（仅作为隐藏存储格式） |
| 渲染粒度 | 每次输入重渲染整页 | **逐块渲染**：一块出错只坏这一块（显示局部错误 + 原始文本），其余照常 |
| 编辑方式 | 在源码里改 | 点击任意块就地变成编辑框（无边框、无底色、无占位文字，字体行高与正文一致，像在纸上直接写） |
| 回车 | 只换行 | **回车 = 在当前编辑框内换行（不重建输入框）**：列表/任务清单自动续写标记、空项回车退出列表；`Shift+回车` 普通软换行；点空白 / 失焦 / `Esc` 才渲染 |
| 退格 | 到行首就停住 | **行首退格 = 与上一行合并**（保留上一行内容，可继续逐字删）；行尾 `Delete` 反向并入下一行；代码块/表格不做合并保护结构 |
| 表格 | 点一下就露出整张表的 Markdown | **单元格就地编辑**：格子内直接改，`Enter`/`Tab`/失焦写回 Markdown，`Esc` 取消 |
| 粘贴 | 插到光标处，仍是源码 | **粘贴 Markdown 自动渲染成块**（编辑态按光标拆分、非编辑态追加文末），末尾留好光标；`Ctrl/⌘+Shift+V` 保留源码 |
| LaTeX / Mermaid | 支持 | 行为不变；顺带修掉旧版 Mermaid **节点文字被 DOMPurify 清空**的问题（改用 SVG 文本标签，标签可见且仍过消毒） |
| 标题 | 右键重命名 | 标题栏直接改，回车/失焦保存并同步左侧树 |

保存、60 秒自动保存、`Ctrl/⌘+S`、密码锁定、分享、图片粘贴上传、高亮搜索全部沿用原管线；非所有者仍为只读（不可进入编辑、标题禁用）。

### 3. 界面改版：Ink & Paper

- **配色**：墨蓝 `#14202e`（顶栏/侧栏）+ 暖纸 `#faf7f1`（画布/弹窗）+ 黄铜 `#a9762c`（选中条/头像/焦点）；正文 `#22303c`，次要 `#6b6255`，全部走 CSS 变量（新增 `--color-accent`、`--font-display`）
- **顶栏**：四个按钮收进**一个账号下拉**（头像=昵称首字 + 昵称 + 箭头；`Esc`/点击外部收起，`aria-expanded` 同步），顶栏只留语言胶囊与账号胶囊
- **字体**：新增衬线展示字 Fraunces（品牌、文档标题、正文 h1/h2、弹窗标题），正文仍 Plus Jakarta Sans
- **细节**：侧栏选中改黄铜指示条、工具栏与弹窗纸面化、暖色阴影、选区/滚动条转暖；Toast 下移，不再遮挡账号区

### 4. 内置 API 使用说明

- 账号下拉新增「API 使用说明」入口（账号弹窗的 API Key 区也有入口），弹窗内按接口分 **Tab** 查阅，不再是一屏到底
- 六个分页：快速开始（鉴权 / 获取 Key / 只读约束 / 通用状态码）、文档树、节点详情、标题搜索、语义检索、辅助接口（me / users / health）
- 每个接口给出：方法与路径、请求参数（位置 / 类型 / 必填 / 说明）、响应示例与字段说明；并附 **curl、Python（requests）、Java（HttpClient）** 三份代码样例，一键复制
- 示例中的站点地址按当前访问地址自动填充，Key 用占位值；错误码与只读约束单独成表
- 内容源是 `web/static/api-docs.json`（中英双语），前端 `api_docs.js` 只负责渲染；接口有变动时改这一份 JSON 即可，无需动 JS
- 语言切换时文档内容跟随刷新（Tab、参数、说明、示例同步）

### 5. 验证与兼容

- 账号闭环：后端回归脚本 90 项、真实浏览器端到端 33 项全部通过（含限流 429、CSRF 403、安全响应头、停用即时失效、API Key 只读 8 项、API 文档 6 Tab 与三语言示例渲染）
- 编辑器：真实浏览器 45 项通过（回车续写列表/退格合并/表格单元格/粘贴渲染/坏块隔离/刷新后渲染保持/只读视角）
- `python scripts/check_i18n.py` 通过（en/zh 各 285 key 对齐）
- 兼容：旧库启动自动补列 + 补 Key；Session 登录、加密、权限过滤、锁定文章排除、API 只读守卫均未改动

## 2026-11-17 升级：API Key 只读对接 · 文档保护 · 安全加固

> 本次升级的核心目的：**为后续与智能体（ai-coach）对接做准备**——让机器能够安全地读取知识库，同时把"哪些内容不给机器看"的决定权留给用户。

### 1. API Key 只读对接体系

- 新增 `api_key` 表与 `X-API-Key`（或 `Authorization: Bearer`）鉴权链路，与 Session 登录互不影响；
- **全局只读强制**：携带 Key 的任何 `POST / PUT / DELETE` 一律 403，写入只能由用户经 Web 界面完成；
- Key 只存 sha256 哈希与前缀，明文仅创建时显示一次；支持吊销与过期时间；
- 管理命令：`python scripts/manage_api_key.py create|list|revoke`（用法见下方「API 概览」）。

### 2. 文档保护（右键菜单）

- 树形右键菜单新增「文档保护」开关（仅所有者可见）；开启后该节点及其整棵子树：
  - 对 API **不可见**（列表隐藏）且**不可读**（详情 403）、标题/语义检索排除；
  - Web 端完全不受影响，树中以盾牌图标标记；
- 底层为 `node.api_hidden` 字段，旧库自动补列。

### 3. 安全加固与性能优化

- **预览防 XSS**：Markdown 渲染结果接入本地化 DOMPurify 消毒（`web/static/vendor/purify.min.js`）；
- **SECRET_KEY 支持环境变量** `OPS_WIKI_SECRET_KEY` 注入，避免密钥随仓库扩散；
- **图片接口加鉴权**：`/images/<file>` 未登录返回 401（文章配图可能是私密内容）；
- **SQL 静态化**：语义检索两条完整参数化语句，杜绝字符串拼接；
- **性能**：文档树构建、授权祖先链回溯、被分享者列表三处由 O(n²) 优化为 O(n)/批量查询。

## 免责声明与使用须知
- **开源授权**：本项目基于 `MIT` 协议开放源码，仅供技术研究与学习交流，著作权归作者所有。
- **合规责任归属**：任何部署、修改或对外提供服务者，须独立确保符合《网络安全法》《个人信息保护法》服务相关规定。内容安全过滤、用户数据隐私保护均由使用者自行负责。
- **公网部署风险自负**：本项目仅为个人 / 团队内部使用而设计，未做面向公网的安全加固。**请勿公开到外网使用**；由此遭受攻击、导致数据泄漏或其他损失的，作者不承担任何责任。
- **责任豁免**：代码按“现状”提供，不保证无缺陷或完全适配特定场景。因使用、部署、二次开发或依赖本工具产生的任何直接或间接损失（含数据丢失、业务中断、法律纠纷），作者概不负责。
- **同意生效**：使用、修改、分发或部署本项目，即视为您已充分理解并完全同意本声明全部内容。

## 技术栈

| 层次 | 选型 |
|------|------|
| 后端 | Flask 3 + Flask-SQLAlchemy 3 + Flask-Login |
| 数据库 | SQLite（WAL 模式）+ `sqlite-vec` 向量扩展 |
| 加密 | `cryptography`：AES-256-GCM + RSA-2048 混合加密 |
| 语义检索 | `transformers` + `torch`（CPU）加载本地 `Qwen3-Embedding-0.6B` |
| 前端 | 原生 JS（无框架、无构建）：编辑面为本地化 **Vditor 3.10.8（IR 富文本，MIT）**；只读渲染为自研分块管线（`marked` / `mermaid` / `katex` / DOMPurify 本地化）；字体走 Google Fonts（Plus Jakarta Sans + Fraunces） |
| 文档解析 | `python-docx`（Word）、`openpyxl`（Excel） |

## 功能

### 文档管理
- 树形文档管理，document 目录 + article 文章，支持无限层级嵌套
- 节点拖拽移动：长按拖拽即可调整节点位置，自动防循环引用；拖到列表上下边缘时列表会自动滚动，指针停住不动也会持续滚，方便把节点拖到可视区之外（越靠边缘越快）
- 节点重命名：右键菜单一键重命名
- Ctrl+Click 多选节点，支持批量操作
- 同级标题唯一性约束，避免重复

### 富文本编辑器（Vditor IR）

编辑区是一整块富文本画布（IR 即时渲染，像 Notion / Typora），直接写、边写边成型；只读用户看到的仍是分块渲染：

- **输入即渲染**：`# ` 标题、`- ` 列表、`- [ ]` 勾选框、`> ` 引用、```` ``` ```` 代码块、`$...$` 行内公式、`$$` 块级公式、```` ```mermaid ```` 图表，敲完即成型
- **回车即新段落 / 新列表项**，不重建输入框、不跳焦点（写清单最顺手）
- **表格**在单元格里直接编辑；工具栏提供撤销/重做、标题、加粗/斜体/删除线、列表、任务、引用、代码、表格、链接、图片上传
- **标题栏**可直接改文档标题，回车/失焦保存并同步左侧树
- **保存**：`Ctrl/⌘+S` 立即保存；停止输入 1 分钟后自动静默保存；工具栏右侧显示保存提示，5 秒后淡出
- **关键词高亮**：只读视图可用（编辑态由 Vditor 自己管理）
- **LaTeX / Mermaid**：行内 `$E=mc^2$`、块级 `$$ ... $$`、图表用围栏代码块；由 Vditor 调 KaTeX / Mermaid 渲染，语法错误回退成源码而不是整页失败
- **只读隔离**：非所有者走逐块渲染（`marked → KaTeX → DOMPurify → Mermaid`），某块坏了只坏它自己

键盘：

| 操作 | 效果 |
|------|------|
| `Enter` | 新段落 / 续写列表项 |
| `Tab` / `Shift+Tab` | 缩进 / 反缩进列表 |
| `Ctrl/⌘+B` / `Ctrl/⌘+I` | 加粗 / 斜体 |
| `Ctrl/⌘+Z` / `Shift+Ctrl/⌘+Z` | 撤销 / 重做 |
| `Ctrl/⌘+S` | 立即保存 |

- 长内容自适应：表格单元格自动换行、图片按容器宽度等比缩放

### 文件导入
- 支持导入 .doc / .docx（Word）、.xlsx（Excel）、.txt、.md 及常见源代码文件
- Word 导入：标题样式自动转 Markdown 标题，图片**保留在文档原始位置**（不再全部追加到末尾）；内嵌图片与「链接到文件」的外链图片都会落盘到本地；Word 超链接会转成 Markdown 链接
- Word 空行规范：段落、图片、链接块之间统一空一行（Markdown 的 `\n\n`），不再需要手工替换
- `.doc`（Word 97-2003 二进制）会先由 LibreOffice headless 转成 `.docx` 再解析，以保留图片和链接；服务器需安装 LibreOffice（macOS 可用 Homebrew：`brew install --cask libreoffice`）。未安装时 `.doc` 导入会返回明确错误，`.docx` 不受影响
- Markdown 导入：正文里的外链图片（`![](https://…)`、`<img src="https://…">`、引用式图片）会自动下载到本地 `imgs/` 目录并改写为 `images/…`，下载失败的保留原始外链，不阻断导入
- 历史文章：顶栏「修复图片」按钮可一键扫描全库文章，把仍然存在的外链图片全部本地化（后台任务 + 进度显示，可重复执行且幂等）
- Excel 导入：自动转为 Markdown 表格，多 Sheet 分别渲染
- 批量导入：一次性选择多个文件，逐个上传并汇总结果
- 导入的节点会与手工新建/编辑的一样，自动进入语义索引队列

### 安全加密
- 文章内容走 AES-256-GCM + RSA-2048 混合加密，数据库被人拖走了也读不了
- 注册时自动生成 RSA 密钥对，密钥仅存储在服务端
- document 类型不加密，article 类型自动加密
- 文章级密码锁定：工具栏可针对单篇文章启用密码锁定并设置口令，锁定后任何人（含所有者）每次打开都需输入正确密码才能查看；密码以哈希存储，错误口令返回 401。左侧菜单以锁图标标记被锁定的文章，所有者自身另以钥匙图标标记，因此“自己且已锁定”的文章会同时出现钥匙 + 锁两个图标
  - 临时解锁查看：输入密码只是本次查看有效，切换文章再切回或刷新页面仍需重新输入密码
  - 真正解除锁定：若想以后打开都无需密码，需先输入密码进入查看，再点工具栏锁定按钮打开「密码锁定管理」，点击其中的「解除锁定」才会真正关闭密码保护。锁定文章在密码遮罩态下不展示锁定按钮，避免未解锁就出现“解除锁定”选项
  - 被锁定的文章不参与语义检索索引，避免锁定内容以向量或片段形式泄露

### 权限与分享
- 文档可以分享给其他活跃用户，分享时用对方的公钥重新加密 AES 密钥
- 批量授权/撤销：多选节点后批量开放或收回权限，支持递归子节点
- 权限转让：可将节点所有权转让给其他用户，递归转让时自动用新所有者公钥重加密
- 非所有者查看分享文档时显示只读视图（全宽 HTML 预览，隐藏编辑功能）
- 分享成功时自动发送邮件通知被分享者（未配置 SMTP 时降级为写日志）

### 语义检索
- 基于 `sqlite-vec` + 本地 `Qwen3-Embedding-0.6B`，把文章按「标题 + 正文」切成带重叠的块，编码为 1024 维归一化向量
- 侧边栏切到「语义」模式，用自然语言描述即可检索，按余弦相似度召回，返回文章标题 + 命中片段 + 相似度
- 结果自动按权限过滤，并排除被密码锁定的文章
- 模型**只在 CPU 上运行**，不占用 GPU；向量与业务数据同库（`wiki.sqlite`），不引入额外服务

### 保存后自动重建（异步）
- 新建 / 编辑 / 改名 / 导入文章后，后端把该文章丢进后台队列，由常驻线程整篇重新分块编码并**覆盖旧向量**；请求立即返回，不阻塞编辑与浏览
- 同一篇文章在排队期间多次保存会自动合并为一次
- 转换完成后页面弹出 toast：`《文章标题》向量转换完成`（失败则提示「向量转换失败」）
- 删除文章时同步清理它的向量与分块记录

### 国际化（中 / 英）
- **默认英文**；登录页与登录后的顶栏右侧各有一个「中｜EN」分段滑块开关，两处始终同步
- 切换后前端全部文案（Markdown 工具栏、右键菜单、弹窗、toast）与**后端返回的报错/成功提示**、**分享通知邮件**一起切换
- 选择存在浏览器本地（`localStorage` + cookie `ops-wiki-lang`），刷新与重开都保留；因为登录前就要能切换，所以不做账号级同步
- 后端以中文原文为 msgid 建立英文字典（`services/i18n.py`），业务 handler 无需改动，在 JSON 出口统一翻译

### 账号与用户管理
- **自动引导**：空库首次启动自动创建管理员 `admin / 123456`（此时页面首次打开会弹窗提示账号密码），管理员首次登录后提示永久消失；已有管理员则不做任何处理
- **强制改密**：初始密码账号（引导管理员、管理员新建的用户、被重置密码的用户）登录后必须先改密，改完才能继续使用
- **管理员面板**：查看所有用户（角色 / 状态 / 注册时间 / 最后登录 / 是否已有 API Key / 是否仍用初始密码）、新建用户、编辑资料（昵称、邮箱、管理员权限）、重置密码、审批、停用
- 新建用户复用注册弹窗（不设密码，统一初始密码 `123456`，首次登录强制修改）；邮箱必填且唯一
- **管理员交接**：编辑用户时勾选「管理员权限」即指派、取消即收回；不能取消自己，未绑定邮箱的管理员也不能被取消（否则无法登录）
- 管理员不能停用自己的账号
- 每个用户（含管理员）建号时自动预置一条**只读 API Key**，可在「账号」弹窗里重新生成并一次性复制；任何人都看不到别人的 Key

### 界面与主题
- **Ink & Paper 设计语言**：墨蓝 `#14202e`（顶栏 / 侧栏）+ 暖纸 `#faf7f1`（画布 / 弹窗）+ 黄铜 `#a9762c`（选中条 / 头像 / 焦点），暖灰描边与阴影，全部由 CSS 变量驱动
- **顶栏收敛**：账号相关操作（账号、修复图片、用户管理、登出）收进一个账号下拉；头像用昵称首字，`Esc` / 点击外部收起，键盘可操作；Toast 下移到顶栏之下
- **排版**：衬线展示字 Fraunces 用于品牌、文档标题、正文 h1/h2、弹窗标题；正文 Plus Jakarta Sans
- 顶部以文字 Logo「Ops Wiki」替代原来的书籍图标
- 统一为单一亮色主题，已取消亮 / 暗模式切换
- 图标统一用内联 SVG（不依赖图标字体，也不用 emoji）

### 其他
- 全文搜索：侧边栏标题实时过滤 + 后端按标题匹配
- 侧边栏宽度可拖拽调整（180-600px）

## 快速开始

### 环境要求

- Python 3.10+（开发环境为 3.12）
- Linux / macOS（Windows 需自行调整 `run.sh`）
- 语义检索需要本地 `Qwen3-Embedding-0.6B` 模型目录，以及约 3GB 可用内存

### 部署前必须修改的地方

仓库里的路径是按作者机器写死的，**克隆下来不能直接用**。下面这些必须改成你自己的，否则会启动失败或把数据写到错误的位置：

| 文件 | 需要修改的项 | 默认值（作者机器） | 说明 |
|------|--------------|--------------------|------|
| `src/ops_wiki/core/config.py` | `_ASSET_ROOT` | `/Users/paohe/Documents/workspaces/digitman/knowledge/bak-lite/` | **必改**。数据库与图片的存放根目录。别的机器上通常无权在该路径创建目录，不改会直接报权限错误 |
| `.env` | `OPS_WIKI_SECRET_KEY`（必需）/ `OPS_WIKI_TOTP_SECRET`（可选） | 由 `scripts/init_security_env.py` 生成 | **必须保密**。SECRET_KEY 影响 session 签名；TOTP_SECRET 非空才启用两步验证。不要提交 Git |
| `run.sh` | `CONDA_ENV` | `wiki` | 你要使用的 conda 环境名 |
| `run.sh` | `CONDA_BASE` | `/Users/paohe/miniconda3` | conda 的安装位置 |
| `run.sh` | `source ".../conda.sh"` | `/Users/paohe/miniconda3/etc/profile.d/conda.sh` | conda 初始化脚本路径，不对就起不来 |
| `run.sh` | `LOG_DIR` | `/Users/paohe/Documents/logs/ops-wiki` | 日志、PID、隧道 URL 目录，需保证可写 |
| `run.sh` | `OPS_WIKI_HOST` / `OPS_WIKI_PORT` | `127.0.0.1` / `5100` | 只监听本机；公网访问统一经 cloudflared |
| `run.sh` | `CLOUDFLARED_BIN` | `./cloudflared` | 快速隧道二进制；也可换成 PATH 中的 cloudflared |
| `src/ops_wiki/core/config.py` | `MAIL_SERVER` 等 | 未定义 | 需要邮件通知时自行在 `Config` 里补上（见「配置」第 3 点） |
| 环境变量 | `OPS_WIKI_EMBED_MODEL` | `~/Documents/modelscope/qwen/embedding` | 本地 embedding 模型目录，模型需自行下载 |

> 只改 `run.sh` 的 conda 路径和 `config.py` 的 `_ASSET_ROOT` 这两处，基本就能在本机跑起来；其余按需调整（参考下面的「环境变量速查」表）。
>
> 另外：`run.sh` 只负责启动 / 停止；不用它、直接用 `python wsgi.py` 或 `gunicorn wsgi:app` 启动也可以，那就只需要关心 `config.py` 和 `wsgi.py`。

### 安装依赖

```bash
pip install -r requirements.txt
```

建议在虚拟环境（venv 或 conda）里安装。

> `requirements.txt` 里的 `torch==2.2.2` 默认会拉 CUDA 版本。**只用 CPU 的话建议单独装 CPU 版**，体积小得多也不引入 nvidia 依赖：
> ```bash
> pip install torch==2.2.2+cpu --index-url https://download.pytorch.org/whl/cpu
> pip install "transformers==4.51.3" "numpy==1.26.4" "sqlite-vec==0.1.9"
> ```
> 注意 `numpy` 必须 `<2`（torch 2.2.2 与 numpy 2.x 的 ABI 不兼容）。

### 配置

配置集中在 `src/ops_wiki/core/config.py`，需要关注的几项（完整清单见上面「部署前必须修改的地方」）：

**1. 数据资产路径（部署到别的机器必须改）**

```python
_ASSET_ROOT = "/home/ph/Documents/docs/myself/knowledge"   # 改为你自己的目录
```

数据库和图片都放在这个目录下（`db/ops-wiki/wiki.sqlite`、`imgs/`），已加入 `.gitignore`，不会随代码提交。

**2. SECRET_KEY**

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

把输出填到 `Config.SECRET_KEY`。它不参与内容加密（内容加密走 RSA），但影响 session 签名，公网部署务必更换。

**3. 邮件通知（可选）**

邮件相关的配置在 `Config` 里读取，目前**不支持环境变量**，需要在 `config.py` 的 `Config` 类里补上：

```python
MAIL_SERVER = 'smtp.example.com'
MAIL_PORT = 587
MAIL_USERNAME = 'admin@example.com'
MAIL_PASSWORD = 'yourpassword'
MAIL_SENDER = 'noreply@ops-wiki.local'
```

不配置也能正常跑，只是邮件会降级为写日志（日志里会看到 `[EMAIL DISABLED]`）。

**4. 向量索引模型**

模型目录默认 `/home/ph/Documents/modelscope/qwen/embedding`，可用环境变量覆盖：

```bash
export OPS_WIKI_EMBED_MODEL=/path/to/Qwen3-Embedding-0.6B
export OPS_WIKI_EMBED_DEVICE=cpu     # 默认 cpu，不启用 GPU
export OPS_WIKI_EMBED_DTYPE=fp32     # 默认 fp32；内存紧张时可试 bf16
export OPS_WIKI_EMBED_THREADS=4      # CPU 线程数，实测 4 最好
export OPS_WIKI_EMBED_BATCH=16       # 编码批大小，实测 16 最好
export OPS_WIKI_EMBED_WARMUP=true    # 启动时后台预加载模型（设 false 则首次使用时加载）
```

### 初始化向量索引

首次部署需要把已有文章编码入库（之后日常编辑由上面的异步任务自动维护）：

```bash
python scripts/build_vectors.py              # 增量：只处理新增或修改的文章
python scripts/build_vectors.py --rebuild    # 清空后全量重建
python scripts/build_vectors.py --node-id 10 # 只重建某一篇（验证用）
python scripts/build_vectors.py --prune      # 顺带清理已删除节点的残留向量
```

- 索引与业务数据同库，会自动创建 `node_chunk` / `vec_node_chunk` / `vec_index_state` / `vec_meta` 四张表
- 密文（article）会用所有者的 RSA 私钥解密后再编码；正文为空的节点、被锁定的文章会跳过
- CPU 推理实测约 0.55 块/秒；以本仓库作者的数据量（约 800 块）为例，全量首建约 20–30 分钟

### 启动

项目提供了 `run.sh` 一键脚本，默认：**gunicorn 单 worker + gthread 8 线程 + 监听地址取自 `OPS_WIKI_HOST`（代码默认 `127.0.0.1`）+ 可自动启动 cloudflared 快速隧道**。当前云服务器部署为 `OPS_WIKI_HOST=0.0.0.0`、`OPS_WIKI_TUNNEL=0`（从家庭网络直连）。日志与隧道状态在 `ops-wiki` 的 `logs/` 目录（作者本机为 `/Users/paohe/Documents/logs/ops-wiki`）。

```bash
# 首次部署先生成本地密钥；TOTP 为可选，不需要可删掉 .env 里的 OPS_WIKI_TOTP_SECRET
python scripts/init_security_env.py --account your@email

./run.sh start     # 启动 app + 公网隧道
./run.sh stop      # 先停隧道，再停 app
./run.sh restart   # 重启两者
./run.sh status    # 查看 app PID / 隧道 PID / 公网地址
./run.sh url       # 只打印当前公网地址
./run.sh tunnel    # app 已运行时只补启动隧道
```

- 公网地址是 `https://<随机>.trycloudflare.com`，**每次重启都会变化**；用 `./run.sh url` 查看当前地址。
- **当前部署 TOTP 已关闭**：登录页只需要邮箱 + 密码。若以后想启用 2FA，先在本机运行 `python scripts/init_security_env.py --force` 生成新的 `logs/ops-wiki/totp-setup.txt`（会同时轮换 SECRET_KEY），把其中的 `otpauth://` 加入 Authenticator，再重启并让 `OPS_WIKI_TOTP_SECRET` 生效；不要在远程首次登录前开启，否则会拿不到 6 位码。
- 公开注册默认关闭；新增用户或重置密码用本机 CLI：

```bash
python scripts/manage_users.py list                      # 显示 RESET（仍用初始密码）/ 最后登录
python scripts/manage_users.py create --email user@example.com --nickname Name [--admin]
python scripts/manage_users.py passwd --email user@example.com
python scripts/manage_users.py passwd --email admin      # 未绑定邮箱的引导管理员用别名找回
```

- `create` 建号会同时预置 API Key；`passwd` 重置后该用户下次登录会被要求再改一次密码
- 网页端已支持建号 / 改密 / 重置 / 管理员交接，CLI 保留作为**初始化与找回通道**

- 想临时禁用隧道：`.env` 设 `OPS_WIKI_TUNNEL=0`；想本机调试用 Flask 内置服务器：`OPS_WIKI_MODE=dev ./run.sh start`。
- 不要直接监听 `0.0.0.0`；公网入口只应经过 cloudflared。

> `run.sh` 固定 gunicorn worker 数为 `1`，**不要调大**：embedding 模型常驻约 2.7GB，多 worker 会各自加载一份；异步索引事件也保存在进程内存里。
>
> `run.sh` 的 `--metrics` 端口默认 `20242`，避免与 ai-coach 的 cloudflared 冲突；遇到 cloudflared `429` 会自动 60s/120s 退避重试。

### 环境变量速查

| 变量 | 作用 | 默认值 |
|------|------|--------|
| `OPS_WIKI_MODE` | `dev`（Flask 内置服务器）或 `gunicorn` | `gunicorn` |
| `OPS_WIKI_HOST` / `OPS_WIKI_PORT` | app 监听地址 | `127.0.0.1` / `5100` |
| `OPS_WIKI_TUNNEL` | `1` 启动 cloudflared；`0` 只跑本机 | `1` |
| `OPS_WIKI_SECRET_KEY` | session 签名密钥（**必填**，`.env`） | 无默认，缺失即启动失败 |
| `OPS_WIKI_TOTP_SECRET` | TOTP 密钥；留空则关闭 2FA | 当前部署留空（关闭） |
| `OPS_WIKI_ALLOW_REGISTRATION` | `1` 临时开启公开注册 | `0` |
| `OPS_WIKI_COOKIE_SECURE` | session cookie 是否 `Secure` | `1` |
| `OPS_WIKI_TRUST_PROXY` | 是否信任 cloudflared 的 `X-Forwarded-*` | `1` |
| `OPS_WIKI_MAX_UPLOAD_MB` | 单次请求体上限 | `64` |
| `OPS_WIKI_SESSION_HOURS` | 登录会话有效期 | `12` |
| `OPS_WIKI_MIN_PASSWORD_LENGTH` | 新密码最小长度 | `12` |
| `OPS_WIKI_HSTS` | HTTPS 响应是否带 HSTS | `0` |
| `LOG_DIR` | 日志、PID、隧道 URL 目录 | `/Users/paohe/Documents/logs/ops-wiki` |
| `FLASK_DEBUG` | 是否开启 Flask debug | `false` |
| `OPS_WIKI_EMBED_MODEL` | embedding 模型目录 | `~/Documents/modelscope/qwen/embedding` |
| `OPS_WIKI_EMBED_DEVICE` | 推理设备 | `cpu` |
| `OPS_WIKI_EMBED_DTYPE` | 权重精度 `fp32` / `bf16` | `fp32` |
| `OPS_WIKI_EMBED_THREADS` | CPU 推理线程数 | `4` |
| `OPS_WIKI_EMBED_BATCH` | 编码批大小 | `16` |
| `OPS_WIKI_EMBED_WARMUP` | 启动时预加载模型 | `true` |

## 项目结构

后端 Python 代码统一放在 `src/ops_wiki/` 包内并按职责拆成子包（core / models / routes / services），前端资源放在 `web/`，运行时数据与日志落在仓库外的个人数据目录。

```
ops-wiki/
├── run.sh                  # 一键启动/停止/重启/状态（start|stop|restart|status）
├── wsgi.py                 # WSGI 入口：配置日志 + 应用工厂
├── requirements.txt        # 依赖（含 gunicorn）
├── scripts/
│   ├── build_vectors.py    # 向量索引：解密文章 -> 分块 -> CPU 编码 -> 写入 sqlite-vec
│   ├── check_i18n.py       # 国际化一致性检查（残留中文 / 字典 key 对齐 / 后端文案覆盖）
│   ├── manage_users.py     # 用户管理 CLI：列表 / 建号（预置 API Key）/ 改密（支持 admin 别名）
│   ├── manage_api_key.py   # 只读 API Key：创建 / 列表 / 吊销
│   └── init_security_env.py# 生成 .env（SECRET_KEY 等）
├── src/
│   └── ops_wiki/           # 后端 Python 包（按用途归类为 4 个子包）
│       ├── core/           # 应用装配与配置
│       │   ├── app.py          # 应用工厂：蓝图、图片路由、sqlite-vec、建表/迁移、引导管理员
│       │   ├── config.py       # 配置：SECRET_KEY、数据库、邮件、图片目录、embedding 参数
│       │   └── extensions.py   # 扩展实例：db、login_manager
│       ├── models/         # 数据模型
│       │   └── models.py       # User、Node、NodePermission、ApiKey
│       ├── routes/         # 蓝图路由（按业务入口划分）
│       │   ├── auth.py         # 认证：登录（邮箱 / admin 别名）、改密、个人资料、API Key 自助
│       │   ├── views.py        # 主 API：节点 CRUD、树、搜索（标题/语义）、导入、分享、转让、图片上传
│       │   └── admin.py        # 管理：用户列表 / 新建 / 编辑（含管理员权限）/ 重置密码 / 审批 / 停用
│       └── services/       # 安全、检索与横切工具
│           ├── crypto.py       # 加解密：AES-256-GCM + RSA-2048 混合加密
│           ├── decorators.py   # 装饰器：管理员权限校验
│           ├── email_utils.py  # 邮件通知（无 SMTP 时降级为日志）
│           ├── api_key.py      # API Key：生成/校验/鉴权 + 每用户默认 Key 预置与轮换
│           ├── users.py        # 统一建号：初始密码、RSA 密钥对、强制改密标记、API Key
│           ├── security.py     # TOTP、滑动窗口限流、同源校验、密码强度
│           ├── embedding.py    # 本地 Qwen3-Embedding（CPU）懒加载与编码
│           ├── chunker.py      # 文章分块（标题+正文，带重叠）
│           ├── vector_store.py # sqlite-vec 建表与 KNN 检索
│           ├── indexer.py      # 单篇文章索引（解密 -> 分块 -> 编码 -> 写库）
│           ├── index_queue.py  # 保存后的异步重建：后台线程 + 去重队列 + 完成事件
│           └── i18n.py         # 后端国际化：中文 msgid -> 英文，JSON 出口统一翻译
├── web/                    # 前端资源
│   ├── templates/
│   │   └── index.html      # 单页应用入口（含登录/注册、编辑器、各类弹窗）
│   └── static/
│       ├── css/style.css   # 全局样式
│       ├── vendor/         # 本地化的前端依赖（vditor 富文本、mermaid、katex、purify 及字体），离线可用
│       └── js/             # 前端逻辑：i18n / api / auth / editor / tree / semantic / app
└── （仓库外，路径见 config.py 的 _ASSET_ROOT）
    ├── db/ops-wiki/wiki.sqlite   # SQLite 数据库（自动创建）
    └── imgs/                     # 上传 / 导入的图片（自动创建）
    # 日志：/home/ph/Documents/logs/ops-wiki/ops-wiki.log
```

### 目录划分原则

后端按“技术层 + 业务域”双重维度归类：`core` 放应用装配与全局配置、`models` 放数据模型、`routes` 放对外 API 蓝图、`services` 放加密/检索/通知/权限等可复用的横切能力。前端资源与后端代码分离到 `web/`，个人数据资产（数据库、图片）全部放在仓库外的 `_ASSET_ROOT` 下，绝不随代码提交。

### 数据库结构

业务表（SQLAlchemy 定义，启动时自动创建）：

| 表 | 说明 |
|----|------|
| `user` | 账号：邮箱、密码哈希、昵称、激活/管理员标志、RSA 密钥对、初始密码标记（`must_change_password`）、最后登录时间（`last_login_at`） |
| `node` | 文档树节点：标题、内容（article 为密文）、类型、父节点、排序、锁定字段 |
| `node_permission` | 授权/回收记录（`is_active` 区分授权与撤销） |
| `api_key` | 只读 API Key：sha256 哈希、前缀、状态、过期 / 最后使用时间（明文仅生成时出现一次） |

语义检索表（启动时自动创建，写入由索引脚本/异步任务完成）：

| 表 | 说明 |
|----|------|
| `node_chunk` | 分块元数据：`node_id`、块序号、标题、块文本、token 数 |
| `vec_node_chunk` | `vec0` 虚拟表，存 1024 维归一化向量，`rowid` 对应 `node_chunk.id` |
| `vec_index_state` | 每个节点的索引状态：内容指纹 `source_hash`、块数、模型标识 |
| `vec_meta` | 索引元信息：模型名、维度、构建时间 |

启动时还会做四件兼容处理（全部幂等）：

1. `_migrate_schema()` 给旧库补齐 `node.is_locked` / `node.lock_password_hash` / `node.api_hidden`、`user.must_change_password` / `user.last_login_at` 列；
2. `_bootstrap_admin()` 在**没有任何管理员**时自动创建 `admin / 123456`（`email` 为空字符串，只能先用别名登录），并为**所有用户**补齐默认只读 API Key；
3. `_init_vector_schema()` 幂等创建上述向量表；
4. 每个 SQLite 连接自动加载 `sqlite-vec` 扩展。

## API 概览

接口都是 JSON API，前缀 `/api`；响应中的报错/提示文案会按请求携带的 `ops-wiki-lang` cookie 自动切换中/英。

### 认证 `/api/auth`

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/config` | 公开登录页配置：`registration_enabled`、`totp_required`；仅当管理员从未登录且仍用初始密码时额外返回 `bootstrap{show,username,password}` |
| POST | `/register` | 公开注册；**默认关闭**。临时开启时空库首个用户必须提交 `setup_token`，新密码至少 12 位。网页「新建用户」走 `/api/admin/users`，不经过此接口 |
| POST | `/login` | 登录：标识可以是邮箱（大小写不敏感）或 `admin` 别名（仅对未绑定邮箱的管理员生效）；密码 + 可选 TOTP；成功记录 `last_login_at`；失败限流 IP 20/5min、账号 10/15min |
| POST | `/logout` | 登出 |
| GET | `/me` | 当前用户信息（含 `must_change_password`，前端据此强制改密） |
| POST | `/change-password` | 修改自己的密码：校验当前密码，新密码 ≥12 位且不得等于初始密码 / 当前密码 / 账号；失败限流 10/15min |
| PUT | `/profile` | 修改自己的昵称（邮箱只能由管理员在用户管理里改） |
| GET | `/api-key` | 查看自己的 API Key 元信息（前缀、创建时间、最后使用），**不返回明文** |
| POST | `/api-key/regenerate` | 轮换自己的默认 API Key：旧 Key 立即失效，新明文仅本次响应返回一次；限流 5 次/小时 |

### API Key（只读机器对接）

供 ai-coach 等机器调用方使用的**只读**密钥，与 Session 登录互不影响：

- 请求头：`X-API-Key: <明文>`（或 `Authorization: Bearer <明文>`）
- **全局只读**：携带 API Key 的任何 `POST / PUT / DELETE` 一律返回 403，写入只能由用户经 Web 界面完成
- Key 等价于其所属用户的只读身份，按该用户的节点权限过滤（所有者 + 被授权节点）
- **API 不可读范围**：右键菜单「文档保护」开启的节点及其子树（列表隐藏、详情 403、检索排除）；锁定文章（详情 403、检索排除）。Web 端不受影响
- 明文只在创建时显示一次，库中只存 sha256 哈希；支持吊销与可选过期时间
- **每个账号建号时自动预置一条名为 `default` 的 Key**（含管理员），存量用户启动时补齐；已在用的旧 Key（如 `ai-coach`）保持原状
- Web 端「账号」弹窗可查看前缀、**重新生成并一次性复制**（旧 Key 立即失效）；所有账号（含管理员）都只能管理自己的 Key，任何列表接口只返回 `has_api_key` 布尔
- 明文不可回显（库里只有哈希），忘记只能重新生成
- **内置「API 使用说明」**（账号 → API 使用说明）：按接口分 Tab，含方法/路径、请求参数、返回字段、响应示例，以及 curl、Python（requests）、Java（HttpClient）三种可直接复制的调用样例；内容来自 `web/static/api-docs.json`，中英双语随界面语言切换

管理（在 conda `wiki` 环境执行）：

```bash
python scripts/manage_api_key.py create --user <email> --name ai-coach [--days 365]
python scripts/manage_api_key.py list
python scripts/manage_api_key.py revoke <key_id>
```

调用示例：

```bash
curl -H "X-API-Key: owk_xxx" "http://127.0.0.1:5100/api/nodes?flat=true"
curl -H "X-API-Key: owk_xxx" "http://127.0.0.1:5100/api/nodes/semantic-search?q=部署&limit=5"
```

### 文档 `/api`

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/health` | 无鉴权健康检查（供 run.sh/隧道就绪探测），只返回 `{"status":"ok"}` |
| GET | `/nodes` | 获取文档树（`?flat=true` 返回平铺列表） |
| POST | `/nodes` | 创建节点（document 或 article，同级标题不可重复） |
| GET | `/nodes/:id` | 获取节点详情（含解密内容、被授权者列表、`is_owner` 标记）。返回 `locked`；锁定文章该接口始终 `content` 为空（前端展示密码遮罩），需另行调用 `/unlock` 获取明文 |
| PUT | `/nodes/:id` | 更新节点（标题或内容）。article 支持 `is_locked`（bool）与 `lock_password`；`is_locked: false` 才会真正关闭密码保护。内容或标题变化会触发异步重建向量 |
| DELETE | `/nodes/:id` | 删除节点及其子节点，并清理对应的向量索引 |
| PUT | `/nodes/:id/move` | 移动节点到新父节点（支持拖拽，防循环引用） |
| POST | `/nodes/batch-move` | 批量移动多个节点到同一父节点（左侧树多选拖拽使用；自动去重祖先/后代、防循环、预检同名） |
| PUT | `/nodes/:id/rename` | 重命名节点标题（会触发异步重建向量） |
| POST | `/nodes/:id/unlock` | 校验锁定密码；正确则**本次响应**返回明文 `content`（下次 GET 仍会被锁定），错误返回 401 |
| GET | `/nodes/search?q=&type=` | 标题关键词搜索（可选类型过滤） |
| GET | `/nodes/semantic-search?q=&limit=` | 语义检索（需已建索引）。按权限过滤并排除锁定文章，返回 `[{node, chunk_index, snippet, score}]` |
| GET | `/nodes/index-events?after=` | 轮询异步向量转换的完成事件（供页面 toast）。首次不带 `after` 只返回游标 `latest` |
| POST | `/nodes/:id/share` | 分享节点给其他用户（含邮件通知） |
| DELETE | `/nodes/:id/share/:grantee_id` | 取消分享 |
| POST | `/nodes/batch-authorize` | 批量授权/撤销（支持 `recursive` 递归子节点） |
| POST | `/nodes/:id/transfer` | 转让节点所有权（支持 `recursive` 递归转让 + 重加密） |
| POST | `/nodes/import/batch` | 批量导入 JSON 格式节点数据 |
| POST | `/nodes/import/file` | 通用文件导入（.txt/.md/.doc/.docx/.xlsx 等，multipart） |
| POST | `/nodes/:parent_id/import` | 导入 Markdown/纯文本到指定父节点下 |
| POST | `/nodes/:parent_id/import-word` | 导入 Word（.doc/.docx）到指定父节点下（图片保留原始位置；.doc 需 LibreOffice） |
| POST | `/nodes/:parent_id/import-excel` | 导入 Excel 到指定父节点下（多 Sheet 渲染为多个表格） |
| POST | `/images/upload` | 上传图片到本地图片库，返回访问 URL |
| POST | `/images/localize-external` | 启动全库外链图片本地化后台任务（仅 Session 登录；已有任务时返回 409） |
| GET | `/images/localize-external/status` | 查询外链图片本地化任务进度（`processed/total`、`images_saved`、`updated_ids` 等） |
| GET | `/users` | 列出可分享的活跃用户（排除自己） |

### 管理 `/api/admin`

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/users` | 所有用户列表（角色、状态、注册时间、最后登录、`must_change_password`、`has_api_key`；**不含任何 Key 材料**） |
| POST | `/users` | 新建用户：邮箱必填且唯一、昵称缺省取邮箱前缀、初始密码 `123456`、首登强制改密、自动预置 API Key |
| PUT | `/users/:id` | 编辑昵称 / 邮箱（绑定后不可清空，可换绑）/ 管理员权限（`is_admin`；不能取消自己，未绑定邮箱的管理员不可取消） |
| POST | `/users/:id/reset-password` | 重置密码为 `123456` 并要求下次登录改密（不能重置自己） |
| POST | `/users/:id/approve` | 审批激活用户 |
| POST | `/users/:id/deactivate` | 停用用户（不能停自己；停用后 Session 与 API Key 立即失效） |

### 页面与静态文件

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 单页应用入口 |
| GET | `/images/<filename>` | 访问导入/上传的图片文件 |
| GET | `/static/...` | 前端静态资源（CSS / JS / vendor） |

## 开发与维护

### 国际化一致性检查

新增或修改文案后跑一次，避免漏译：

```bash
python scripts/check_i18n.py
```

它会检查四件事：

1. 前端 JS 里除注释/开发者日志外，不应残留中文字面量
2. `index.html` 用到的 `data-i18n*` key 必须都在字典里
3. `i18n.js` 的 `en` / `zh` 两套 key 必须完全一致
4. 后端所有 `jsonify` 的 `error` / `message` 文案都能被 `services/i18n.py` 翻译成英文

另外它还会扫描 JS 模板字符串：`I18n.t()` 若写在反引号的**字面量区**（而不是 `${}` 里）会被当成纯文本原样输出，这种情况会直接报错。

### 新增文案的正确写法

| 场景 | 写法 |
|------|------|
| 静态 HTML | 英文默认文案 + `data-i18n="key"`，属性类用 `data-i18n-placeholder` / `data-i18n-title` / `data-i18n-aria` |
| JS 拼字符串 | `'<p>' + I18n.t('key') + '</p>'` |
| JS 模板字符串 | `` `<p>${I18n.t('key')}</p>` ``（注意必须用 `${}`） |
| 带参数 | `I18n.t('key', { name: value })`，字典里写 `{name}` 占位 |
| 后端提示 | handler 里照常写中文，同时往 `services/i18n.py` 的 `EN`（精确）或 `PATTERNS`（带参数）里补一条 |
| 非 JSON 消息（如邮件） | `services/i18n.py` 的 `t('email.share.subject', nickname=..., title=...)` |

### 重建向量索引

- 日常编辑：保存后自动异步重建，无需干预
- 换了 embedding 模型、或调整了分块参数：`python scripts/build_vectors.py --rebuild`
- 只怀疑某篇不对：`python scripts/build_vectors.py --node-id <id> --force`
- 手工改过数据库、删过节点：加 `--prune` 清理残留分块

## 注意事项

- 默认使用 SQLite，并发写多的时候可能会有锁冲突（连接超时设为 5 秒）。小团队（几十个人）问题不大，人多了建议换 PostgreSQL。
- 加密是 article 类型自动触发的，document 类型不加密。加密后的内容在数据库里是密文，但前端展示时会解密，所以**公网部署必须上 HTTPS**，否则中间人能看到明文。
- 分享文档时，会用被分享者的 RSA 公钥重新加密 AES 密钥。如果被分享者还没登录过（没有密钥对），分享会失败。
- 转让节点所有权时，系统会用当前所有者的私钥解密，再用新所有者的公钥重新加密。递归转让时每个子节点都会独立重加密。
- `SECRET_KEY` 建议换掉默认值。虽然它不直接用于内容加密（内容加密走 RSA），但它影响 session 签名。
- 管理员不能删自己的账号，只能让别的管理员来停用。
- Word 文档中的图片在导入时会被提取保存到 `imgs/` 目录，通过 `/images/` 路由访问，并保留在文档中的原始段落位置。
- Word 导入生成的 Markdown 会在段落、图片、链接块之间统一留一行空行；Word 超链接会写成 `[文本](URL)`。`.doc` 依赖 LibreOffice headless 先转 `.docx`（图片/链接保真），未安装 LibreOffice 时 `.doc` 会返回明确错误。
- Markdown / Word 里的外链图片在导入时会尝试下载到本地：单张上限 20MB、单篇默认 120 秒预算，并发 6 路；只接受 http/https，解析到内网/回环地址的 URL 会被拒绝（SSRF 防护）。下载失败只会保留原外链，不影响导入。
- 下载下来的 SVG 在 `/images/` 响应中额外带 CSP 沙箱与 `nosniff`，直接访问文件也不会执行其中的脚本。
- 顶栏「修复图片」会遍历当前用户拥有、未锁定且文章类型为 article 的节点，解密 → 改写 → 重新加密，内容有变化才写回并重建向量；因此重复执行是幂等的。任务运行期间不要同时编辑文章。
- 左侧树拖拽时，折叠节点需要悬停满 3 秒才会自动展开，快速划过不会改变树的展开状态。
- Excel 导入时，每个 Sheet 会渲染为一个独立的 Markdown 表格，以 `## Sheet名称` 作为二级标题。
- 删除节点时，其直接子节点会**上移**到被删节点的父节点下，而不是级联删除。
- 被分享的节点在分享对象的树中也能看到完整的父级链（祖先节点即使没有直接权限也会显示）。
- 语义检索的索引状态用「标题 + 明文正文」的 SHA-256 指纹判断是否需要重建；因此只用脚本做增量时，指纹未变的文章会被跳过（这正是 `--force` 的用途）。
- 分块文本会以明文形式存入 `node_chunk`（用于展示命中片段）。若对这一点敏感，可以改为只存向量、检索时再解密取片段。
- 邮件通知的语言跟随**分享者的当前界面语言**，而不是收件人的语言。
- 数据库、图片、日志都在 `.gitignore` 里，不会随代码提交；`_ASSET_ROOT` 是作者机器上的绝对路径，部署到别处记得改。
- 编辑器以**空行**切块（代码围栏与独立 `$$` 公式内部的空行不切）；连续多个空行在保存时会归一化为一个。
- 行首退格会与上一行合并，但**代码块和表格不参与合并**（强行并会破坏结构），此时退格到行首不动作。
- 粘贴的 Markdown 会**直接渲染成块**；如果只想保留源码，用 `Ctrl/⌘+Shift+V`。
- 撤销以「块」为单位（每块是独立的编辑框），不提供跨块整页撤销。
- API Key 明文只在生成时出现一次（库中只有 sha256 哈希），忘记只能重新生成；旧 Key 可继续用脚本吊销。
- 引导管理员是唯一允许空邮箱的账号：未绑定邮箱时只能用 `admin` 别名登录，绑定后与普通账号一样只能用邮箱登录；未绑定邮箱时不能取消其管理员权限（会锁死账号）。
- 初始密码 `123456` 只是引导值：正常使用前必须改为 ≥12 位的新密码，且新密码不能与初始密码 / 当前密码 / 账号相同。
- **富文本编辑器（Vditor）整包本地化约 11MB**（`web/static/vendor/vditor/`，已裁掉未用的 mathjax/echarts/graphviz 等），离线可用、不走 CDN；升级版本会改变 CSP 哈希。
- 升级 Vditor 后必须重算并替换 CSP 里的 3 个哈希，否则工具栏图标与中英文语言包会被拦：
  ```bash
  cd web/static/vendor/vditor/dist/js
  for f in icons/ant.js i18n/zh_CN.js i18n/en_US.js; do
    printf '%s sha256-%s\n' "$f" "$(openssl dgst -sha256 -binary "$f" | openssl base64 -A)"
  done
  ```
  把输出写进 `src/ops_wiki/core/app.py::_APP_CSP` 的 `script-src`（只放行这些文件，不要开 `unsafe-inline`）。
- 编辑态是**单文档渲染**（Vditor），不具备只读路径的逐块故障隔离；关键词高亮搜索也只在只读视图可用。
- 编辑面的 XSS 过滤来自 Vditor 的 `sanitize: true`；**阅读路径仍由 marked + DOMPurify 兜底**，存储型 XSS 的最终防线没有变。

## 公网访问安全模型（快速隧道）

当前公网访问 = **cloudflared 快速隧道 + 应用层加固**：

- 监听地址由 `.env` 的 `OPS_WIKI_HOST` 决定：**当前云服务器部署为 `0.0.0.0:5100`**（用户从家庭网络直连，`OPS_WIKI_TUNNEL=0`）；gunicorn 单 worker + 8 gthread，`ProxyFix` 解析反代的 `X-Forwarded-Proto/Host/For`。外网暴露的安全边界由云安全组 / 强口令 / 可选 HTTPS 反代承担——**不要擅自把监听改回 loopback 或开关隧道**。
- 登录：密码 + 可选 TOTP；**当前部署 TOTP 关闭**。IP 20 次失败/5 分钟、账号 10 次失败/15 分钟；未知账号也执行一次 dummy scrypt，降低时序枚举。
- 账号基线（2026-12）：初始密码账号（引导管理员 / 管理员新建 / 被重置密码）除「改密 / 登出 / 重新登录」外的**所有非 GET 请求直接 403**，强制改密不只靠前端弹窗；改密需校验当前密码且限流；邮箱绑定后不可解绑（仅可换绑），管理员绑定邮箱后 `admin` 别名自动失效。
- 会话：`HttpOnly`、`Secure`、`SameSite=Lax`、12 小时过期；停用账号的旧 session 立即失效。
- 注册默认关闭；空库首次初始化必须提供本机 `OPS_WIKI_SETUP_TOKEN`（正常部署直接用 `manage_users.py create`）。
- 所有非 GET 请求校验 `Origin`/`Referer` 同源（无 Origin 的非浏览器客户端放行，由登录/API Key 鉴权负责）。
- 安全响应头：CSP（`script-src 'self'`）、`X-Frame-Options: DENY`、`nosniff`、`Referrer-Policy`、`Permissions-Policy`、`X-Robots-Tag`；`/`、`/api/*`、`/images/*` 禁止缓存。
- 上传：请求体 64MB 上限、图片单张 20MB、按魔数识别格式；图片文件名使用 `secrets.token_hex`。
- Mermaid 使用 `antiscript` 并把渲染 SVG 再过 DOMPurify；DOMPurify 缺失时预览 fail closed。
- 数据权限：创建/移动/批量导入只能挂到自己的节点下；删除包含他人子节点的父节点会被拒绝；API Key 的标题/语义检索按完整祖先链排除「文档保护」子树。

**残余风险：**

- 快速隧道没有 Cloudflare Access / WAF；登录限流、关闭注册、CSRF 与 CSP 是主防线。需要更强保障时请升级为**命名隧道 + Cloudflare Access**，或使用 Tailscale/VPN。
- **TOTP 当前关闭时，密码是唯一凭据**：必须使用足够长且唯一的密码，不要复用其他网站密码；如怀疑泄露，立即用 `manage_users.py passwd` 轮换。
- 快速隧道 URL 每次重启都会变化，且没有 uptime 保证；URL 不是访问控制手段。
- TOTP 为可选能力；启用时是单用户全局密钥，以后新增多个用户时应改为每用户独立 TOTP。
- `/images/<file>` 仍只校验登录，没有按节点 ACL；单用户 + 关闭注册 + 强随机文件名下可接受。
- 限流在进程内存中，重启清零；日志有轮转但不是防篡改审计库。
- SQLite 内含 RSA 私钥；备份文件必须与数据库同等保护。
- Word/Excel 解析（含 LibreOffice）以应用用户权限运行；上传入口仅限已登录所有者。

## 许可

MIT License，详见 [LICENSE](LICENSE)。
