"""
core/rag_engine.py - ChromaDB 向量知识库引擎

负责：
  - 初始化并管理本地 ChromaDB 持久化实例
  - 提供"写入记忆"接口（文本 → 向量化 → 存入）
  - 提供"检索记忆"接口（查询语句 → 语义相似度搜索 → 返回相关片段）
  - 提供"删除记忆"接口（按 message_id 精确删除）
"""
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


def _get_collection() -> chromadb.Collection:
    """获取或初始化 ChromaDB 集合（延迟加载）。"""
    global _client, _collection

    if _collection is not None:
        return _collection

    # 确保存储目录存在
    _CHROMA_PATH.mkdir(parents=True, exist_ok=True)

    logger.info("初始化 ChromaDB | 路径: %s | Embedding: %s",
                _CHROMA_PATH, config.RAG_EMBEDDING_MODEL)

    _client = chromadb.PersistentClient(path=str(_CHROMA_PATH))

    # 获取或创建集合（ChromaDB 内置 all-MiniLM-L6-v2 作为默认 Embedding）
    _collection = _client.get_or_create_collection(
        name=_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},  # 使用余弦相似度
    )

    logger.info("ChromaDB 集合就绪: %s（已有 %d 条记录）",
                _COLLECTION_NAME, _collection.count())

    return _collection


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
    collection = _get_collection()
    doc_id = str(message_id)

    # 检查是否已存在（避免重复写入）
    existing = collection.get(ids=[doc_id])
    if existing and existing["ids"]:
        logger.info("记忆已存在，跳过写入: message_id=%s", message_id)
        return

    collection.add(
        documents=[content],
        metadatas=[metadata],
        ids=[doc_id],
    )

    logger.info("记忆写入成功 | message_id=%s | 长度=%d 字符", message_id, len(content))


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

    collection = _get_collection()

    # 集合为空时直接返回
    if collection.count() == 0:
        return []

    results = collection.query(
        query_texts=[query],
        n_results=min(top_k, collection.count()),
    )

    memories: list[dict] = []
    if results and results["documents"]:
        for i, doc in enumerate(results["documents"][0]):
            memories.append({
                "content": doc,
                "metadata": results["metadatas"][0][i] if results["metadatas"] else {},
                "distance": results["distances"][0][i] if results["distances"] else 0,
            })

    logger.debug("RAG 查询 | 查询: %.50s | 返回 %d 条结果", query, len(memories))
    return memories


async def delete_memory(message_id: int) -> bool:
    """
    根据 message_id 删除知识库中的一条记忆。

    Returns:
        是否成功删除
    """
    collection = _get_collection()
    doc_id = str(message_id)

    existing = collection.get(ids=[doc_id])
    if not existing or not existing["ids"]:
        return False

    collection.delete(ids=[doc_id])
    logger.info("记忆删除成功: message_id=%s", message_id)
    return True
