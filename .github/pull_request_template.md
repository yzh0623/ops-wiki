<!--
 * Copyright (c) 2008-2026 广东跑合中药材电子商务有限公司 by yuanzhenhui email: yuanzhenhui@paohe.cn, All Rights Reserved.
 * @Author: yuanzhenhui
 * @Date: 2026-12-29 13:56:49
 * @LastEditors: yuanzhenhui
 * @LastEditTime: 2026-12-29 14:39:13
 * @FilePath: /ops-wiki/.github/pull_request_template.md
-->

## 变更摘要

<!-- 一两句话说明改了什么、为什么。 -->

## 关联 Spec / ADR

- Spec：`specs/NNN-kebab-slug/`（trivial 变更写「无（trivial）」）
- ADR：`docs/adr/NNNN-*.md`（新增 / 更新 / 无）

## 宪法合规自检（详见 `docs/constitution.md`）

- [ ] 未削弱只读 API Key 守卫，未给 API 增加写能力或白名单
- [ ] 未破坏文档保护（祖先链判定 / 收回授权 / 禁止分享、批量授权、转让）与锁定文章排除
- [ ] 未破坏内容加密、权限过滤、Session 登录兼容
- [ ] 未破坏账号闭环（`provision_user()`、强制改密写拦截、邮箱 / 角色规则）
- [ ] 未削弱限流、CSRF 同源校验、安全响应头、上传校验、DOMPurify / Mermaid / SSRF 防护
- [ ] 未从 CDN 引入资源；CSP 未放宽（如升级 Vditor，已重算并替换 3 个 sha256 哈希）
- [ ] 编辑器改动保持 Markdown 唯一存储、只读分块渲染（无整页回退）与阅读位置语义
- [ ] 新增 / 修改中文文案已同步 `services/i18n.py`（`EN` / `PATTERNS`）与前端 i18n
- [ ] 未提交 `.env`、密钥、数据文件、模型或真实 API Key
- [ ] 仅使用当前任务所需文件与真实证据；未读取 `.env`、密钥、生产数据、数据库或无关目录
- [ ] 架构事实已标注文件依据；无依据内容标记为「架构提案 / 待验证」
- [ ] 涉及 `docs/constitution.md` §13.5 的人工批准动作已获 CODEOWNERS 负责人批准（或注明「无」）；未修改 GitLab 任何配置
- [ ] 变更不违反 `docs/constitution.md` 第 10 节红线

## 验证记录（必须来自实际执行）

- [ ] `./scripts/verify.sh` 通过（含 pytest 自动化测试与本地字体检查）
- [ ] `./run.sh python -m pytest` 通过（涉及核心逻辑时已新增 / 更新测试）
- [ ] `./run.sh python scripts/check_i18n.py` 通过（涉及文案时）
- [ ] `./run.sh python scripts/check_docs.py` 通过（涉及文档时）
- [ ] 已执行 `docs/constitution.md` §11.2 中与本变更相关的回归项（逐项列出命令 / 结果）
- [ ] 涉及守卫 / 鉴权 / 文档保护时，已实测宪法 §2.6 的 9 项 curl 用例
- [ ] 涉及只读接口时，已同步 `web/static/api-docs.json` 并回归 6 个 Tab
- [ ] 拆分功能已在独立分支 / worktree 完成「失败测试 / 验收证据 → 最小实现 → 独立环境集成测试 → 检查点」并记录

**实际验证输出摘要：**

```text
（粘贴 verify.sh / 回归结果；失败或跳过项必须如实说明）
```

## 文档同步

- [ ] `docs/architecture.md` 已更新（模块 / 数据 / 接口 / 流程 / 依赖 / 测试变化）
- [ ] `docs/adr/` 已新增或更新（架构决策变化）
- [ ] `web/static/api-docs.json` 已同步（只读接口变化）
- [ ] `README.md` 与 `README.en.md` 已同步（用户可见行为 / 配置变化）
- [ ] `specs/NNN-kebab-slug/` 状态与验证记录已更新
- [ ] 复盘问题已脱敏更新到 `docs/observations.csv`（如适用；状态 `promoted` / `closed`，不删除记录）

## 风险与回滚

- 风险：
- 回滚方式：
