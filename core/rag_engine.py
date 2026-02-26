"""
core/rag_engine.py - ChromaDB 向量知识库引擎

负责：
  - 初始化并管理本地 ChromaDB 持久化实例
  - 提供"写入记忆"接口（文本 → 向量化 → 存入）
  - 提供"检索记忆"接口（查询语句 → 语义相似度搜索 → 返回相关片段）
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

# 全局 ChromaDB 客户端和集合
_client: chromadb.ClientAPI | None = None
_collection: chromadb.Collection | None = None

# 集合名称
_COLLECTION_NAME = "channel_memories"


def _init_collection() -> chromadb.Collection:
    """同步初始化 ChromaDB 集合（由 to_thread 调用）。"""
    global _client, _collection

    _CHROMA_PATH.mkdir(parents=True, exist_ok=True)

    logger.info("初始化 ChromaDB | 路径: %s | Embedding: %s",
                _CHROMA_PATH, config.RAG_EMBEDDING_MODEL)

    _client = chromadb.PersistentClient(path=str(_CHROMA_PATH))

    _collection = _client.get_or_create_collection(
        name=_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    logger.info("ChromaDB 集合就绪: %s（已有 %d 条记录）",
                _COLLECTION_NAME, _collection.count())

    return _collection


async def _get_collection() -> chromadb.Collection:
    """获取或异步初始化 ChromaDB 集合（延迟加载）。"""
    if _collection is not None:
        return _collection
    return await asyncio.to_thread(_init_collection)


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
    message_id: int,
    content: str,
    metadata: dict,
) -> None:
    """
    将一条消息写入向量知识库。

    Args:
        message_id: Discord 消息 ID（作为唯一标识）
        content:    消息文本内容
        metadata:   附加元数据（author_name, channel_name, guild_name, saved_by 等）
    """
    collection = await _get_collection()
    doc_id = str(message_id)

    added = await asyncio.to_thread(
        _sync_add_memory, collection, doc_id, content, metadata
    )

    if added:
        logger.info("记忆写入成功 | message_id=%s | 长度=%d 字符", message_id, len(content))
    else:
        logger.info("记忆已存在，跳过写入: message_id=%s", message_id)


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


async def query_memories(query: str, top_k: int | None = None) -> list[dict]:
    """
    根据查询语句进行语义相似度搜索。

    Args:
        query: 用户的提问文本
        top_k: 返回的最大结果数（默认从 config 读取）

    Returns:
        按相似度排序的结果列表，每个元素包含 content、metadata、distance
    """
    if top_k is None:
        top_k = config.RAG_TOP_K

    collection = await _get_collection()
    memories = await asyncio.to_thread(_sync_query, collection, query, top_k)

    logger.debug("RAG 查询 | 查询: %.50s | 返回 %d 条结果", query, len(memories))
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


async def delete_memory(message_id: int) -> bool:
    """
    根据 message_id 删除知识库中的一条记忆。

    Returns:
        是否成功删除
    """
    collection = await _get_collection()
    doc_id = str(message_id)

    deleted = await asyncio.to_thread(_sync_delete_memory, collection, doc_id)
    if deleted:
        logger.info("记忆删除成功: message_id=%s", message_id)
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
    doc_id: str,
    chunks: list[str],
    base_metadata: dict,
) -> int:
    """
    将文档切片批量写入向量知识库。

    Args:
        doc_id:        文档唯一标识（用于后续按文档删除）
        chunks:        文本切片列表
        base_metadata: 所有切片共享的基础元数据

    Returns:
        实际写入的切片数量
    """
    collection = await _get_collection()

    written = await asyncio.to_thread(
        _sync_add_document_chunks, collection, doc_id, chunks, base_metadata
    )

    if written:
        logger.info(
            "文档切片写入成功 | doc_id=%s | 写入 %d / %d 片段",
            doc_id, written, len(chunks),
        )
    else:
        logger.info("文档切片已全部存在，跳过写入: doc_id=%s", doc_id)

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


async def delete_document(doc_id: str) -> int:
    """
    根据 doc_id 删除文档的所有切片。

    Returns:
        删除的切片数量
    """
    collection = await _get_collection()

    count = await asyncio.to_thread(_sync_delete_document, collection, doc_id)
    if count:
        logger.info("文档删除成功: doc_id=%s | 共删除 %d 个切片", doc_id, count)
    return count
