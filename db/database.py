"""
db/database.py - SQLite 异步数据库连接管理

负责：
  - 初始化数据库文件和表结构
  - 提供全局共享的异步连接
  - 提供关闭连接的清理方法
"""
import logging
from pathlib import Path

import aiosqlite

from db.models import SCHEMA_STATEMENTS, MIGRATION_STATEMENTS

logger = logging.getLogger(__name__)

# 数据库文件路径：项目根目录下 data/bot_storage.db
_DB_PATH = Path(__file__).parent.parent / "data" / "bot_storage.db"

# 全局连接实例（进程内复用）
_connection: aiosqlite.Connection | None = None


async def get_connection() -> aiosqlite.Connection:
    """
    获取全局复用的数据库连接。
    首次调用时自动创建 data/ 目录、数据库文件并初始化表结构。
    """
    global _connection

    if _connection is not None:
        return _connection

    # 确保 data/ 目录存在
    _DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    logger.info("连接 SQLite 数据库: %s", _DB_PATH)
    _connection = await aiosqlite.connect(str(_DB_PATH))
    _connection.row_factory = aiosqlite.Row  # 返回 dict-like 行

    # 启用 WAL 模式，提升并发读性能
    await _connection.execute("PRAGMA journal_mode=WAL;")

    # 执行建表语句
    for stmt in SCHEMA_STATEMENTS:
        await _connection.execute(stmt)

    # 执行迁移语句（允许失败，如列已存在则跳过）
    for stmt in MIGRATION_STATEMENTS:
        try:
            await _connection.execute(stmt)
        except Exception:
            pass  # 列已存在等情况，静默跳过

    await _connection.commit()

    logger.info("SQLite 数据库初始化完毕 (schema v%s)", await _get_schema_version())
    return _connection


async def close() -> None:
    """关闭数据库连接（Bot 关闭时调用）。"""
    global _connection
    if _connection is not None:
        await _connection.close()
        _connection = None
        logger.info("SQLite 数据库连接已关闭")


async def _get_schema_version() -> str:
    """读取当前 schema 版本号。"""
    if _connection is None:
        return "unknown"
    cursor = await _connection.execute(
        "SELECT value FROM bot_meta WHERE key = 'schema_version'"
    )
    row = await cursor.fetchone()
    return row[0] if row else "unknown"
