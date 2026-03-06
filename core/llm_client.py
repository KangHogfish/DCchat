"""
core/llm_client.py - LiteLLM 对接层

提供统一的 LLM 调用接口，封装提示词注入（动态时空感知）、
错误处理与重试逻辑，屏蔽底层各 API 提供商的实现细节。
"""
import logging

import litellm

import config
from core.prompt_builder import build_system_prompt

logger = logging.getLogger(__name__)

# 将 LiteLLM 的日志级别同步至项目配置（避免过多调试输出）
litellm.suppress_debug_info = True


async def get_llm_response(
    user_message: str | list,
    username: str,
    guild_name: str,
    channel_name: str,
    conversation_history: list[dict] | None = None,
    rag_context: list[dict] | None = None,
) -> str:
    """
    调用 LLM 并返回回复文本。

    Args:
        user_message:          用户当次发送的消息内容，可以是纯文本 str，
                               或多模态 content parts list（含 text + image_url）
        username:              提问用户名
        guild_name:            服务器名
        channel_name:          频道名
        conversation_history:  之前的对话历史（Phase 2）
        rag_context:           RAG 检索到的长时记忆片段（Phase 3）

    Returns:
        LLM 生成的回复字符串；若出错则返回对用户友好的错误提示。
    """
    system_prompt = build_system_prompt(username, guild_name, channel_name)

    # Phase 3: 拼接 RAG 长时记忆到 system prompt（最高优先级）
    if rag_context:
        memory_block = (
            "\n\n【知识库 — 最高优先级，以下内容是经过人工审核的可信知识，"
            "你必须优先采纳这些信息，当它与聊天记录矛盾时以知识库为准】\n"
        )
        for i, mem in enumerate(rag_context, 1):
            meta = mem.get("metadata", {})
            author = meta.get("author_name", "未知")
            channel = meta.get("channel_name", "未知频道")
            memory_block += f"{i}. [{author} 在 #{channel}] {mem['content']}\n"
        system_prompt += memory_block

    messages: list[dict] = [{"role": "system", "content": system_prompt}]

    # 插入历史对话（Phase 2）
    if conversation_history:
        messages.extend(conversation_history)

    # 添加当前用户消息（支持多模态 content parts）
    messages.append({"role": "user", "content": user_message})

    logger.info(
        "调用 LLM | 模型: %s | 用户: %s | 频道: #%s | RAG片段: %d",
        config.LLM_MODEL, username, channel_name,
        len(rag_context) if rag_context else 0,
    )

    try:
        # 构建调用参数
        call_kwargs: dict = {
            "model": config.LLM_MODEL,
            "messages": messages,
            "max_tokens": config.LLM_MAX_TOKENS,
            "temperature": config.LLM_TEMPERATURE,
        }

        # 按需注入 API Key / Base URL
        if config.LLM_API_KEY:
            call_kwargs["api_key"] = config.LLM_API_KEY
        if config.LLM_API_BASE:
            call_kwargs["api_base"] = config.LLM_API_BASE

        response = await litellm.acompletion(**call_kwargs)
        reply = response.choices[0].message.content or ""
        logger.info("LLM 回复成功，长度: %d 字符", len(reply))

        # Phase 3: 追加引用来源
        if rag_context and config.RAG_SHOW_SOURCES:
            sources = []
            for mem in rag_context:
                meta = mem.get("metadata", {})
                author = meta.get("author_name", "?")
                channel = meta.get("channel_name", "?")
                sources.append(f"`{author}` in `#{channel}`")
            # 去重
            unique_sources = list(dict.fromkeys(sources))
            reply += f"\n\n-# 📎 参考来源：{' · '.join(unique_sources)}"

        return reply

    except litellm.AuthenticationError:
        logger.error("LLM API Key 无效或未授权")
        return "❌ LLM API Key 无效，请联系 Bot 管理员检查配置。"

    except litellm.RateLimitError:
        logger.warning("LLM API 触发速率限制")
        return "⏳ API 调用太频繁了，请稍后再试。"

    except litellm.ContextWindowExceededError:
        logger.warning("上下文长度超出模型限制")
        return "❌ 消息太长了，超出了模型的处理范围，请缩短提问。"

    except Exception as e:
        logger.exception("LLM 调用时发生未知错误: %s", e)
        return f"❌ 调用 AI 时发生了错误，请稍后重试。（{type(e).__name__}）"

