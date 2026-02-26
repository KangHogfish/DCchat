"""
core/cooldown.py - 用户级 + 频道级 LLM 响应冷却管理

负责：
  - 追踪每个用户的全局冷却（user_id → last_time）
  - 追踪每个 (用户, 频道) 组合的频道冷却
  - 判断两种冷却是否都已过期
  - 返回冷却剩余秒数（用于友好提示）

采用内存级字典实现，Bot 重启后冷却状态自动清零。
"""
import time

import config


# {user_id: last_response_timestamp}  — 全局用户冷却
_user_last: dict[int, float] = {}

# {(user_id, channel_id): last_response_timestamp}  — 频道级冷却
_channel_last: dict[tuple[int, int], float] = {}


def check_cooldown(user_id: int) -> float:
    """
    检查用户的全局冷却。

    Returns:
        剩余冷却秒数。0 表示可以使用。
    """
    cooldown = config.USER_COOLDOWN_SECONDS
    if cooldown <= 0:
        return 0.0

    last = _user_last.get(user_id, 0)
    elapsed = time.monotonic() - last
    return max(0.0, cooldown - elapsed)


def check_channel_cooldown(user_id: int, channel_id: int,
                           channel_cooldown: float) -> float:
    """
    检查用户在特定频道的冷却。

    Args:
        user_id:          Discord 用户 ID
        channel_id:       Discord 频道 ID
        channel_cooldown: 该频道配置的冷却秒数（-1 表示使用全局默认频道冷却）

    Returns:
        剩余冷却秒数。0 表示可以使用。
    """
    # -1 表示该频道不覆盖 → 使用全局默认频道冷却
    if channel_cooldown < 0:
        channel_cooldown = config.CHANNEL_COOLDOWN_SECONDS

    # 频道冷却为 0 表示不限制
    if channel_cooldown <= 0:
        return 0.0

    key = (user_id, channel_id)
    last = _channel_last.get(key, 0)
    elapsed = time.monotonic() - last
    return max(0.0, channel_cooldown - elapsed)


def record_usage(user_id: int, channel_id: int | None = None) -> None:
    """记录用户本次使用时间戳（全局 + 频道）。"""
    now = time.monotonic()
    _user_last[user_id] = now
    if channel_id is not None:
        _channel_last[(user_id, channel_id)] = now


def reset_cooldown(user_id: int) -> None:
    """手动重置某个用户的全部冷却（管理员用）。"""
    _user_last.pop(user_id, None)
    # 清除该用户的所有频道冷却
    keys_to_remove = [k for k in _channel_last if k[0] == user_id]
    for k in keys_to_remove:
        del _channel_last[k]
