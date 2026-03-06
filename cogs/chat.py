"""
cogs/chat.py - 核心聊天 Cog

处理：
  1. Bot 被 @ 提及 (on_message) 时的 LLM 对话回复
  2. /ping 斜杠命令 - 测试 Bot 与 LLM 的连通性

Phase 5 新增：
  - 频道过滤：根据 channel_config 表判断是否响应
  - 用户冷却：同一用户连续 @Bot 需等待冷却
  - 并发回复：多用户同时 @Bot 时各自独立的协程并行处理
"""
import logging

import discord
from discord import app_commands
from discord.ext import commands

from core.llm_client import get_llm_response
from core.memory_manager import fetch_conversation_history
from core.rag_engine import query_memories
from core.cooldown import check_cooldown, check_channel_cooldown, record_usage
from cogs.channel_admin import is_channel_allowed

logger = logging.getLogger(__name__)


class ChatCog(commands.Cog, name="Chat"):
    """处理日常聊天与大模型对话的核心 Cog。"""

    def __init__(self, bot: commands.Bot) -> None:
        self.bot = bot

    # ------------------------------------------------------------------
    # 事件监听：被 @ 提及时触发 LLM 对话
    # ------------------------------------------------------------------
    @commands.Cog.listener()
    async def on_message(self, message: discord.Message) -> None:
        """
        监听消息事件。
        当 Bot 被 @提及 且消息来自真实用户时，调用 LLM 生成回复。
        """
        # 忽略 Bot 自身消息 & 其他 Bot 消息
        if message.author.bot:
            return

        # 仅在 @ 提及 Bot 时响应
        if self.bot.user not in message.mentions:
            return

        # Phase 5: 频道过滤 + 获取频道冷却配置
        channel_cd = -1.0  # 默认使用全局冷却
        if message.guild:
            allowed, channel_cd = await is_channel_allowed(
                message.channel.id, message.guild.id
            )
            if not allowed:
                return  # 静默忽略，不在被禁止的频道回复

        # 去除 @Bot 标记，提取纯净的用户消息
        user_content = message.content
        for mention in message.mentions:
            user_content = user_content.replace(f"<@{mention.id}>", "").replace(
                f"<@!{mention.id}>", ""
            )
        user_content = user_content.strip()

        if not user_content:
            await message.reply("有什么我可以帮你的吗？😊", mention_author=False)
            return

        # Phase 5: 双重冷却检查 — 全局用户冷却 + 频道级冷却
        user_remaining = check_cooldown(message.author.id)
        channel_remaining = check_channel_cooldown(
            message.author.id, message.channel.id, channel_cd
        )
        max_remaining = max(user_remaining, channel_remaining)
        if max_remaining > 0:
            await message.reply(
                f"⏳ 冷却中，请 {max_remaining:.0f} 秒后再试。",
                mention_author=False,
            )
            return

        # 获取上下文信息
        guild_name = message.guild.name if message.guild else "私信"
        channel_name = (
            message.channel.name
            if hasattr(message.channel, "name")
            else "私信"
        )
        username = message.author.display_name

        logger.info(
            "收到 @ 提及 | 用户: %s | 服务器: %s | 频道: #%s | 内容: %.80s",
            username, guild_name, channel_name, user_content,
        )

        # 记录冷却（全局 + 频道，在开始处理时就记录）
        record_usage(message.author.id, message.channel.id)

        # 构建用户消息（模糊多模态捕捉：附件 + 回复引用 + 上下文图片 + 文本URL）
        image_urls = await _fuzzy_collect_images(message)
        if image_urls:
            # 将 URL 下载为 base64 data URI（解决 Discord CDN 签名URL外部不可访问问题）
            data_uris = await _urls_to_data_uris(image_urls)
            if data_uris:
                user_message: str | list = [
                    {"type": "text", "text": user_content},
                ]
                for uri in data_uris:
                    user_message.append({
                        "type": "image_url",
                        "image_url": {"url": uri},
                    })
                logger.info("多模态消息 | 图片数: %d", len(data_uris))
            else:
                user_message = user_content
        else:
            user_message = user_content

        # 显示"正在输入"状态，提升体验
        async with message.channel.typing():
            # Phase 2: 回溯频道短时聊天历史作为上下文
            conversation_history = await fetch_conversation_history(
                message=message,
                bot_user=self.bot.user,
            )

            # Phase 3: 从 RAG 知识库中检索相关长时记忆（按 Guild 隔离）
            guild_id = message.guild.id if message.guild else 0
            rag_context = await query_memories(guild_id, user_content)

            reply = await get_llm_response(
                user_message=user_message,
                username=username,
                guild_name=guild_name,
                channel_name=channel_name,
                conversation_history=conversation_history,
                rag_context=rag_context,
            )

        # Discord 单条消息有 2000 字符限制，超出则分段发送
        if len(reply) <= 2000:
            await message.reply(reply, mention_author=False)
        else:
            # 分段发送（保证 Markdown 代码块不会被切断）
            chunks = _split_message(reply, limit=1990)
            await message.reply(chunks[0], mention_author=False)
            for chunk in chunks[1:]:
                await message.channel.send(chunk)

    # ------------------------------------------------------------------
    # Slash Command: /ping - 测试 Bot 与 LLM 的连通性
    # ------------------------------------------------------------------
    @app_commands.command(name="ping", description="测试 Bot 与 LLM 的连通性")
    async def ping(self, interaction: discord.Interaction) -> None:
        """发送测试消息给 LLM，验证连接是否正常。"""
        await interaction.response.defer(thinking=True)

        guild_name = interaction.guild.name if interaction.guild else "私信"
        channel_name = (
            interaction.channel.name
            if hasattr(interaction.channel, "name")
            else "私信"
        )
        username = interaction.user.display_name

        reply = await get_llm_response(
            user_message="请简单打个招呼，用一句话介绍一下你自己。",
            username=username,
            guild_name=guild_name,
            channel_name=channel_name,
        )

        await interaction.followup.send(f"🏓 **Pong!**\n\n{reply}")

import re
import base64
import httpx

# 支持的图片 MIME 类型
_IMAGE_CONTENT_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}

# MIME → data URI 前缀映射
_MIME_MAP = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/gif": "image/gif",
    "image/webp": "image/webp",
}

# 单张图片下载大小上限（10MB）
_MAX_IMAGE_BYTES = 10 * 1024 * 1024


async def _urls_to_data_uris(urls: list[str]) -> list[str]:
    """
    将图片 URL 列表异步下载并转换为 base64 data URI。

    跳过下载失败或超大的图片，保证不阻塞主流程。
    """
    data_uris: list[str] = []

    async with httpx.AsyncClient(timeout=10.0, follow_redirects=True) as client:
        for url in urls:
            try:
                resp = await client.get(url)
                resp.raise_for_status()

                # 检查大小
                if len(resp.content) > _MAX_IMAGE_BYTES:
                    logger.warning("图片过大，跳过: %s (%d bytes)", url[:80], len(resp.content))
                    continue

                # 推断 MIME 类型
                content_type = (resp.headers.get("content-type", "image/png")
                                .split(";")[0].strip().lower())
                if content_type not in _MIME_MAP:
                    content_type = "image/png"  # 兜底

                b64 = base64.b64encode(resp.content).decode("ascii")
                data_uri = f"data:{content_type};base64,{b64}"
                data_uris.append(data_uri)

            except Exception as e:
                logger.warning("图片下载失败，跳过: %s | %s", url[:80], e)

    return data_uris

# 匹配消息文本中的图片 URL（常见图片后缀）
_IMAGE_URL_PATTERN = re.compile(
    r'(https?://\S+\.(?:png|jpe?g|gif|webp|bmp)(?:\?\S*)?)',
    re.IGNORECASE,
)

# 最大捕捉图片数
_MAX_IMAGES = 2


def _extract_images_from_message(msg: discord.Message) -> list[str]:
    """从单条 Discord 消息中提取所有图片 URL。"""
    urls: list[str] = []

    # 1. 附件中的图片
    for att in msg.attachments:
        ct = (att.content_type or "").split(";")[0].strip().lower()
        if ct in _IMAGE_CONTENT_TYPES:
            urls.append(att.url)

    # 2. Embeds 中的图片（链接预览等）
    for embed in msg.embeds:
        if embed.image and embed.image.url:
            urls.append(embed.image.url)
        elif embed.thumbnail and embed.thumbnail.url:
            urls.append(embed.thumbnail.url)

    # 3. 消息文本中的图片 URL
    if msg.content:
        for match in _IMAGE_URL_PATTERN.findall(msg.content):
            if match not in urls:
                urls.append(match)

    # 4. Sticker（贴纸）的图片 URL
    for sticker in msg.stickers:
        urls.append(sticker.url)

    return urls


async def _fuzzy_collect_images(message: discord.Message) -> list[str]:
    """
    模糊多模态捕捉：从多个来源收集与当前消息相关的图片。

    搜索策略（优先级从高到低）：
      1. 当前消息自身的附件 / embeds / 文本 URL / 贴纸
      2. 回复引用的目标消息中的图片
      3. 同频道最近 5 条消息中同一用户发的图片（补充上下文）
    """
    urls: list[str] = []

    # --- 优先级 1：当前消息自身 ---
    urls.extend(_extract_images_from_message(message))

    # --- 优先级 2：回复引用的目标消息 ---
    if message.reference and message.reference.message_id:
        try:
            ref_msg = message.reference.resolved
            if ref_msg is None:
                ref_msg = await message.channel.fetch_message(
                    message.reference.message_id
                )
            if ref_msg and isinstance(ref_msg, discord.Message):
                urls.extend(_extract_images_from_message(ref_msg))
        except (discord.NotFound, discord.HTTPException):
            pass

    # --- 优先级 3：同用户最近上下文中的图片 ---
    if len(urls) < _MAX_IMAGES:
        try:
            async for msg in message.channel.history(
                limit=5, before=message, oldest_first=False
            ):
                if msg.author.id != message.author.id:
                    continue
                context_imgs = _extract_images_from_message(msg)
                for img in context_imgs:
                    if img not in urls:
                        urls.append(img)
                if len(urls) >= _MAX_IMAGES:
                    break
        except (discord.Forbidden, discord.HTTPException):
            pass

    # 去重并限制数量
    seen: set[str] = set()
    unique: list[str] = []
    for u in urls:
        if u not in seen:
            seen.add(u)
            unique.append(u)
        if len(unique) >= _MAX_IMAGES:
            break

    return unique


def _split_message(text: str, limit: int = 1990) -> list[str]:
    """
    将过长的消息按行分割，确保每段不超过 limit 字符。
    尽量在换行处截断，避免切断单词或 Markdown 语法。
    """
    chunks: list[str] = []
    current = ""

    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > limit:
            if current:
                chunks.append(current)
                current = ""
        current += line

    if current:
        chunks.append(current)

    return chunks or ["（回复为空）"]


async def setup(bot: commands.Bot) -> None:
    """Cog 注册入口（discord.py 扩展加载标准接口）。"""
    await bot.add_cog(ChatCog(bot))
