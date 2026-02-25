"""
config.py - 集中管理所有环境变量与默认配置项

所有模块应从此处导入配置，而不是直接读取 os.environ。
"""
import os
import logging
from dotenv import load_dotenv

# 加载 .env 文件（如果存在）
load_dotenv()


def _require(key: str) -> str:
    """获取必需的环境变量，若未设置则直接报错并退出。"""
    value = os.getenv(key)
    if not value:
        raise ValueError(
            f"[Config] 缺少必需的环境变量: {key}\n"
            f"请复制 .env.example 为 .env 并填写对应的值。"
        )
    return value


# ============================================================
# Discord 配置
# ============================================================
DISCORD_TOKEN: str = _require("DISCORD_TOKEN")

# ============================================================
# LLM 配置 (LiteLLM)
# ============================================================
LLM_MODEL: str = os.getenv("LLM_MODEL", "openai/gpt-4o-mini")
LLM_API_KEY: str = _require("LLM_API_KEY")
LLM_API_BASE: str | None = os.getenv("LLM_API_BASE", None)
LLM_MAX_TOKENS: int = int(os.getenv("LLM_MAX_TOKENS", "1024"))
LLM_TEMPERATURE: float = float(os.getenv("LLM_TEMPERATURE", "0.8"))

# ============================================================
# 上下文回溯配置
# ============================================================
# 被 @提及 时向上回溯的最大消息条数（短时记忆）
CONTEXT_HISTORY_LIMIT: int = int(os.getenv("CONTEXT_HISTORY_LIMIT", "20"))

# 提示词配置已迁移至项目根目录的 prompts.yaml，由 core/prompt_builder.py 负责加载。

# ============================================================
# 日志配置
# ============================================================
LOG_LEVEL: str = os.getenv("LOG_LEVEL", "INFO").upper()

# 配置 root logger
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
