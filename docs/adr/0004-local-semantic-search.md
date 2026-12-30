# 0004. 本地 sqlite-vec 语义检索与异步索引

- **状态**：已接受
- **日期**：2026-12-29（整理自既有实现）
- **决策者**：ops-wiki 维护者
- **关联**：宪法 §1、§5.1、§8；架构 §10

---

## 背景

- 知识库需要自然语言检索，但项目定位零外部服务（不引入向量数据库 / 独立推理服务）。
- 运行环境为 CPU 为主的单机部署；模型约 1.2GB，需要可选的下载与优雅降级。
- 索引重建不能阻塞保存操作；前端需要感知后台索引结果。

## 决策

1. **存储与检索**：使用 `sqlite-vec` 扩展，与业务数据同在 `wiki.sqlite`；`vec_node_chunk` 为 1024 维 `vec0` 虚拟表，`rowid = node_chunk.id`。
2. **模型**：本地 Transformer embedding（默认 `Qwen/Qwen3-Embedding-0.6B`，1024 维），进程内懒加载单例；支持 BGE（BERT 系，`[CLS]` 池化 + 中文指令）与 Qwen 系（last-token 池化 + 英文指令）；设备 CPU / GPU 可配，GPU 不可用回退 CPU。
3. **分块**：标题前缀 + 段落贪心累积；目标 450 token、15% 重叠、上限 512。
4. **增量索引**：内容指纹 `source_hash(title, plaintext)` 存于 `vec_index_state`；保存 / 新建 / 改名 / 导入后由 `services/index_queue.py` 后台 daemon 线程去重执行；事件写入进程内 `deque(maxlen=500)`，前端轮询 `GET /api/nodes/index-events` 显示 toast。
5. **权限与排除**：`vector_store.search` 提供 Web / API 两套静态 SQL——Web 仅排除锁定文章；API 额外按 `api_hidden` 过滤，并由路由层按完整祖先链复核；锁定文章不进入索引。
6. **降级**：模型或依赖缺失时 `embedding_available()` 为假——索引返回 `skipped`，检索返回 503；其余功能不受影响。
7. **脚本**：`scripts/build_vectors.py` 支持增量、`--rebuild`、`--node-id --force`、`--prune`。

## 后果

### 正面

- 零外部服务，部署简单；数据与向量同库同备份。
- 模型缺失不影响编辑、权限、分享等核心功能。
- 增量指纹避免全量重建，单 worker 内共享内存事件与模型单例。

### 负面 / 权衡

- **单 worker 成为硬约束**：索引队列、事件 deque、embedding 单例都在进程内存；多 worker 会导致状态分裂。
- 向量维度固定 1024，更换模型必须满足维度并重建全部索引。
- 模型常驻内存（CPU 约数 GB），低内存环境可关闭 `OPS_WIKI_EMBED_WARMUP`。
- 语义检索限流 30/min 基于进程内滑动窗口，同样依赖单进程。

## 约束与合规

- 不得让语义检索绕过权限过滤 / 锁定排除 / `api_hidden` 排除；不得在未重构进程内状态前切换多 worker。
- 修改索引 / 检索后回归权限过滤、锁定排除、受保护子树 API 排除、模型缺失降级与重建脚本。

## 参考

- `src/ops_wiki/services/embedding.py`
- `src/ops_wiki/services/chunker.py`
- `src/ops_wiki/services/vector_store.py`
- `src/ops_wiki/services/indexer.py`
- `src/ops_wiki/services/index_queue.py`
- `scripts/build_vectors.py`
