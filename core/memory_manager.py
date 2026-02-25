"""
core/memory_manager.py - 短时聊天历史管理器

负责从 Discord 频道回溯最近 N 条消息，将其格式化为
LLM 可理解的 conversation_history（OpenAI messages 格式），
使 Bot 在被 @提及 时拥有"频道上下文感知"能力。
"""
import logging
from datetime import datetime, timezone

import discord

import config

logger = logging.getLogger(__name__)


async def fetch_conversation_history(
    message: discord.Message,
    bot_user: discord.User,
    limit: int | None = None,
) -> list[dict]:
    """
    从触发消息所在频道向上回溯，收集最近的聊天记录，
    转换为 OpenAI messages 格式的 list[dict]。

    策略：
      - 从触发消息的上一条开始，回溯最多 limit 条消息
      - Bot 自身的消息映射为 role="assistant"
      - 其他所有人的消息映射为 role="user"，并在内容前标注发言者
      - 跳过系统消息、空消息和纯 embed/附件消息

    Args:
        message:  触发 @Bot 的那条消息（不包含在历史中）
        bot_user: Bot 自身的 User 对象，用于区分角色
        limit:    回溯的最大消息数，默认从 config 读取

    Returns:
        按时间正序排列的 messages 列表，可直接传给 LLM
    """
    if limit is None:
        limit = config.CONTEXT_HISTORY_LIMIT

    history: list[dict] = []

    try:
        # before=message 表示只获取此消息之前的内容
        async for msg in message.channel.history(
            limit=limit,
            before=message,
            oldest_first=False,  # 从最新往最旧取
        ):
            # 跳过系统消息（入群、置顶等）
            if msg.type not in (
                discord.MessageType.default,
                discord.MessageType.reply,
            ):
                continue

            # 提取文本内容
            content = msg.content.strip()

            # 如果消息纯靠附件/embed 没有文字，生成简短描述
            if not content:
                if msg.attachments:
                    filenames = ", ".join(a.filename for a in msg.attachments)
                    content = f"[上传了文件: {filenames}]"
                elif msg.embeds:
                    content = "[发送了一条嵌入内容]"
                else:
                    continue  # 完全空的消息跳过

            # 区分角色
            if msg.author.id == bot_user.id:
                history.append({"role": "assistant", "content": content})
            else:
                # 为非 Bot 消息标注发言者，让 LLM 区分群聊中的不同人
                labeled = f"[{msg.author.display_name}] {content}"
                history.append({"role": "user", "content": labeled})

    except discord.Forbidden:
        logger.warning(
            "无权限读取频道历史: #%s",
            getattr(message.channel, "name", "unknown"),
        )
    except discord.HTTPException as e:
        logger.error("获取频道历史失败: %s", e)

    # 回溯是从新到旧的，要翻转为时间正序（旧 → 新）
    history.reverse()

    logger.debug(
        "回溯上下文 | 频道: #%s | 获取 %d 条历史消息",
        getattr(message.channel, "name", "unknown"),
        len(history),
    )

    return history
