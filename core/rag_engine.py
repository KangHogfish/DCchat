"""
core/rag_engine.py - ChromaDB 向量知识库引擎（Per-Guild 隔离）

负责：
  - 初始化并管理本地 ChromaDB 持久化实例
  - 为每个服务器（Guild）维护独立的 collection，实现知识隔离
  - 提供"写入记忆"接口（文本 → 向量化 → 存入对应 Guild 的 collection）
  - 提供"检索记忆"接口（查询语句 → 语义相似度搜索 → 仅在该 Guild 范围检索）
  - 提供"删除记忆"接口（按 message_id 精确删除）

注意：ChormDB 的 Embedding 计算是 CPU 密集型同步操作。
所有涉及 collection.add / collection.query 的调用都通过
asyncio.to_thread() 放入线程池，避免阻塞事件循环导致
Discord Gateway 心跳超时断连。
"""
import asyncio
import logging
from pathlib import Path

import chromadb

import config

logger = logging.getLogger(__name__)

# ChromaDB 持久化目录
_CHROMA_PATH = Path(__file__).parent.parent / "data" / "chromadb"

# 全局 ChromaDB 客户端（所有 Guild 共享同一个 PersistentClient）
_client: chromadb.ClientAPI | None = None

# Per-Guild collection 缓存: guild_id -> Collection
_collections: dict[int, chromadb.Collection] = {}


def _get_client() -> chromadb.ClientAPI:
    """获取或初始化全局 ChromaDB 客户端（同步，由 to_thread 调用）。"""
    global _client

    if _client is not None:
        return _client

    _CHROMA_PATH.mkdir(parents=True, exist_ok=True)

    logger.info("初始化 ChromaDB | 路径: %s | Embedding: %s",
                _CHROMA_PATH, config.RAG_EMBEDDING_MODEL)

    _client = chromadb.PersistentClient(path=str(_CHROMA_PATH))
    return _client


def _init_guild_collection(guild_id: int) -> chromadb.Collection:
    """同步初始化指定 Guild 的 collection（由 to_thread 调用）。"""
    client = _get_client()

    collection_name = f"guild_{guild_id}"
    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )

    logger.info("ChromaDB Guild collection 就绪: %s（已有 %d 条记录）",
                collection_name, collection.count())

    _collections[guild_id] = collection
    return collection


async def _get_guild_collection(guild_id: int) -> chromadb.Collection:
    """获取或异步初始化指定 Guild 的 collection（延迟加载）。"""
    if guild_id in _collections:
        return _collections[guild_id]
    return await asyncio.to_thread(_init_guild_collection, guild_id)


# ============================================================
# 写入记忆（单条消息）
# ============================================================

def _sync_add_memory(collection: chromadb.Collection, doc_id: str,
                     content: str, metadata: dict) -> bool:
    """同步写入单条记忆（由 to_thread 调用）。"""
    existing = collection.get(ids=[doc_id])
    if existing and existing["ids"]:
        return False  # 已存在

    collection.add(
        documents=[content],
        metadatas=[metadata],
        ids=[doc_id],
    )
    return True


async def add_memory(
    guild_id: int,
    message_id: int,
    content: str,
    metadata: dict,
) -> None:
    """
    将一条消息写入指定 Guild 的向量知识库。

    Args:
        guild_id:   Discord 服务器 ID（用于隔离知识库）
        message_id: Discord 消息 ID（作为唯一标识）
        content:    消息文本内容
        metadata:   附加元数据（author_name, channel_name, guild_name, saved_by 等）
    """
    collection = await _get_guild_collection(guild_id)
    doc_id = str(message_id)

    added = await asyncio.to_thread(
        _sync_add_memory, collection, doc_id, content, metadata
    )

    if added:
        logger.info("记忆写入成功 | guild=%s | message_id=%s | 长度=%d 字符",
                     guild_id, message_id, len(content))
    else:
        logger.info("记忆已存在，跳过写入: guild=%s | message_id=%s",
                     guild_id, message_id)


# ============================================================
# 检索记忆
# ============================================================

def _sync_query(collection: chromadb.Collection, query: str,
                top_k: int) -> list[dict]:
    """同步执行语义搜索（由 to_thread 调用）。"""
    count = collection.count()
    if count == 0:
        return []

    results = collection.query(
        query_texts=[query],
        n_results=min(top_k, count),
    )

    memories: list[dict] = []
    if results and results["documents"]:
        for i, doc in enumerate(results["documents"][0]):
            memories.append({
                "content": doc,
                "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                "distance": results["distances"][0][i] if results["distances"] else 0,
            })
    return memories


async def query_memories(
    guild_id: int,
    query: str,
    top_k: int | None = None,
) -> list[dict]:
    """
    在指定 Guild 的知识库中进行语义相似度搜索。

    Args:
        guild_id: Discord 服务器 ID（限定搜索范围）
        query:    用户的提问文本
        top_k:    返回的最大结果数（默认从 config 读取）

    Returns:
        按相似度排序的结果列表，每个元素包含 content、metadata、distance
    """
    if top_k is None:
        top_k = config.RAG_TOP_K

    collection = await _get_guild_collection(guild_id)
    memories = await asyncio.to_thread(_sync_query, collection, query, top_k)

    logger.debug("RAG 查询 | guild=%s | 查询: %.50s | 返回 %d 条结果",
                 guild_id, query, len(memories))
    return memories


# ============================================================
# 删除单条记忆
# ============================================================

def _sync_delete_memory(collection: chromadb.Collection, doc_id: str) -> bool:
    """同步删除单条记忆（由 to_thread 调用）。"""
    existing = collection.get(ids=[doc_id])
    if not existing or not existing["ids"]:
        return False
    collection.delete(ids=[doc_id])
    return True


async def delete_memory(guild_id: int, message_id: int) -> bool:
    """
    根据 message_id 删除指定 Guild 知识库中的一条记忆。

    Returns:
        是否成功删除
    """
    collection = await _get_guild_collection(guild_id)
    doc_id = str(message_id)

    deleted = await asyncio.to_thread(_sync_delete_memory, collection, doc_id)
    if deleted:
        logger.info("记忆删除成功: guild=%s | message_id=%s", guild_id, message_id)
    return deleted


# ============================================================
# Phase 4: 文档切片批量写入
# ============================================================

def _sync_add_document_chunks(
    collection: chromadb.Collection,
    doc_id: str,
    chunks: list[str],
    base_metadata: dict,
) -> int:
    """同步批量写入文档切片（由 to_thread 调用）。"""
    ids: list[str] = []
    documents: list[str] = []
    metadatas: list[dict] = []

    for i, chunk in enumerate(chunks):
        chunk_id = f"doc:{doc_id}:chunk:{i}"

        existing = collection.get(ids=[chunk_id])
        if existing and existing["ids"]:
            continue

        ids.append(chunk_id)
        documents.append(chunk)
        metadatas.append({
            **base_metadata,
            "doc_id": doc_id,
            "chunk_index": str(i),
            "total_chunks": str(len(chunks)),
            "source_type": "document",
        })

    if not ids:
        return 0

    collection.add(
        documents=documents,
        metadatas=metadatas,
        ids=ids,
    )
    return len(ids)


async def add_document_chunks(
    guild_id: int,
    doc_id: str,
    chunks: list[str],
    base_metadata: dict,
) -> int:
    """
    将文档切片批量写入指定 Guild 的向量知识库。

    Args:
        guild_id:      Discord 服务器 ID
        doc_id:        文档唯一标识（用于后续按文档删除）
        chunks:        文本切片列表
        base_metadata: 所有切片共享的基础元数据

    Returns:
        实际写入的切片数量
    """
    collection = await _get_guild_collection(guild_id)

    written = await asyncio.to_thread(
        _sync_add_document_chunks, collection, doc_id, chunks, base_metadata
    )

    if written:
        logger.info(
            "文档切片写入成功 | guild=%s | doc_id=%s | 写入 %d / %d 片段",
            guild_id, doc_id, written, len(chunks),
        )
    else:
        logger.info("文档切片已全部存在，跳过写入: guild=%s | doc_id=%s",
                     guild_id, doc_id)

    return written


# ============================================================
# Phase 4: 按文档删除
# ============================================================

def _sync_delete_document(collection: chromadb.Collection, doc_id: str) -> int:
    """同步删除文档所有切片（由 to_thread 调用）。"""
    results = collection.get(where={"doc_id": doc_id})
    if not results or not results["ids"]:
        return 0
    collection.delete(ids=results["ids"])
    return len(results["ids"])


async def delete_document(guild_id: int, doc_id: str) -> int:
    """
    根据 doc_id 删除指定 Guild 知识库中文档的所有切片。

    Returns:
        删除的切片数量
    """
    collection = await _get_guild_collection(guild_id)

    count = await asyncio.to_thread(_sync_delete_document, collection, doc_id)
    if count:
        logger.info("文档删除成功: guild=%s | doc_id=%s | 共删除 %d 个切片",
                     guild_id, doc_id, count)
    return count
