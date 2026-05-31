"""
Logging facility -- same MonoLogger design as the original logger.py
but importable from the new package structure.

日志工具模块 —— 多级别文件日志记录器。

For backward compatibility the original ``logger.py`` is kept until
the migration is complete; this module is the canonical version going forward.

设计说明：
该日志器为每个日志级别分别创建独立的 Python Logger 实例和独立的日志文件。
这样设计的优势：
1. 按级别分文件存储（debug.log / info.log / warning.log / error.log / critical.log），
   便于排查问题时快速定位不同严重级别的日志
2. 每个级别可以独立控制是否输出到控制台（通过 addHandler/removeHandler）
3. 与标准库 logging 完全兼容，不影响第三方库的日志行为

向后兼容说明：
迁移期间，旧版的 logger.py 暂时保留以保持兼容性；
此模块是迁移后的官方版本，后续开发应优先使用此模块。
"""
from __future__ import annotations

import logging
import os

from fuckzhs.utils.helpers import get_real_path


class MonoLogger:
    """Multi-level file logger with optional console output.

    多级别文件日志记录器，支持可选的控制台输出。

    Each log level writes to its own file under *path*:
      debug.log / info.log / warning.log / error.log / critical.log

    每个日志级别分别写入对应的文件：
      debug.log     —— 调试信息（最详细）
      info.log      —— 一般信息（正常运行状态）
      warning.log   —— 警告信息（潜在问题但未出错）
      error.log     —— 错误信息（功能异常）
      critical.log  —— 严重错误（可能导致程序崩溃）

    Usage::

        logger = MonoLogger(name="myapp", path="./logs", level="DEBUG")
        logger.info("hello")
        logger.debug("world")

    设计思路：
    每个级别使用独立的 logging.Logger 实例 + FileHandler，
    而非使用单一 Logger + 级别过滤器。这使得：
    - 各文件只包含对应级别的日志，不被其他级别污染
    - 添加/移除处理器时只需操作对应的 Logger
    - 与其他日志框架的集成更加灵活
    """

    # 类级别的字典，保存所有已创建的 MonoLogger 实例，按名称索引
    # 这样可以通过 getLogger() 按名称复用一个已存在的日志器
    _logger_map: dict[str, MonoLogger] = {}

    def __init__(
        self,
        name: str = "root",
        level: str | int = "WARNING",
        path: str | None = None,
        formatter: logging.Formatter | str | None = None,
        to_console: bool = True,
    ) -> None:
        """初始化 MonoLogger 实例。

        Args:
            name: 日志器名称，用于区分不同的日志器，也用于生成日志文件名。
            level: 日志级别（可以是 "DEBUG"、"INFO"、"WARNING"、"ERROR"、"CRITICAL" 或其对应的整数值）。
            path: 日志文件的存放目录路径。为 None 时默认使用 ``./<name>.logs/`` 目录。
            formatter: 自定义日志格式。可以为 logging.Formatter 实例或格式字符串。
                       为 None 时使用默认格式 ``"%(asctime)s:  %(message)s"``。
            to_console: 是否同时将日志输出到控制台（stdout）。
        """
        MonoLogger._logger_map[name] = self
        self._name = name

        # 确定日志目录并确保其存在（不存在则自动创建）
        log_dir = get_real_path(path or os.path.join(os.getcwd(), name + ".logs"))
        os.makedirs(log_dir, exist_ok=True)

        # 为五个日志级别分别创建独立的 Logger 实例
        # 每个 Logger 独立管理自己的 Handler，互不干扰
        self._debug = logging.getLogger(f"{name}-debug")
        self._info = logging.getLogger(f"{name}-info")
        self._warning = logging.getLogger(f"{name}-warning")
        self._error = logging.getLogger(f"{name}-error")
        self._critical = logging.getLogger(f"{name}-critical")

        self.setLevel(level)

        # 控制台 StreamHandler（将日志输出到终端）
        self._console_hdlr = logging.StreamHandler()

        # 为每个级别创建独立的 FileHandler，写入对应级别的文件
        # mode="w" 表示每次启动都覆盖写入（而非追加）
        self._debug_hdlr = logging.FileHandler(
            os.path.join(log_dir, "debug.log"), mode="w", encoding="utf-8"
        )
        self._debug.addHandler(self._debug_hdlr)
        self._info_hdlr = logging.FileHandler(
            os.path.join(log_dir, "info.log"), mode="w", encoding="utf-8"
        )
        self._info.addHandler(self._info_hdlr)
        self._warning_hdlr = logging.FileHandler(
            os.path.join(log_dir, "warning.log"), mode="w", encoding="utf-8"
        )
        self._warning.addHandler(self._warning_hdlr)
        self._error_hdlr = logging.FileHandler(
            os.path.join(log_dir, "error.log"), mode="w", encoding="utf-8"
        )
        self._error.addHandler(self._error_hdlr)
        self._critical_hdlr = logging.FileHandler(
            os.path.join(log_dir, "critical.log"), mode="w", encoding="utf-8"
        )
        self._critical.addHandler(self._critical_hdlr)

        self.setFormatter(formatter)
        self.toConsole(to_console)

    # ── helpers ──────────────────────────────────────────────────────────

    @property
    def name(self) -> str:
        """获取日志器的名称。"""
        return self._name

    @property
    def debug(self):  # pragma: no cover
        """获取 debug 级别日志的记录方法（``logging.Logger.debug``）。"""
        return self._debug.debug

    @property
    def info(self):
        """获取 info 级别日志的记录方法。"""
        return self._info.info

    @property
    def warning(self):
        """获取 warning 级别日志的记录方法。"""
        return self._warning.warning

    @property
    def error(self):
        """获取 error 级别日志的记录方法。"""
        return self._error.error

    @property
    def critical(self):
        """获取 critical 级别日志的记录方法。"""
        return self._critical.critical

    @property
    def exception(self):
        """获取异常日志记录方法（使用 error 级别的 Logger 输出，附带 traceback）。"""
        return self._error.exception

    # ── level ────────────────────────────────────────────────────────────

    def setLevel(self, level: str | int) -> None:
        """统一设置所有级别 Logger 的日志级别。

        低于此级别的日志将被忽略。例如设置为 "WARNING" 时，
        DEBUG 和 INFO 级别的日志不会输出。

        Args:
            level: 日志级别名称（如 "INFO"）或对应的整数值。
        """
        level = str(level).upper()
        self._level = level
        for log in (self._debug, self._info, self._warning, self._error, self._critical):
            log.setLevel(level)

    def getLevel(self):
        """获取当前设置的日志级别。"""
        return self._level

    level = property(getLevel, setLevel)

    # ── console ──────────────────────────────────────────────────────────

    def toConsole(self, to_console: bool) -> None:
        """启用或禁用控制台日志输出。

        Args:
            to_console: True 表示将所有日志级别输出到控制台，False 表示禁用控制台输出。
        """
        if to_console:
            self.addHandler(self._console_hdlr)
        else:
            self.removeHandler(self._console_hdlr)

    def addHandler(self, handler: logging.Handler) -> None:
        """为所有级别的 Logger 统一添加一个处理器。

        用于批量添加处理器（如控制台输出），避免逐个级别添加的繁琐操作。

        Args:
            handler: logging 的 Handler 实例（如 StreamHandler、FileHandler 等）。
        """
        for log in (self._debug, self._info, self._warning, self._error, self._critical):
            log.addHandler(handler)

    def removeHandler(self, handler: logging.Handler) -> None:
        """从所有级别的 Logger 中统一移除指定的处理器。

        Args:
            handler: 需要移除的 Handler 实例。
        """
        for log in (self._debug, self._info, self._warning, self._error, self._critical):
            log.removeHandler(handler)

    # ── formatter ────────────────────────────────────────────────────────

    def setFormatter(self, formatter: logging.Formatter | str | None = None) -> None:
        """设置所有处理器（包括控制台和文件处理器）的日志格式。

        Args:
            formatter: 日志格式。
                       - 为 None 时使用默认格式 ``"%(asctime)s:  %(message)s"``
                       - 为字符串时自动创建 Formatter
                       - 为 Formatter 实例时直接使用
        """
        if formatter is None:
            formatter = logging.Formatter("%(asctime)s:  %(message)s")
        elif isinstance(formatter, str):
            formatter = logging.Formatter(formatter)
        self._formatter = formatter
        self._console_hdlr.setFormatter(formatter)
        self._debug_hdlr.setFormatter(formatter)
        self._info_hdlr.setFormatter(formatter)
        self._warning_hdlr.setFormatter(formatter)
        self._error_hdlr.setFormatter(formatter)
        self._critical_hdlr.setFormatter(formatter)

    formatter = property(lambda s: s._formatter, setFormatter)

    # ── class methods ────────────────────────────────────────────────────

    @classmethod
    def getLogger(cls, name: str) -> MonoLogger:
        """按名称获取已存在的 MonoLogger 实例，或创建一个新的。

        类似于标准库 ``logging.getLogger()`` 的工厂方法模式：
        如果指定名称的日志器已存在则直接返回，否则创建一个新的。

        Args:
            name: 日志器名称。

        Returns:
            已存在或新创建的 MonoLogger 实例。
        """
        if name in cls._logger_map:
            return cls._logger_map[name]
        return cls(name)

    # ── cleanup ──────────────────────────────────────────────────────────

    def __del__(self) -> None:
        """析构时关闭所有文件处理器并从类注册表中移除自身。

        确保文件句柄被正确关闭，避免资源泄漏。
        同时从类级别的 _logger_map 中清理自身引用。
        """
        for hdlr in (
            self._debug_hdlr,
            self._info_hdlr,
            self._warning_hdlr,
            self._error_hdlr,
            self._critical_hdlr,
        ):
            hdlr.close()
        MonoLogger._logger_map.pop(self.name, None)


# 模块级别的便捷日志实例
# 该实例与旧版 logger.py 中的 logger 对象保持兼容，
# 使得迁移期间新旧代码可以共存而不产生冲突
logger = MonoLogger(name="root", path="./logs", to_console=False, level="DEBUG")
