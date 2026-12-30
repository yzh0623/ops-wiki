# CodeBuddy 模块规则

本目录只放**模块专用规则**（模块边界、证据入口、局部检查清单）。规范正文的单一事实来源：

- 长期原则 / 红线：[docs/constitution.md](../../docs/constitution.md)（§10 红线、§13 事实与审批、§14 工作纪律）
- 每次工作都要知道的短规则：[AGENTS.md](../../AGENTS.md)
- 当前架构事实：[docs/architecture.md](../../docs/architecture.md)（事实必须标注文件依据）
- 流程技能：`.agents/skills/ops-wiki-workflow/SKILL.md`
- 问题观察：[docs/observations.csv](../../docs/observations.csv)
- 机械门禁：`scripts/verify.sh`、`scripts/check_docs.py`、`scripts/check_i18n.py`

## 读取边界（强制）

- 只读当前任务需要的文件和真实证据；给 AI 的上下文不含整仓库。
- **禁止读取**：`.env`、密钥 / 证书 / 令牌、生产数据库或备份、`data/`、`../prod/data/`、`../bak-lite/`、`imgs/`、`models/`、日志、客户数据与无关目录；除非用户当次明确批准且只读、最小范围、脱敏。
- 每条架构事实标注文件依据；没有依据的写「架构提案 / 待验证」。

## 规则索引

| 模块 | 规则文件 | 适用路径 |
|---|---|---|
| 后端 / API | [backend-api.md](backend-api.md) | `src/ops_wiki/**`、后端脚本 |
| 编辑器 / 渲染 | [editor-rendering.md](editor-rendering.md) | `web/static/js/editor.js`、编辑区模板 / 样式、CSP |
| 前端 / i18n / API 文档 | [frontend-i18n.md](frontend-i18n.md) | `web/**`、`services/i18n.py`、`api-docs.json` |
| 安全 / 账号 / 权限 | [security-accounts.md](security-accounts.md) | `core/app.py`、`routes/auth.py`、`routes/admin.py`、`services/security.py`、`api_key.py`、`users.py`、`crypto.py`、`protection.py` |
| 文档 / 规格 / 规则治理 | [docs-governance.md](docs-governance.md) | `docs/**`、`specs/**`、`templates/**`、`AGENTS.md`、检查脚本 |
| AI 配置 / 润色 / 校验 / 选中润色 | [ai-features.md](ai-features.md) | `routes/ai.py`、`services/ai_provider.py`、`services/web_search.py`、`web/static/js/ai.js`、`web/static/js/editor.js` AI 接口 |

## 规则变更

- 新规则先作为观察记录进入 `docs/observations.csv`；达阈值或 P0/P1 后 AI 只生成修改建议，由负责人审批（宪法 §14.2 / §14.4）。
- 禁止在本目录复制宪法正文；只写模块局部约定并链接回权威条款。
