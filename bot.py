"""
bot.py - Discord Bot 主控入口与事件路由

职责：
  - 初始化 Bot 实例并配置 Intents
  - 加载所有 Cog 模块
  - 同步 Slash Commands（应用命令）
  - 启动并维持 Discord 连接
"""
import asyncio
import logging

import discord
from discord.ext import commands

import config
from db import database as db

logger = logging.getLogger(__name__)

# ============================================================
# 配置 Intents（权限意图）
# 需在 Discord Developer Portal > Bot > Privileged Gateway Intents 中开启：
#   - MESSAGE CONTENT INTENT（必需，用于读取消息内容）
#   - SERVER MEMBERS INTENT（可选，用于获取成员信息）
# ============================================================
intents = discord.Intents.default()
intents.message_content = True   # 读取消息内容（Privileged Intent）
intents.members = True            # 获取服务器成员信息（Privileged Intent，可选）
intents.reactions = True          # 监听 Emoji 反应（Phase 3: 💾 保存到知识库）


# ============================================================
# Bot 实例
# ============================================================
bot = commands.Bot(
    command_prefix="!",          # 前缀命令保留（Phase 1 暂不使用，以斜杠命令为主）
    intents=intents,
    help_command=None,           # 禁用默认 help 命令，避免混乱
    description="Discord LLM Bot - 基于 LiteLLM 的智能群组助手",
)


# ============================================================
# Bot 事件
# ============================================================
@bot.event
async def on_ready() -> None:
    """Bot 成功连接到 Discord 后触发。"""
    logger.info("=" * 50)
    logger.info("Bot 已上线！登录账号: %s (ID: %s)", bot.user, bot.user.id)
    logger.info("已加入 %d 个服务器", len(bot.guilds))
    logger.info("使用模型: %s", config.LLM_MODEL)
    logger.info("上下文回溯: %d 条消息", config.CONTEXT_HISTORY_LIMIT)
    logger.info("=" * 50)

    # 同步斜杠命令到 Discord（全局同步，最长生效延迟 1 小时）
    # 开发阶段可以在 sync_commands 中传入 guild 对象实现即时同步
    try:
        synced = await bot.tree.sync()
        logger.info("已同步 %d 个斜杠命令", len(synced))
    except Exception as e:
        logger.error("同步斜杠命令失败: %s", e)

    await bot.change_presence(
        activity=discord.Activity(
            type=discord.ActivityType.listening,
            name="@ 我来聊天 💬",
        )
    )


@bot.event
async def on_guild_join(guild: discord.Guild) -> None:
    """Bot 被邀请加入新服务器时记录日志。"""
    logger.info("加入新服务器: %s (ID: %s)", guild.name, guild.id)


@bot.event
async def on_command_error(ctx: commands.Context, error: commands.CommandError) -> None:
    """前缀命令错误处理（Phase 1 基本兜底）。"""
    if isinstance(error, commands.CommandNotFound):
        return  # 静默忽略未知前缀命令
    logger.error("命令错误: %s", error)


# ============================================================
# Cog 加载逻辑
# ============================================================
COGS_TO_LOAD = [
    "cogs.chat",              # 核心对话 Cog（Phase 1）
    "cogs.context_actions",   # 频道记忆拾取：Emoji + 右键菜单（Phase 3）
    "cogs.knowledge_admin",   # 知识库管理：文档上传/查看/删除（Phase 4）
    "cogs.channel_admin",     # 频道响应控制：allow/deny/list（Phase 5）
]


async def load_cogs() -> None:
    """异步加载所有 Cog 模块。"""
    for cog in COGS_TO_LOAD:
        try:
            await bot.load_extension(cog)
            logger.info("Cog 加载成功: %s", cog)
        except Exception as e:
            logger.error("Cog 加载失败: %s | 错误: %s", cog, e)
            raise  # Phase 1 严格模式：核心 Cog 加载失败则直接终止


# ============================================================
# 主入口
# ============================================================
async def main() -> None:
    async with bot:
        # Phase 2: 初始化 SQLite 数据库
        await db.get_connection()

        await load_cogs()

        try:
            await bot.start(config.DISCORD_TOKEN)
        finally:
            # 确保退出时关闭数据库连接
            await db.close()


if __name__ == "__main__":
    asyncio.run(main())

