'''
本地语义向量服务：本地 Transformer 模型（BGE / Qwen3-Embedding 均可）。
Local embedding service backed by a local Transformer model (BGE or Qwen).

设计要点 / Design notes:
    - 模型懒加载 + 进程内单例，避免重复载入
      Lazy-loaded process-wide singleton so the weights are only read once
    - 设备由 OPS_WIKI_EMBED_DEVICE 决定：gpu/cuda 自动映射到 CUDA，
      不可用时回退 CPU（也可显式指定 cpu）
      Device comes from OPS_WIKI_EMBED_DEVICE: gpu/cuda maps to CUDA and falls
      back to CPU when unavailable; cpu can also be forced explicitly
    - bert 系（BGE）：右填充 + [CLS] 池化；qwen 系：左填充 + last-token 池化
      bert-family (BGE): right padding + [CLS] pooling;
      qwen-family: left padding + last-token pooling
    - 文档侧不加 instruction，查询侧按模型家族加官方检索 instruction 前缀
      Documents are embedded raw; queries get the official retrieval instruction
'''
from __future__ import annotations

import logging
import threading

from ..core.config import Config

logger = logging.getLogger(__name__)

# 模型与分词器单例（懒加载）
# Model and tokenizer singletons, created on first use
_tokenizer = None
_model = None
_load_lock = threading.Lock()
_infer_lock = threading.Lock()

# Qwen3-Embedding 官方检索 instruction：只加在 query 上，文档不加
# Official retrieval instruction: prepended to queries only, never to documents
QUERY_INSTRUCTION = 'Given a web search query, retrieve relevant passages that answer the query'

# BGE（bert 系）官方中文检索指令：同样只加在 query 上
# BGE (bert family) official Chinese retrieval instruction, queries only
BGE_QUERY_INSTRUCTION = '为这个句子生成表示以用于检索相关文章：'

# bert 系模型（BGE 等）的 config.model_type 集合：用 CLS 池化
# model_type values of bert-family models (e.g. BGE): pooled via the CLS token
_BERT_MODEL_TYPES = {'bert', 'xlm-roberta', 'roberta'}

# 当前模型的 model_type（首次加载时确定；None 表示尚未加载）
# Current model's model_type (fixed at first load; None means not loaded yet)
_model_type: str | None = None

# 解析后的推理设备（cuda/cpu 等；None 表示尚未解析）
# Resolved inference device (cuda/cpu, etc.); None means not resolved yet
_resolved_device: str | None = None


# 当前是否为 bert 系模型（决定池化方式与 query 指令）
# Whether the loaded model is bert-family (picks pooling style and query instruction)
def is_bert_family() -> bool:
    return (_model_type or '') in _BERT_MODEL_TYPES


# query 侧指令前缀：随模型家族切换
# Query-side instruction prefix, switched by model family
def query_instruction() -> str:
    return BGE_QUERY_INSTRUCTION if is_bert_family() else QUERY_INSTRUCTION


# 当前设备标签（日志用）
# Current device label, for logging
def device_label() -> str:
    return _resolve_device()


# 解析推理设备：gpu/auto 映射为 cuda，CUDA 不可用时回退 CPU
# Resolve the inference device: gpu/auto -> cuda, falling back to CPU
def _resolve_device() -> str:
    global _resolved_device
    if _resolved_device is not None:
        return _resolved_device
    want = (Config.EMBED_DEVICE or 'cpu').strip().lower()
    if want in ('gpu', 'auto'):
        want = 'cuda'
    if want.startswith('cuda'):
        import torch
        if not torch.cuda.is_available():
            logger.warning('请求 GPU 推理但 CUDA 不可用，回退 CPU / CUDA unavailable, falling back to CPU')
            want = 'cpu'
    _resolved_device = want
    return _resolved_device


# 权重精度：fp32（默认）、bf16 或 fp16（GPU 上常用）
# Weight precision: fp32 by default, bf16, or fp16 (common on GPU)
def _torch_dtype():
    import torch
    return {
        'bf16': torch.bfloat16,
        'bfloat16': torch.bfloat16,
        'fp16': torch.float16,
        'float16': torch.float16,
        'half': torch.float16,
    }.get(Config.EMBED_DTYPE.lower(), torch.float32)


# 依赖与模型文件是否就绪（不触发加载），供路由做优雅降级
# Check deps and model files without loading, so routes can degrade gracefully
def embedding_available() -> bool:
    import os
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
        return os.path.isdir(Config.EMBED_MODEL_PATH)
    except Exception:
        return False


# 懒加载分词器与模型（进程内只加载一次，多线程安全）
# Lazy-load the tokenizer and model once per process (thread-safe)
def _load():
    global _tokenizer, _model, _model_type
    if _model is not None:
        return
    with _load_lock:
        if _model is not None:
            return
        import os

        import torch
        from transformers import AutoConfig, AutoTokenizer, AutoModel

        path = Config.EMBED_MODEL_PATH
        if not os.path.isdir(path):
            raise FileNotFoundError(f'embedding 模型目录不存在 / model dir missing: {path}')

        # CPU 推理线程数：实测 4 线程吞吐最佳，线程过多会互相争抢
        # 4 threads measured fastest on CPU; more threads contend and slow down
        torch.set_num_threads(max(1, min(Config.EMBED_THREADS, os.cpu_count() or 1)))

        # GPU fp32 打开 TF32：矩阵乘吞吐约翻倍，对检索精度影响可忽略
        # Enable TF32 for GPU fp32: about 2x matmul throughput, negligible impact
        if _resolve_device().startswith('cuda'):
            torch.backends.cuda.matmul.allow_tf32 = True
            torch.backends.cudnn.allow_tf32 = True

        # 先读配置确定模型家族：bert 系（BGE）右填充 + CLS 池化
        # （左填充会把 [CLS] 推离位置 0），qwen 系左填充 + last-token 池化
        # Read the config first: bert-family (BGE) needs right padding + CLS pooling
        # (left padding would push [CLS] away from position 0); qwen uses left.
        _model_type = str(getattr(AutoConfig.from_pretrained(path), 'model_type', '') or '')
        tokenizer = AutoTokenizer.from_pretrained(
            path, padding_side='right' if is_bert_family() else 'left'
        )
        model = AutoModel.from_pretrained(
            path, torch_dtype=_torch_dtype(), low_cpu_mem_usage=True
        )
        model = model.to(_resolve_device()).eval()

        _tokenizer, _model = tokenizer, model


# 暴露分词器，供分块器统计 token 长度
# Expose the tokenizer so the chunker can measure token length
def get_tokenizer():
    _load()
    return _tokenizer


# 统计文本 token 数
# Count tokens in a piece of text
def count_tokens(text: str) -> int:
    if not text:
        return 0
    return len(get_tokenizer().encode(text, add_special_tokens=False))


# 批量编码：按模型家族池化 + L2 归一化
# Batch encode: pool by model family, then L2-normalise
def _encode(texts: list[str], batch_size: int, max_tokens: int) -> list[list[float]]:
    import torch

    if not texts:
        return []
    _load()
    device = _resolve_device()
    vectors: list[list[float]] = []

    # 推理串行化，避免多个请求同时抢 CPU
    # Serialise inference so concurrent requests do not fight over the CPU
    with _infer_lock:
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            enc = _tokenizer(
                batch,
                padding=True,
                truncation=True,
                max_length=max_tokens,
                return_tensors='pt',
            )
            enc = {k: v.to(device) for k, v in enc.items()}
            with torch.no_grad():
                output = _model(**enc)
            if is_bert_family():
                # BGE 官方用法：取 [CLS]（右填充下固定在位置 0）
                # BGE official recipe: pool the [CLS] token (position 0, right padding)
                pooled = output.last_hidden_state[:, 0, :]
            else:
                # 取序列最后一个位置（左填充下即最后一个有效 token）
                # 注意：不能用 attention_mask.sum()-1，左填充时那指向的是 padding
                # Take the final position (the last real token under left padding).
                # Do NOT use attention_mask.sum()-1: with left padding that points at a pad.
                pooled = output.last_hidden_state[:, -1, :]
            pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
            vectors.extend(pooled.cpu().tolist())

    return vectors


# 编码文档（不加 instruction）
# Embed documents (no instruction prefix)
def embed_documents(
    texts: list[str],
    batch_size: int | None = None,
    max_tokens: int | None = None,
) -> list[list[float]]:
    return _encode(
        texts,
        batch_size or Config.EMBED_BATCH_SIZE,
        max_tokens or Config.EMBED_MAX_TOKENS,
    )


# 编码查询（加官方检索 instruction 前缀）
# Embed a query (with the official retrieval instruction prefix)
def embed_query(query: str) -> list[float]:
    # 先加载模型，确保 model_type 已确定后再选指令前缀
    # Load first so model_type is known before picking the instruction prefix
    _load()
    if is_bert_family():
        text = f'{query_instruction()}{query}'
    else:
        text = f'Instruct: {QUERY_INSTRUCTION}\nQuery: {query}'
    return _encode([text], Config.EMBED_BATCH_SIZE, Config.EMBED_MAX_TOKENS)[0]
