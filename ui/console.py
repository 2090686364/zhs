"""
控制台输出工具 —— 树形视图与进度显示。

提供一组用于终端输出的实用函数，包括：
- tree_print：创建可按条件启用的打印函数（用于树形视图）
- terminal_width：获取终端宽度，确保输出不会超出行宽
- format_tree_line：格式化树形视图的每一行文本
"""
from __future__ import annotations

import os
from typing import Callable


def tree_print(enabled: bool = True) -> Callable:
    """返回一个仅在启用时才输出的类-print 函数。

    在刷课过程中，树形视图默认关闭以节省终端空间。
    当用户需要查看课程结构树时，通过此函数创建一个按需启用的
    输出函数，避免到处写 if 判断。

    用法::

        tprint = tree_print(config.tree_view)
        tprint("hello")  # 仅当 tree_view 为 True 时才打印

    参数:
        enabled: 是否启用输出。True 则返回内置 print，否则返回空操作函数。

    返回:
        一个可调用对象，接受 print 风格的参数。
    """
    return print if enabled else lambda *a, **k: None


def terminal_width() -> int:
    """获取终端宽度（列数）。

    用于格式化输出文本，确保内容不超过终端宽度，避免换行破坏布局。
    如果无法获取终端大小（如输出被重定向），则返回默认值 80。

    返回:
        终端的列数，至少为 1。
    """
    try:
        return os.get_terminal_size().columns - 1
    except OSError:
        return 80


def format_tree_line(text: str, prefix: str = "", width: int | None = None) -> str:
    """格式化树形视图的行文本。

    在文本前加上层级前缀（如 "  ├── "），然后截断到指定宽度，
    确保树形视图的每一行都不会超出终端边界。

    参数:
        text: 要显示的文本内容。
        prefix: 层级前缀字符串，用于缩进和树形连线。
        width: 最大宽度，默认为终端宽度减 1。

    返回:
        格式化后的字符串，长度不超过 width。
    """
    w = width or terminal_width()
    return f"{prefix}{text}"[:w]
