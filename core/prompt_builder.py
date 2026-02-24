"""
core/prompt_builder.py - 提示词加载与拼接器

负责从 prompts.yaml 读取提示词配置，并在每次请求前
将动态上下文（时间、服务器、频道、用户）填充进模板，
生成最终的 system message。
"""
import logging
from datetime import datetime
from pathlib import Path

import yaml

logger = logging.getLogger(__name__)

# prompts.yaml 路径：相对于项目根目录（本文件的上两级）
_PROMPTS_FILE = Path(__file__).parent.parent / "prompts.yaml"

# 缓存已加载的配置（进程内缓存，避免每次请求都读磁盘）
_prompts_cache: dict | None = None


def _load_prompts() -> dict:
    """加载 prompts.yaml，带进程内缓存。"""
    global _prompts_cache
    if _prompts_cache is not None:
        return _prompts_cache

    if not _PROMPTS_FILE.exists():
        logger.warning("prompts.yaml 不存在，将使用内置默认提示词")
        _prompts_cache = {}
        return _prompts_cache

    with _PROMPTS_FILE.open(encoding="utf-8") as f:
        _prompts_cache = yaml.safe_load(f) or {}

    logger.info("已加载 prompts.yaml（%s）", _PROMPTS_FILE)
    return _prompts_cache


def build_system_prompt(
    username: str,
    guild_name: str,
    channel_name: str,
) -> str:
    """
    构建完整的 system message。

    结构：[时空感知前缀] + [persona 人设] + [rules 回复规范]

    Args:
        username:     提问用户的昵称
        guild_name:   Bot 所在的服务器（Guild）名称
        channel_name: 当前频道名称

    Returns:
        完整的 system prompt 字符串
    """
    prompts = _load_prompts()
    now = datetime.now().strftime("%Y-%m-%d %H:%M (%A)")

    # 时空感知上下文前缀
    context_template: str = prompts.get(
        "context_prefix",
        "【当前时间】{time}\n【所在服务器】{guild}\n【所在频道】#{channel}\n【提问用户】@{username}\n---\n",
    )
    context = context_template.format(
        time=now,
        guild=guild_name,
        channel=channel_name,
        username=username,
    )

    # Bot 人设（fallback 为内置默认）
    persona: str = prompts.get(
        "persona",
        "你是一个聪明的 Discord 群组助手，说话简洁有趣，像群里的活跃成员一样自然。",
    ).strip()

    # 回复规范规则
    rules: str = prompts.get(
        "rules",
        "【回复规范】\n- 回答尽量简短。\n- 如果不确定请诚实说不知道。",
    ).strip()

    return f"{context}\n{persona}\n\n{rules}"


def reload_prompts() -> None:
    """强制重新加载 prompts.yaml（用于热重载或测试）。"""
    global _prompts_cache
    _prompts_cache = None
    _load_prompts()
    logger.info("prompts.yaml 已重新加载")
