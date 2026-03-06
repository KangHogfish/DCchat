"""
db/models.py - 数据表结构定义

以纯 SQL 字符串的形式定义所有表结构。
Phase 2：基础表（bot_config）
Phase 3+：记忆存根表、权限表等将在此扩展。
"""

# ============================================================
# 建表语句集合（按顺序执行）
# ============================================================

SCHEMA_STATEMENTS: list[str] = [
    # --- Bot 配置 / 元数据表 ---
    # 用于保存运行时的 KV 配置（如 schema 版本号）
    """
    CREATE TABLE IF NOT EXISTS bot_meta (
        key   TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,

    # --- 频道配置表 ---
    # Phase 5 完善，Phase 2 先建好表骨架
    """
    CREATE TABLE IF NOT EXISTS channel_config (
        channel_id       INTEGER PRIMARY KEY,
        guild_id         INTEGER NOT NULL,
        is_allowed       INTEGER NOT NULL DEFAULT 1,
        cooldown_seconds REAL    NOT NULL DEFAULT -1,
        created_at       TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    """,

    # --- 记忆存根表 (Phase 3 启用) ---
    # 每条被用户手动保存的频道消息的结构化存根
    """
    CREATE TABLE IF NOT EXISTS memory_stubs (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        message_id     INTEGER NOT NULL UNIQUE,
        guild_id       INTEGER NOT NULL,
        channel_id     INTEGER NOT NULL,
        author_id      INTEGER NOT NULL,
        author_name    TEXT    NOT NULL,
        content        TEXT    NOT NULL,
        saved_by       INTEGER NOT NULL,
        created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    """,

    # --- 文档存根表 (Phase 4 启用) ---
    # 追踪每份上传到知识库的文档文件
    """
    CREATE TABLE IF NOT EXISTS documents (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        doc_id         TEXT    NOT NULL UNIQUE,
        filename       TEXT    NOT NULL,
        file_size      INTEGER NOT NULL DEFAULT 0,
        chunk_count    INTEGER NOT NULL DEFAULT 0,
        uploaded_by    INTEGER NOT NULL,
        uploader_name  TEXT    NOT NULL,
        guild_id       INTEGER NOT NULL,
        channel_id     INTEGER NOT NULL,
        created_at     TEXT    NOT NULL DEFAULT (datetime('now'))
    );
    """,

    # --- 知识库写入权限表 (Per-Guild) ---
    # 记录每个服务器允许写入知识库的身份组
    # 空表 = 该服务器不限制，所有人可写入
    """
    CREATE TABLE IF NOT EXISTS guild_write_roles (
        guild_id  INTEGER NOT NULL,
        role_id   INTEGER NOT NULL,
        PRIMARY KEY (guild_id, role_id)
    );
    """,

    # 初始化 schema 版本
    """
    INSERT OR IGNORE INTO bot_meta (key, value) VALUES ('schema_version', '4');
    """,
]

# ============================================================
# 迁移语句（对已存在的旧表进行安全升级）
# 每条语句允许失败（如列已存在则跳过）
# ============================================================
MIGRATION_STATEMENTS: list[str] = [
    # v3: 为 channel_config 添加 cooldown_seconds 列
    "ALTER TABLE channel_config ADD COLUMN cooldown_seconds REAL NOT NULL DEFAULT -1;",
]
