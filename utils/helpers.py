"""
通用辅助函数 —— 路径解析、时间格式化和终端工具。

提供项目中常用的通用实用函数：
- hms：将时间间隔转换为 HH:MM:SS 格式的字符串
- get_dir：获取项目根目录的绝对路径
- get_real_path：将相对路径解析为相对于项目根目录的绝对路径
- wipe_line：清除当前终端行（用于进度条的刷新）
"""
from __future__ import annotations

import os
from datetime import timedelta


def hms(*args, **kwargs) -> str:
    """将时间间隔转换为 HH:MM:SS 格式的字符串。

    这是一个便捷函数，将 timedelta 的格式化封装成一步调用。
    参数与 datetime.timedelta 完全相同，支持直接传秒数：

        hms(seconds=3661) -> "1:01:01"

    这在刷课进度显示中非常有用，比如将已用秒数转换为可读的时间格式。

    参数:
        *args, **kwargs: 与 datetime.timedelta 相同的参数（days, seconds, 等）。

    返回:
        格式化的时间字符串（如 "1:01:01"）。
    """
    return str(timedelta(*args, **kwargs))


def get_dir() -> str:
    """返回项目根目录的绝对路径。

    通过当前文件（helpers.py）在项目中的位置反推项目根目录。
    文件位于 "fuckzhs/utils/helpers.py"，向上三级即为项目根目录。

    返回:
        项目根目录的绝对路径（字符串）。
    """
    return os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def get_real_path(path: str) -> str:
    """将可能为相对路径的字符串解析为项目根目录下的绝对路径。

    该函数用于解析用户配置或命令行中传入的文件路径：
    1. 展开 "~" 为用户主目录。
    2. 展开环境变量（如 %USERPROFILE% 或 $HOME）。
    3. 规范化路径分隔符。
    4. 如果路径不是绝对路径，则将其视为项目根目录的相对路径。

    参数:
        path: 要解析的路径字符串（可以是相对路径、包含 ~ 或环境变量的路径）。

    返回:
        解析后的绝对路径。
    """
    path = os.path.expanduser(path)
    path = os.path.expandvars(path)
    path = os.path.normpath(path)
    if path != os.path.abspath(path):
        path = os.path.join(get_dir(), path)
    return os.path.realpath(path)


def wipe_line() -> None:
    """清除当前终端行并将光标移回行首。

    用于动态更新同一行显示内容（如进度条、倒计时等）。
    原理是输出 \\r + 空格填充 + \\r，先回到行首，用空格覆盖
    原有内容，再回到行首准备输出新内容。

    注意：此函数直接修改终端输出，在非 TTY 环境下可能没有效果，
    但也不会抛出异常。
    """
    try:
        width = os.get_terminal_size().columns
    except OSError:
        width = 80
    print("\r" + " " * width, end="\r", flush=True)
