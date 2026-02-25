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
# 加载 config.yaml
# ============================================================
_CONFIG_FILE = Path(__file__).parent / "config.yaml"


def _load_yaml_config() -> dict:
    """加载 config.yaml，文件不存在时返回空字典。"""
    if not _CONFIG_FILE.exists():
        return {}
    with _CONFIG_FILE.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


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
