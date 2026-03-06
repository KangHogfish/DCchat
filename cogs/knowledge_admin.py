"""
cogs/knowledge_admin.py - 知识库管理 Cog

处理：
  1. /upload  — 上传文档（TXT/MD/PDF）到知识库
  2. /docs    — 查看已上传的文档列表
  3. /forget  — 从知识库中删除指定文档

所有操作均需要写入权限（与 context_actions 使用相同的身份组校验）。
"""
import hashlib
import logging
import tempfile
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

import config
from core.document_processor import parse_file, chunk_text
from core.rag_engine import add_document_chunks, delete_document, delete_memory
from db import database as db

logger = logging.getLogger(__name__)

# 允许上传的文件格式
_ALLOWED_EXTENSIONS = {".txt", ".md", ".markdown", ".pdf"}

# 文件大小上限（默认 10 MB）
_MAX_FILE_SIZE = 10 * 1024 * 1024


def _has_write_permission(member: discord.Member) -> bool:
    """复用与 context_actions 相同的权限逻辑。"""
    if member.guild_permissions.administrator:
        return True
    if not config.MEMORY_WRITE_ROLE_IDS:
        return True
    user_role_ids = {role.id for role in member.roles}
    return bool(user_role_ids & set(config.MEMORY_WRITE_ROLE_IDS))


class KnowledgeAdminCog(commands.Cog, name="KnowledgeAdmin"):
    """知识库管理：文档上传、查看、删除。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # /upload — 上传文档到知识库
    # ------------------------------------------------------------------
    @app_commands.command(
        name="upload",
        description="上传文档到知识库（支持 TXT / Markdown / PDF）",
    )
    @app_commands.describe(file="要上传的文档文件")
    async def upload(
        self,
        interaction: discord.Interaction,
        file: discord.Attachment,
    ) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)

        # 权限校验
        if not _has_write_permission(interaction.user):
            await interaction.followup.send(
                "❌ 你没有上传文档的权限（需要特定身份组）。",
                ephemeral=True,
            )
            return

        # 校验文件格式
        ext = Path(file.filename).suffix.lower()
        if ext not in _ALLOWED_EXTENSIONS:
            await interaction.followup.send(
                f"❌ 不支持的文件格式 `{ext}`。支持：{', '.join(_ALLOWED_EXTENSIONS)}",
                ephemeral=True,
            )
            return

        # 校验文件大小
        if file.size > _MAX_FILE_SIZE:
            await interaction.followup.send(
                f"❌ 文件太大（{file.size / 1024 / 1024:.1f} MB），上限 {_MAX_FILE_SIZE / 1024 / 1024:.0f} MB。",
                ephemeral=True,
            )
            return

        try:
            # 下载到临时文件
            with tempfile.NamedTemporaryFile(
                delete=False, suffix=ext
            ) as tmp:
                tmp_path = Path(tmp.name)
                await file.save(tmp_path)

            # 解析文件
            text = await parse_file(tmp_path, file.filename)

            if not text.strip():
                await interaction.followup.send(
                    "❌ 文件内容为空，无法处理。", ephemeral=True
                )
                return

            # 文本切片
            chunks = chunk_text(
                text,
                chunk_size=config.DOC_CHUNK_SIZE,
                chunk_overlap=config.DOC_CHUNK_OVERLAP,
            )

            if not chunks:
                await interaction.followup.send(
                    "❌ 文件切片结果为空。", ephemeral=True
                )
                return

            # 生成文档 ID（基于文件名 + 内容哈希）
            content_hash = hashlib.md5(text.encode()).hexdigest()[:8]
            doc_id = f"{Path(file.filename).stem}_{content_hash}"

            # 写入 ChromaDB
            metadata = {
                "filename": file.filename,
                "uploader_name": interaction.user.display_name,
                "uploader_id": str(interaction.user.id),
                "guild_name": interaction.guild.name if interaction.guild else "私信",
                "channel_name": getattr(interaction.channel, "name", "未知"),
            }

            guild_id = interaction.guild.id if interaction.guild else 0
            written = await add_document_chunks(guild_id, doc_id, chunks, metadata)

            # 写入 SQLite 存根
            conn = await db.get_connection()
            await conn.execute(
                """
                INSERT OR IGNORE INTO documents
                    (doc_id, filename, file_size, chunk_count,
                     uploaded_by, uploader_name, guild_id, channel_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    doc_id,
                    file.filename,
                    file.size,
                    len(chunks),
                    interaction.user.id,
                    interaction.user.display_name,
                    interaction.guild.id if interaction.guild else 0,
                    interaction.channel.id,
                ),
            )
            await conn.commit()

            logger.info(
                "文档上传成功 | doc_id=%s | 文件=%s | 切片=%d | 上传者=%s",
                doc_id, file.filename, len(chunks), interaction.user.display_name,
            )

            await interaction.followup.send(
                f"✅ 文档已上传到知识库！\n"
                f"📄 **{file.filename}**\n"
                f"🔖 文档 ID: `{doc_id}`\n"
                f"📦 切片数: {len(chunks)}（写入 {written} 个新片段）\n"
                f"📏 文件大小: {file.size / 1024:.1f} KB",
                ephemeral=True,
            )

        except ValueError as e:
            await interaction.followup.send(f"❌ {e}", ephemeral=True)
        except Exception as e:
            logger.exception("文档上传失败: %s", e)
            await interaction.followup.send(
                f"❌ 上传处理失败：{type(e).__name__}", ephemeral=True
            )
        finally:
            # 清理临时文件
            if tmp_path.exists():
                tmp_path.unlink()

    # ------------------------------------------------------------------
    # /docs — 查看已上传的文档列表
    # ------------------------------------------------------------------
    @app_commands.command(
        name="docs",
        description="查看知识库中的文档列表",
    )
    async def docs(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)

        guild_id = interaction.guild.id if interaction.guild else 0
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT doc_id, filename, chunk_count, uploader_name, created_at "
            "FROM documents WHERE guild_id = ? ORDER BY created_at DESC LIMIT 20",
            (guild_id,),
        )
        rows = await cursor.fetchall()

        if not rows:
            await interaction.followup.send(
                "📚 知识库中暂无文档。使用 `/upload` 上传。",
                ephemeral=True,
            )
            return

        lines: list[str] = ["📚 **知识库文档列表**\n"]
        for row in rows:
            lines.append(
                f"• `{row[0]}` — **{row[1]}** "
                f"({row[2]} 片段, by {row[3]}, {row[4]})"
            )

        await interaction.followup.send("\n".join(lines), ephemeral=True)

    # ------------------------------------------------------------------
    # /forget — 删除指定文档
    # ------------------------------------------------------------------
    @app_commands.command(
        name="forget",
        description="从知识库中删除指定文档",
    )
    @app_commands.describe(doc_id="要删除的文档 ID（通过 /docs 查看）")
    async def forget(
        self,
        interaction: discord.Interaction,
        doc_id: str,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        # 权限校验
        if not _has_write_permission(interaction.user):
            await interaction.followup.send(
                "❌ 你没有删除文档的权限（需要特定身份组）。",
                ephemeral=True,
            )
            return

        # 从 ChromaDB 删除
        guild_id = interaction.guild.id if interaction.guild else 0
        deleted_chunks = await delete_document(guild_id, doc_id)

        # 从 SQLite 删除
        conn = await db.get_connection()
        cursor = await conn.execute(
            "DELETE FROM documents WHERE doc_id = ? AND guild_id = ?", (doc_id, guild_id)
        )
        await conn.commit()

        if deleted_chunks == 0 and cursor.rowcount == 0:
            await interaction.followup.send(
                f"❌ 未找到文档 `{doc_id}`。", ephemeral=True
            )
            return

        logger.info(
            "文档删除成功 | doc_id=%s | 操作者=%s | 切片=%d",
            doc_id, interaction.user.display_name, deleted_chunks,
        )

        await interaction.followup.send(
            f"🗑️ 已删除文档 `{doc_id}`（{deleted_chunks} 个片段已从知识库移除）。",
            ephemeral=True,
        )

    # ------------------------------------------------------------------
    # /memories — 查看 Emoji / 右键菜单保存的记忆列表
    # ------------------------------------------------------------------
    @app_commands.command(
        name="memories",
        description="查看通过 💾 或右键菜单保存的记忆列表",
    )
    async def memories(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)

        guild_id = interaction.guild.id if interaction.guild else 0
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT id, message_id, author_name, content, saved_by, created_at "
            "FROM memory_stubs WHERE guild_id = ? ORDER BY created_at DESC LIMIT 20",
            (guild_id,),
        )
        rows = await cursor.fetchall()

        if not rows:
            await interaction.followup.send(
                "🧠 知识库中暂无手动保存的记忆。给消息贴 💾 或右键 → Save to Brain 来保存。",
                ephemeral=True,
            )
            return

        lines: list[str] = ["🧠 **已保存的记忆列表**（最近 20 条）\n"]
        for row in rows:
            stub_id = row[0]
            author = row[2]
            content_preview = row[3][:60] + ("..." if len(row[3]) > 60 else "")
            created = row[5]
            lines.append(
                f"• **#{stub_id}** | `{author}`: {content_preview} ({created})"
            )

        lines.append(f"\n💡 使用 `/forget_memory <ID>` 来删除指定记忆。")
        await interaction.followup.send("\n".join(lines), ephemeral=True)

    # ------------------------------------------------------------------
    # /forget_memory — 删除单条 Emoji/右键菜单保存的记忆
    # ------------------------------------------------------------------
    @app_commands.command(
        name="forget_memory",
        description="从知识库中删除一条记忆（通过 /memories 查看 ID）",
    )
    @app_commands.describe(memory_id="要删除的记忆 ID（通过 /memories 查看）")
    async def forget_memory(
        self,
        interaction: discord.Interaction,
        memory_id: int,
    ) -> None:
        await interaction.response.defer(ephemeral=True)

        # 权限校验
        if not _has_write_permission(interaction.user):
            await interaction.followup.send(
                "❌ 你没有删除记忆的权限（需要特定身份组）。",
                ephemeral=True,
            )
            return

        # 先从 SQLite 查出 message_id
        guild_id = interaction.guild.id if interaction.guild else 0
        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT message_id FROM memory_stubs WHERE id = ? AND guild_id = ?",
            (memory_id, guild_id),
        )
        row = await cursor.fetchone()

        if not row:
            await interaction.followup.send(
                f"❌ 未找到 ID 为 `{memory_id}` 的记忆。", ephemeral=True
            )
            return

        message_id = row[0]

        # 从 ChromaDB 删除
        await delete_memory(guild_id, message_id)

        # 从 SQLite 删除
        await conn.execute(
            "DELETE FROM memory_stubs WHERE id = ? AND guild_id = ?", (memory_id, guild_id)
        )
        await conn.commit()

        logger.info(
            "记忆删除成功 | stub_id=%d | message_id=%s | 操作者=%s",
            memory_id, message_id, interaction.user.display_name,
        )

        await interaction.followup.send(
            f"🗑️ 已删除记忆 `#{memory_id}`。",
            ephemeral=True,
        )


async def setup(bot: commands.Bot) -> None:
    """Cog 注册入口。"""
    await bot.add_cog(KnowledgeAdminCog(bot))

