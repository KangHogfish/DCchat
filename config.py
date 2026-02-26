"""
config.py - 集中管理所有配置项

配置来源：
  - .env        → 仅存放敏感信息（DISCORD_TOKEN, LLM_API_KEY）
  - config.yaml → 所有非敏感运行参数（模型、温度、上下文条数、日志级别等）
  - prompts.yaml → 提示词配置（由 core/prompt_builder.py 独立管理）

所有模块应从本模块导入配置，而不是直接读取 os.environ 或 yaml 文件。
"""
import os
import logging
from pathlib import Path

import yaml
from dotenv import load_dotenv

# 加载 .env 文件（如果存在）
load_dotenv()

# ============================================================
# 加载 config.yaml（分层覆盖：default → 用户自定义）
# ============================================================
_DEFAULT_CONFIG_FILE = Path(__file__).parent / "config.default.yaml"
_USER_CONFIG_FILE = Path(__file__).parent / "config.yaml"


def _deep_merge(base: dict, override: dict) -> dict:
    """将 override 深度合并到 base 中（override 优先）。"""
    merged = base.copy()
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _load_yaml_config() -> dict:
    """先加载 config.default.yaml，再用 config.yaml 覆盖。"""
    base: dict = {}
    if _DEFAULT_CONFIG_FILE.exists():
        with _DEFAULT_CONFIG_FILE.open(encoding="utf-8") as f:
            base = yaml.safe_load(f) or {}

    override: dict = {}
    if _USER_CONFIG_FILE.exists():
        with _USER_CONFIG_FILE.open(encoding="utf-8") as f:
            override = yaml.safe_load(f) or {}

    return _deep_merge(base, override)


_cfg = _load_yaml_config()


def _require_env(key: str) -> str:
    """获取必需的环境变量，若未设置则直接报错并退出。"""
    value = os.getenv(key)
    if not value:
        raise ValueError(
            f"[Config] 缺少必需的环境变量: {key}\n"
            f"请复制 .env.example 为 .env 并填写对应的值。"
        )
    return value


# ============================================================
# 敏感配置（来自 .env）
# ============================================================
DISCORD_TOKEN: str = _require_env("DISCORD_TOKEN")
LLM_API_KEY: str = _require_env("LLM_API_KEY")

# ============================================================
# LLM 配置（来自 config.yaml → llm.*）
# ============================================================
_llm = _cfg.get("llm", {})
LLM_MODEL: str = _llm.get("model", "openai/gpt-4o-mini")
LLM_API_BASE: str | None = _llm.get("api_base", None)
LLM_MAX_TOKENS: int = int(_llm.get("max_tokens", 1024))
LLM_TEMPERATURE: float = float(_llm.get("temperature", 0.8))

# ============================================================
# 上下文回溯配置（来自 config.yaml → context.*）
# ============================================================
_context = _cfg.get("context", {})
CONTEXT_HISTORY_LIMIT: int = int(_context.get("history_limit", 20))

# ============================================================
# RAG 知识库配置（来自 config.yaml → rag.*）
# ============================================================
_rag = _cfg.get("rag", {})
RAG_EMBEDDING_MODEL: str = _rag.get("embedding_model", "all-MiniLM-L6-v2")
RAG_TOP_K: int = int(_rag.get("top_k", 5))
RAG_SHOW_SOURCES: bool = bool(_rag.get("show_sources", True))
RAG_SAVE_EMOJI: str = _rag.get("save_emoji", "💾")
DOC_CHUNK_SIZE: int = int(_rag.get("doc_chunk_size", 500))
DOC_CHUNK_OVERLAP: int = int(_rag.get("doc_chunk_overlap", 50))

# ============================================================
# 权限配置（来自 config.yaml → permissions.*）
# ============================================================
_permissions = _cfg.get("permissions", {})
# 允许写入 RAG 知识库的身份组 ID 列表（空列表 = 不限制）
MEMORY_WRITE_ROLE_IDS: list[int] = [
    int(rid) for rid in _permissions.get("memory_write_role_ids", [])
]

# ============================================================
# 频率限制配置（来自 config.yaml → rate_limit.*）
# ============================================================
_rate_limit = _cfg.get("rate_limit", {})
# 每用户两次 @Bot 对话之间的冷却秒数（0 = 不限制）
USER_COOLDOWN_SECONDS: float = float(_rate_limit.get("user_cooldown_seconds", 10))
# 频道级默认冷却秒数（0 = 不限制），可被 /channel_cooldown 覆盖
CHANNEL_COOLDOWN_SECONDS: float = float(_rate_limit.get("channel_cooldown_seconds", 0))

# ============================================================
# 频道控制配置（来自 config.yaml → channel.*）
# ============================================================
_channel = _cfg.get("channel", {})
# blacklist = 默认全部可响应（用 /channel_deny 屏蔽）
# whitelist = 默认全部静默（用 /channel_allow 开启）
CHANNEL_MODE: str = _channel.get("mode", "blacklist")

# ============================================================
# 日志配置（来自 config.yaml → runtime.*）
# ============================================================
_runtime = _cfg.get("runtime", {})
LOG_LEVEL: str = str(_runtime.get("log_level", "INFO")).upper()

# 配置 root logger
logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
