from __future__ import annotations

"""
任务失败重试工具（v1.0 阶段4 / P1-5）
=======================================
指数退避重试 + 失败分类（网络 / 配额 / 内容 / 未知）。

用法：
  from retry import retry_call, classify_error

  result = retry_call(
      lambda: some_api_call(),
      max_attempts=3,
      on_attempt=lambda n, err: print(f"第 {n} 次失败: {err}"),
  )
"""

import time
from typing import Callable

# 失败分类关键词
_NETWORK_KEYWORDS = [
    "timeout", "timed out", "connection", "network", "unreachable",
    "socket", "ssl", "dns", "connectionerror", "超时", "连接", "网络",
]
_QUOTA_KEYWORDS = [
    "quota", "rate limit", "429", "too many requests", "403",
    "quotaexceeded", "额度", "配额", "限额",
]
_CONTENT_KEYWORDS = [
    "parse", "decode", "json", "format", "invalid", "validation",
    "no topic", "not found", "解析", "格式", "无效", "未找到",
]


def classify_error(error: Exception | str) -> str:
    """将错误分类为 network / quota / content / unknown"""
    msg = str(error).lower()
    if any(k in msg for k in _QUOTA_KEYWORDS):
        return "quota"
    if any(k in msg for k in _NETWORK_KEYWORDS):
        return "network"
    if any(k in msg for k in _CONTENT_KEYWORDS):
        return "content"
    return "unknown"


# 各类错误的重试策略
_RETRY_POLICY = {
    "network": {"max_attempts": 3, "base_delay": 2.0},   # 网络抖动，重试 3 次
    "quota":   {"max_attempts": 2, "base_delay": 10.0},  # 配额限制，少重试、长等待
    "content": {"max_attempts": 1, "base_delay": 0.0},   # 内容错误，不重试
    "unknown": {"max_attempts": 2, "base_delay": 3.0},
}


def retry_call(
    func: Callable,
    *args,
    max_attempts: int | None = None,
    base_delay: float | None = None,
    on_attempt: Callable | None = None,
    **kwargs,
):
    """
    带指数退避的重试调用。
    返回函数结果；所有尝试失败后抛最后一次异常。
    """
    # 先用一次探测性分类（基于异常类型名）决定策略；运行时按实际错误动态调整
    attempts = max_attempts or 3
    delay = base_delay if base_delay is not None else 2.0
    last_exc = None

    for attempt in range(1, attempts + 1):
        try:
            return func(*args, **kwargs)
        except Exception as e:
            last_exc = e
            category = classify_error(e)
            policy = _RETRY_POLICY.get(category, {"max_attempts": attempts, "base_delay": delay})
            # 首次失败时按错误类型调整总次数与退避
            if attempt == 1:
                attempts = policy["max_attempts"] if max_attempts is None else max_attempts
                delay = policy["base_delay"] if base_delay is None else base_delay

            if on_attempt:
                on_attempt(attempt, e, category)

            if attempt < attempts:
                wait = delay * (2 ** (attempt - 1))  # 指数退避
                time.sleep(wait)

    raise last_exc
