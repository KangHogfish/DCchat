"""
cogs/channel_admin.py - 频道响应控制 Cog

处理：
  1. /channel allow  — 允许 Bot 在当前频道回复
  2. /channel deny   — 禁止 Bot 在当前频道回复
  3. /channel list   — 查看频道配置列表
  4. /channel reset  — 重置当前频道为默认行为

默认行为由 config.yaml 中的 channel_mode 决定：
  - "blacklist" (默认): Bot 在所有频道都响应，除非某频道被 /channel deny
  - "whitelist": Bot 只在被 /channel allow 的频道响应

仅管理员可执行这些命令。
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from db import database as db
import config

logger = logging.getLogger(__name__)


async def is_channel_allowed(channel_id: int, guild_id: int) -> tuple[bool, float]:
    """
    检查 Bot 是否被允许在指定频道响应，并返回该频道的冷却配置。

    Returns:
        (is_allowed, cooldown_seconds)
        - is_allowed: 是否允许响应
        - cooldown_seconds: 该频道的自定义冷却（-1 表示使用全局默认值）
    """
    conn = await db.get_connection()
    cursor = await conn.execute(
        "SELECT is_allowed, cooldown_seconds FROM channel_config WHERE channel_id = ?",
        (channel_id,),
    )
    row = await cursor.fetchone()

    mode = config.CHANNEL_MODE

    if row is None:
        return (mode == "blacklist", -1.0)

    return (bool(row[0]), float(row[1]))


class ChannelAdminCog(commands.Cog, name="ChannelAdmin"):
    """频道响应控制：allow / deny / list / reset。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # 权限检查：仅管理员
    @staticmethod
    def _is_admin(interaction: discord.Interaction) -> bool:
        return interaction.user.guild_permissions.administrator

    # ------------------------------------------------------------------
    # /channel allow
    # ------------------------------------------------------------------
    @app_commands.command(
        name="channel_allow",
        description="允许 Bot 在当前频道响应",
    )
    async def channel_allow(self, interaction: discord.Interaction) -> None:
        if not self._is_admin(interaction):
            await interaction.response.send_message(
                "❌ 仅管理员可执行此操作。", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT INTO channel_config (channel_id, guild_id, is_allowed)
            VALUES (?, ?, 1)
            ON CONFLICT(channel_id) DO UPDATE SET is_allowed = 1
            """,
            (interaction.channel.id, interaction.guild.id),
        )
        await conn.commit()

        channel_name = getattr(interaction.channel, "name", "当前频道")
        logger.info("频道开启 | #%s | 操作者: %s", channel_name, interaction.user.display_name)
        await interaction.followup.send(
            f"✅ Bot 已在 **#{channel_name}** 开启响应。", ephemeral=True
        )

    # ------------------------------------------------------------------
    # /channel deny
    # ------------------------------------------------------------------
    @app_commands.command(
        name="channel_deny",
        description="禁止 Bot 在当前频道响应",
    )
    async def channel_deny(self, interaction: discord.Interaction) -> None:
        if not self._is_admin(interaction):
            await interaction.response.send_message(
                "❌ 仅管理员可执行此操作。", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT INTO channel_config (channel_id, guild_id, is_allowed)
            VALUES (?, ?, 0)
            ON CONFLICT(channel_id) DO UPDATE SET is_allowed = 0
            """,
            (interaction.channel.id, interaction.guild.id),
        )
        await conn.commit()

        channel_name = getattr(interaction.channel, "name", "当前频道")
        logger.info("频道关闭 | #%s | 操作者: %s", channel_name, interaction.user.display_name)
        await interaction.followup.send(
            f"🔇 Bot 已在 **#{channel_name}** 关闭响应。", ephemeral=True
        )

    # ------------------------------------------------------------------
    # /channel list
    # ------------------------------------------------------------------
    @app_commands.command(
        name="channel_list",
        description="查看当前服务器的频道响应配置",
    )
    async def channel_list(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)

        conn = await db.get_connection()
        cursor = await conn.execute(
            "SELECT channel_id, is_allowed, cooldown_seconds FROM channel_config WHERE guild_id = ?",
            (interaction.guild.id,),
        )
        rows = await cursor.fetchall()

        mode = config.CHANNEL_MODE
        default_cd = config.USER_COOLDOWN_SECONDS
        lines: list[str] = [
            f"📋 **频道响应配置** (模式: `{mode}` | 全局冷却: `{default_cd}s`)\n",
            f"默认行为: {'✅ 全部频道可响应' if mode == 'blacklist' else '🔇 全部频道静默'}\n",
        ]

        if not rows:
            lines.append("（暂无自定义配置）")
        else:
            for row in rows:
                ch_id = row[0]
                allowed = bool(row[1])
                cd = float(row[2])
                status = "✅ 允许" if allowed else "🔇 静默"
                cd_text = f" | 冷却: `{cd}s`" if cd >= 0 else ""
                lines.append(f"• <#{ch_id}> → {status}{cd_text}")

        await interaction.followup.send("\n".join(lines), ephemeral=True)

    # ------------------------------------------------------------------
    # /channel reset
    # ------------------------------------------------------------------
    @app_commands.command(
        name="channel_reset",
        description="重置当前频道为默认响应行为",
    )
    async def channel_reset(self, interaction: discord.Interaction) -> None:
        if not self._is_admin(interaction):
            await interaction.response.send_message(
                "❌ 仅管理员可执行此操作。", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        conn = await db.get_connection()
        await conn.execute(
            "DELETE FROM channel_config WHERE channel_id = ?",
            (interaction.channel.id,),
        )
        await conn.commit()

        channel_name = getattr(interaction.channel, "name", "当前频道")
        logger.info("频道重置 | #%s | 操作者: %s", channel_name, interaction.user.display_name)
        await interaction.followup.send(
            f"🔄 **#{channel_name}** 已恢复默认响应行为。", ephemeral=True
        )

    # ------------------------------------------------------------------
    # /channel_cooldown — 设置当前频道的用户冷却时间
    # ------------------------------------------------------------------
    @app_commands.command(
        name="channel_cooldown",
        description="设置当前频道的用户冷却时间（覆盖全局默认值）",
    )
    @app_commands.describe(
        seconds="冷却秒数（0 = 不限制，-1 = 恢复全局默认）"
    )
    async def channel_cooldown(
        self,
        interaction: discord.Interaction,
        seconds: float,
    ) -> None:
        if not self._is_admin(interaction):
            await interaction.response.send_message(
                "❌ 仅管理员可执行此操作。", ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        conn = await db.get_connection()
        await conn.execute(
            """
            INSERT INTO channel_config (channel_id, guild_id, is_allowed, cooldown_seconds)
            VALUES (?, ?, 1, ?)
            ON CONFLICT(channel_id) DO UPDATE SET cooldown_seconds = ?
            """,
            (interaction.channel.id, interaction.guild.id, seconds, seconds),
        )
        await conn.commit()

        channel_name = getattr(interaction.channel, "name", "当前频道")

        if seconds < 0:
            hint = f"🔄 **#{channel_name}** 冷却已恢复全局默认值 (`{config.USER_COOLDOWN_SECONDS}s`)。"
        elif seconds == 0:
            hint = f"⚡ **#{channel_name}** 冷却已关闭（不限制）。"
        else:
            hint = f"⏱️ **#{channel_name}** 冷却已设为 `{seconds}` 秒。"

        logger.info(
            "频道冷却设置 | #%s | %ss | 操作者: %s",
            channel_name, seconds, interaction.user.display_name,
        )
        await interaction.followup.send(hint, ephemeral=True)


async def setup(bot: commands.Bot) -> None:
    """Cog 注册入口。"""
    await bot.add_cog(ChannelAdminCog(bot))
