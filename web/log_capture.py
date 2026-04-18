"""
日志捕获工具 — 将 rich Console 输出重定向到 StringIO 缓冲区，
供 Gradio Web 界面实时读取和展示。

使用方式：
    capture = LogCapture()
    console = capture.get_console()
    console.print("[green]✓ 操作完成[/green]")
    plain_text = capture.get_output()        # 纯文本
    rich_text = capture.get_rich_output()    # 含 ANSI 转义序列的文本
    capture.clear()
"""

import io
import threading
from contextlib import contextmanager
from typing import Generator

from rich.console import Console
from rich.text import Text


class LogCapture:
    """捕获 rich Console 输出的工具类，线程安全。

    设计要点：
    - 内部维护一个 StringIO 缓冲区，绑定到 rich.Console
    - get_output() 返回纯文本（去除 ANSI 转义），适合 Gradio Markdown 组件
    - get_rich_output() 返回含 ANSI 转义的文本，适合终端风格展示
    - 支持 context manager 用法，退出时自动清理
    - 线程安全：使用 threading.Lock 保护缓冲区读写
    """

    def __init__(self, max_lines: int = 2000) -> None:
        self._buffer = io.StringIO()
        self._console = Console(
            file=self._buffer,
            width=120,
            force_terminal=True,      # 保留 ANSI 颜色代码
            legacy_windows=False,
            no_color=False,
        )
        self._lock = threading.Lock()
        self._max_lines = max_lines
        self._line_count = 0

    def get_console(self) -> Console:
        """返回绑定到缓冲区的 rich Console 实例。

        用法：
            console = capture.get_console()
            console.print("[bold green]✓ 操作成功[/bold green]")
        """
        return self._console

    def get_output(self) -> str:
        """获取缓冲区中的纯文本内容（去除 ANSI 转义序列）。

        适合展示在 Gradio 的 Markdown 或 Textbox 组件中。
        """
        with self._lock:
            raw = self._buffer.getvalue()
            return self._strip_ansi(raw)

    def get_rich_output(self) -> str:
        """获取缓冲区中含 ANSI 转义序列的原始文本。

        适合终端风格展示（深色背景 + 绿色文字）。
        """
        with self._lock:
            return self._buffer.getvalue()

    def clear(self) -> None:
        """清空缓冲区内容。"""
        with self._lock:
            self._buffer.truncate(0)
            self._buffer.seek(0)
            self._line_count = 0

    def write(self, text: str) -> None:
        """手动写入文本到缓冲区（非 rich 格式）。

        当需要直接追加简单文本时使用。
        """
        with self._lock:
            self._buffer.write(text)
            self._line_count += text.count("\n")
            self._trim_if_needed()

    def writeln(self, text: str = "") -> None:
        """写入一行文本（自动追加换行）。"""
        self.write(text + "\n")

    def count_lines(self) -> int:
        """返回当前缓冲区中的行数。"""
        with self._lock:
            return self._line_count

    @contextmanager
    def capture_context(self) -> Generator[Console, None, None]:
        """上下文管理器：进入时清空缓冲区，退出时返回控制权。

        用法：
            with capture.capture_context() as console:
                console.print("执行中...")
                # 执行 pipeline 操作
            # 此处可读取完整输出
        """
        self.clear()
        try:
            yield self._console
        finally:
            pass

    def _trim_if_needed(self) -> None:
        """当缓冲区行数超过上限时，保留最后 max_lines 行。"""
        if self._line_count <= self._max_lines:
            return

        content = self._buffer.getvalue()
        lines = content.split("\n")
        # 保留最后 max_lines 行
        kept = lines[-(self._max_lines):]
        self._buffer.truncate(0)
        self._buffer.seek(0)
        self._buffer.write("\n".join(kept))
        self._line_count = len(kept)

    @staticmethod
    def _strip_ansi(text: str) -> str:
        """去除 ANSI 转义序列，返回纯文本。

        使用 rich 自带的解析能力，比正则更可靠。
        """
        # 利用 rich.Text 的 ANSI 解析能力
        try:
            parsed = Text.from_ansi(text)
            return parsed.plain
        except Exception:
            # 降级方案：简单正则
            import re
            ansi_pattern = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")
            return ansi_pattern.sub("", text)


# ──────────────────────────── 全局单例 ────────────────────────────

_global_capture: LogCapture | None = None
_singleton_lock = threading.Lock()


def get_global_capture() -> LogCapture:
    """获取全局 LogCapture 单例。

    整个 Web 应用共享同一个日志捕获器，
    所有 pipeline 操作的输出都汇入此处。
    """
    global _global_capture
    with _singleton_lock:
        if _global_capture is None:
            _global_capture = LogCapture()
        return _global_capture


def reset_global_capture() -> None:
    """重置全局 LogCapture（主要用于测试）。"""
    global _global_capture
    with _singleton_lock:
        if _global_capture is not None:
            _global_capture.clear()
        _global_capture = None


# ──────────────────────────── 辅助函数 ────────────────────────────

def format_log_for_display(text: str) -> str:
    """将日志文本格式化为 Gradio Markdown 友好的展示格式。

    - 去除 ANSI 转义
- 转义 Markdown 特殊字符
    - 为空行添加 &nbsp; 保持间距
    """
    plain = LogCapture._strip_ansi(text)
    # 在代码块中展示更合适，不转义 Markdown
    lines = plain.split("\n")
    formatted = []
    for line in lines:
        if not line.strip():
            formatted.append("\u00a0")  # non-breaking space
        else:
            formatted.append(line)
    return "\n".join(formatted)
