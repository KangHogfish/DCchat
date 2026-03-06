"""
cogs/context_actions.py - 频道记忆拾取 Cog

处理：
  1. Emoji 反应监听（💾）— 用户给消息贴上特定 Emoji 触发写入
  2. 右键上下文菜单（Apps → Save to Brain）— 手动保存消息到知识库
  3. 基于身份组 (Role) 的写入权限校验

写入时执行"双路存储"：
  - ChromaDB 向量化（RAG 语义检索）
  - SQLite 存根落库（管理追溯）
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

import config
from core.rag_engine import add_memory
from db import database as db

logger = logging.getLogger(__name__)


async def has_write_permission(member: discord.Member) -> bool:
    """
    校验用户是否拥有写入 RAG 知识库的权限（按服务器隔离）。

    规则：
      - 服务器管理员 (Administrator) 始终拥有权限
      - 如果该服务器的 guild_write_roles 表中没有任何记录 → 不限制，所有人可写入
      - 否则，用户必须拥有表中至少一个身份组
    """
    # 管理员始终允许
    if member.guild_permissions.administrator:
        return True

    guild_id = member.guild.id

    # 从数据库查询当前服务器的授权身份组
    conn = await db.get_connection()
    cursor = await conn.execute(
        "SELECT role_id FROM guild_write_roles WHERE guild_id = ?",
        (guild_id,),
    )
    rows = await cursor.fetchall()

    # 未配置任何身份组 → 所有人允许
    if not rows:
        return True

    # 检查用户是否拥有至少一个授权身份组
    allowed_role_ids = {row[0] for row in rows}
    user_role_ids = {role.id for role in member.roles}
    return bool(user_role_ids & allowed_role_ids)


async def _save_message_to_brain(
    message: discord.Message,
    saved_by: discord.Member,
) -> tuple[bool, str]:
    """
    将一条 Discord 消息执行双路存储（ChromaDB + SQLite）。

    Args:
        message:  要保存的目标消息
        saved_by: 执行保存操作的用户

    Returns:
        (是否成功, 提示信息)
    """
    content = message.content.strip()
    if not content:
        return False, "消息内容为空，无法保存。"

    # --- 元数据 ---
    metadata = {
        "author_name": message.author.display_name,
        "author_id": str(message.author.id),
        "channel_name": getattr(message.channel, "name", "未知频道"),
        "channel_id": str(message.channel.id),
        "guild_name": message.guild.name if message.guild else "私信",
        "guild_id": str(message.guild.id) if message.guild else "0",
        "saved_by": str(saved_by.id),
        "saved_by_name": saved_by.display_name,
    }

    guild_id = message.guild.id if message.guild else 0

    try:
        # 1. 写入 ChromaDB 向量库（按 Guild 隔离）
        await add_memory(
            guild_id=guild_id,
            message_id=message.id,
            content=content,
            metadata=metadata,
        )

        # 2. 写入 SQLite 存根
        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT OR IGNORE INTO memory_stubs
                (message_id, guild_id, channel_id, author_id, author_name, content, saved_by)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                message.id,
                message.guild.id if message.guild else 0,
                message.channel.id,
                message.author.id,
                message.author.display_name,
                content,
                saved_by.id,
            ),
        )
        await conn.commit()

        logger.info(
            "双路存储成功 | message_id=%s | 保存者: %s | 内容: %.50s",
            message.id, saved_by.display_name, content,
        )
        return True, "记忆已保存到知识库 🧠"

    except Exception as e:
        logger.exception("保存记忆失败: %s", e)
        return False, f"保存失败：{type(e).__name__}"


class ContextActionsCog(commands.Cog, name="ContextActions"):
    """频道记忆拾取：Emoji 反应 + 右键菜单 + 权限校验。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

        # 注册右键上下文菜单（消息级别的 Apps 菜单）
        self.save_to_brain_menu = app_commands.ContextMenu(
            name="Save to Brain",
            callback=self._context_menu_save,
        )
        self.bot.tree.add_command(self.save_to_brain_menu)

    async def cog_unload(self) -> None:
        """Cog 卸载时移除右键菜单。"""
        self.bot.tree.remove_command(
            self.save_to_brain_menu.name, type=self.save_to_brain_menu.type
        )

    # ------------------------------------------------------------------
    # 1. Emoji 反应监听（💾）
    # ------------------------------------------------------------------
    @commands.Cog.listener()
    async def on_raw_reaction_add(
        self, payload: discord.RawReactionActionEvent
    ) -> None:
        """当用户给消息添加特定 Emoji 反应时，触发写入知识库。"""
        # 忽略 Bot 自己的反应
        if payload.user_id == self.bot.user.id:
            return

        # 检查是否是目标 Emoji
        if str(payload.emoji) != config.RAG_SAVE_EMOJI:
            return

        # 获取完整的 Guild、Channel、Message、Member 对象
        guild = self.bot.get_guild(payload.guild_id)
        if not guild:
            return

        channel = guild.get_channel(payload.channel_id)
        if not channel:
            return

        try:
            member = guild.get_member(payload.user_id) or await guild.fetch_member(
                payload.user_id
            )
            message = await channel.fetch_message(payload.message_id)
        except discord.NotFound:
            return
        except discord.Forbidden:
            logger.warning("无权限获取消息或成员信息")
            return

        # 权限校验
        if not await has_write_permission(member):
            logger.info(
                "权限拒绝 | 用户: %s | 无写入知识库的身份组",
                member.display_name,
            )
            # 静默忽略，不给反馈（避免打扰非授权用户）
            return

        # 执行双路存储
        success, hint = await _save_message_to_brain(message, saved_by=member)

        # 反馈：添加 ✅ 或 ❌ 反应
        try:
            await message.add_reaction("✅" if success else "❌")
        except discord.Forbidden:
            pass

    # ------------------------------------------------------------------
    # 2. 右键上下文菜单（Apps → Save to Brain）
    # ------------------------------------------------------------------
    async def _context_menu_save(
        self, interaction: discord.Interaction, message: discord.Message
    ) -> None:
        """通过右键菜单保存消息到知识库。"""
        await interaction.response.defer(ephemeral=True)

        # 权限校验
        if not await has_write_permission(interaction.user):
            await interaction.followup.send(
                "❌ 你没有写入知识库的权限（需要特定身份组）。",
                ephemeral=True,
            )
            return

        success, hint = await _save_message_to_brain(
            message, saved_by=interaction.user
        )

        emoji = "✅" if success else "❌"
        await interaction.followup.send(f"{emoji} {hint}", ephemeral=True)

        # 成功时也在原消息上添加 ✅
        if success:
            try:
                await message.add_reaction("✅")
            except discord.Forbidden:
                pass


async def setup(bot: commands.Bot) -> None:
    """Cog 注册入口。"""
    await bot.add_cog(ContextActionsCog(bot))
