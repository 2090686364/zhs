"""
course 模块 —— 课程刷课策略集合

本模块提供了针对智慧树（知到）平台不同课程类型的自动化刷课实现，
包含新版 Polymas AI 课程、共享课（Hike）以及知到课程的处理逻辑。

所有课程刷课策略均继承自 :class:`base.CourseFucker` 抽象基类，
统一实现 execute() 接口，支持视频播放模拟、资源完成、考试作答等功能。
"""

from fuckzhs.course.base import CourseFucker

__all__ = ["CourseFucker"]
