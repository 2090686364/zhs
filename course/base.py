"""
课程刷课策略的抽象基类模块

定义 CourseFucker 抽象基类，所有具体课程类型的刷课实现都必须继承该类。
CourseFucker 统一了课程刷课的公共属性和方法接口，包括：
  - 课程信息、配置参数、推送通知回调
  - execute() 抽象方法（各子类实现具体的刷课逻辑）
  - dry_run() 方法（预览模式，默认实现直接调用 execute）
  - 推送通知辅助方法 _notify()

使用模板方法模式，将刷课流程的骨架固定在父类中，
具体的知识点遍历、视频播放、考试答题等细节交由子类实现。
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable

from fuckzhs.models.course import Course, StudyProgress


class CourseFucker(ABC):
    """课程刷课策略的抽象基类。

    所有具体课程类型的刷课类都必须继承此类，并实现 execute() 方法。
    execute() 驱动完整的刷课循环，包括视频播放、资源完成、考试作答和进度上报。

    参数:
        course: 课程元数据（id、类型、班级ID等）
        config: 应用配置（播放速度、完成阈值、AI 设置等）
        pushplus: PushPlus 推送通知回调函数，签名 (title, content) -> None
        bark: Bark 推送通知回调函数，签名 (title, content) -> None
        on_progress: 实时的进度更新回调，接收 StudyProgress 对象
    """

    def __init__(
        self,
        course: Course,
        config: Any = None,  # TODO: 后续应使用 AppConfig 类型进行类型标注
        pushplus: Callable = lambda *a, **kw: None,
        bark: Callable = lambda *a, **kw: None,
        on_progress: Callable[[StudyProgress], None] | None = None,
    ) -> None:
        self.course = course
        self.config = config
        self._pushplus = pushplus
        self._bark = bark
        self._on_progress = on_progress

        # 刷课参数默认值，可在子类或配置中覆盖
        self._speed: float = (
            getattr(config, "speed", 1.5) if config else 1.5
        )
        self._end_threshold: float = 0.91  # 视频完成阈值（播放进度超过此比例即视为完成）
        self._time_limit: int = 0      # 刷课时间限制（分钟），0 表示无限制
        self._fucked_time: int = 0     # 已刷时长累计（秒）
        self._progressbar_view: bool = (
            getattr(config, "progressbar_view", True) if config else True
        )

    @abstractmethod
    def execute(self) -> StudyProgress:
        """执行完整的课程刷课流程。

        子类必须实现此方法，在其中完成：
          1. 获取课程结构（知识点/章节树）
          2. 遍历各节点，播放视频、完成资源
          3. 处理弹题和考试
          4. 上报学习进度

        返回:
            StudyProgress: 包含已刷视频数、总视频数和耗时的进度汇总对象
        """
        ...

    def dry_run(self) -> StudyProgress:
        """预览模式：扫描课程结构但不实际执行任何操作。

        默认实现直接委托给 execute()，子类应重写此方法
        以实现只读的预览扫描。

        返回:
            StudyProgress: 预览进度汇总
        """
        return self.execute()

    # ── 推送通知辅助方法 ────────────────────────────────────────────

    def _notify(self, title: str, content: str = "") -> None:
        """通过已配置的推送渠道发送通知。

        依次尝试 pushplus 和 bark 两个渠道，均失败时静默忽略异常。
        用于在刷课完成或遇到关键错误（如验证码、时间限制）时通知用户。

        参数:
            title: 通知标题
            content: 通知内容（可选）
        """
        try:
            self._pushplus(title, content)
        except Exception:
            pass
        try:
            self._bark(title, content)
        except Exception:
            pass
