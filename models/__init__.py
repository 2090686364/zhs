"""
数据模型模块 —— 定义课程、用户、考试和学习进度的数据结构。

本模块集中管理所有数据模型，是项目中数据表示的核心部分。所有模型类均使用
Python 的 dataclass 装饰器定义，提供了简洁的数据容器，同时支持类型提示。

导出的模型包括：
- 课程相关：CourseType（课程类型枚举）、Course（课程）、Chapter（章节）、
  Video（视频）、Resource（学习资源）、StudyProgress（学习进度）、
  CourseContext（课程上下文）、WatchState（观看状态枚举）
- 考试相关：QuestionType（题目类型枚举）、Question（题目）、Option（选项）、
  QuestionResult（答题结果）、ExamResult（考试结果）
- 用户相关：User（用户信息）、LoginMethod（登录方式枚举）
"""

from fuckzhs.models.course import (
    CourseType,
    WatchState,
    Course,
    Chapter,
    Video,
    Resource,
    StudyProgress,
    CourseContext,
)
from fuckzhs.models.exam import (
    QuestionType,
    Question,
    Option,
    QuestionResult,
    ExamResult,
)
from fuckzhs.models.user import User, LoginMethod

__all__ = [
    "CourseType",
    "WatchState",
    "Course",
    "Chapter",
    "Video",
    "Resource",
    "StudyProgress",
    "CourseContext",
    "QuestionType",
    "Question",
    "Option",
    "QuestionResult",
    "ExamResult",
    "User",
    "LoginMethod",
]
