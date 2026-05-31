"""
课程相关数据模型 —— 定义课程结构中用到的所有数据类。

本模块定义了智慧树平台课程体系的核心数据模型，包括：
- CourseType：课程类型枚举（指导课、Hike 课、AI 课等）
- WatchState：视频观看进度状态枚举
- Course：课程基本信息
- Chapter：章节（可嵌套子章节和包含视频列表）
- Video：视频资源信息
- Resource：AI 课程中的学习资源
- StudyProgress：课程的全局学习进度统计
- CourseContext：课程刷课上下文（聚合了课程、章节、视频等所有数据）

所有模型使用 dataclass 实现，支持类型提示和序列化。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Optional


class CourseType(Enum):
    """课程类型枚举，标识智慧树平台支持的不同课程体系。

    不同类型的课程使用不同的 API 接口和数据结构，因此在获取课程信息时
    需要根据课程类型选择对应的 API 客户端。

    枚举值:
        HIKE: Hike 课程（共享课）
        POLYMAS_AI: Polymas AI 课程（新版聚合平台课程）
    """
    HIKE = "hike"
    POLYMAS_AI = "polymas_ai"

    @classmethod
    def from_str(cls, s: str) -> CourseType:
        """将字符串转换为 CourseType 枚举值。

        该方法主要用于解析 API 返回的课程类型字段。
        例如，"hike" -> CourseType.HIKE。

        参数:
            s: 课程类型字符串（hike / polymas_ai）。

        返回:
            对应的 CourseType 枚举值。

        抛出:
            ValueError: 如果传入的字符串不在支持的映射中。
        """
        mapping = {
            "hike": cls.HIKE,
            "polymas_ai": cls.POLYMAS_AI,
        }
        if s not in mapping:
            raise ValueError(f"Unknown course type: {s!r}")
        return mapping[s]


class WatchState(Enum):
    """视频观看进度状态枚举。

    在刷课过程中，需要跟踪每个视频的观看状态，以决定是否需要继续刷该视频。

    枚举值:
        NOT_STARTED: 尚未开始观看（值为 0，默认状态）
        IN_PROGRESS: 正在观看中（值为 1）
        COMPLETED: 已完成观看（值为 2）
    """
    NOT_STARTED = 0
    IN_PROGRESS = 1
    COMPLETED = 2


@dataclass
class Course:
    """课程基本信息，对应课程列表中的一条记录。

    每当从 API 获取课程列表时，每个课程都会生成一个 Course 实例。
    该类是系统中课程管理的核心数据结构，贯穿整个刷课流程。

    属性:
        id: 课程唯一标识（加密的 secret 或 courseId）。
        name: 课程名称。
        course_type: 课程类型，决定使用哪种 API 策略来处理。
        class_id: 班级 ID（部分课程需要，用于请求数据）。
        school_id: 学校 ID（部分课程需要）。
    """
    id: str
    name: str
    course_type: CourseType
    class_id: Optional[str] = None
    school_id: Optional[str] = None


@dataclass
class Video:
    """单个视频资源的信息。

    每个视频属于某个章节或课时，记录了视频的基本信息和学习进度状态。
    刷课时主要操作的对象就是 Video 实例。

    属性:
        video_id: 视频唯一标识。
        name: 视频名称/标题。
        duration: 视频总时长（秒），用于判断是否需要刷课。
        watch_state: 当前观看状态（未开始/进行中/已完成）。
        study_time: 已学习时长（秒）。
        chapter_id: 所属章节 ID。
        lesson_id: 所属课时 ID。
    """
    video_id: str
    name: str
    duration: int  # 视频时长，单位秒
    watch_state: WatchState = WatchState.NOT_STARTED
    study_time: int = 0
    chapter_id: Optional[str] = None
    lesson_id: Optional[str] = None


@dataclass
class Chapter:
    """章节（或文件夹），是课程内容的组织单元。

    章节采用树形结构组织，可以包含视频（videos）和子章节（children）。
    这种结构对应了智慧树上课程内容的层级关系。

    属性:
        id: 章节唯一标识。
        name: 章节名称。
        videos: 该章节下的视频列表。
        children: 该章节下的子章节列表（递归结构）。
    """
    id: str
    name: str
    videos: list[Video] = field(default_factory=list)
    children: list[Chapter] = field(default_factory=list)


@dataclass
class Resource:
    """AI 课程中知识点的学习资源。

    在 AI 课程中，每个知识点可能包含多种类型的学习资源：
    - 视频/PPT 类资源（resource_type=1）：需要观看或翻阅
    - 文本类资源（resource_type=2）：仅需阅读

    资源的分发类型（distribute_type）进一步区分了具体格式。

    属性:
        resource_id: 资源唯一标识。
        name: 资源名称。
        resource_type: 资源类型（1=视频/PPT, 2=文本）。
        distribute_type: 分发类型（1=文本, 3=视频, 4=PPT）。
        url: 资源访问 URL（可选）。
        file_id: 资源文件 ID（可选，用于 API 请求）。
        study_status: 学习状态（0=未完成, 1=已完成）。
    """
    resource_id: str
    name: str
    resource_type: int  # 资源类型：1=视频/PPT, 2=文本
    distribute_type: int  # 分发格式：1=文本, 3=视频, 4=PPT
    url: Optional[str] = None
    file_id: Optional[str] = None
    study_status: int = 0  # 学习状态：0=未完成, 1=已完成


@dataclass
class StudyProgress:
    """课程的整体学习进度统计。

    在刷课过程中实时更新，用于在终端显示进度条和统计信息，
    帮助用户了解当前刷课的完成情况。

    属性:
        total_videos: 课程视频总数。
        completed_videos: 已完成观看的视频数。
        total_exams: 课程考试总数。
        completed_exams: 已完成考试数。
        elapsed_seconds: 刷课已花费的实时时间（秒）。
    """
    total_videos: int = 0
    completed_videos: int = 0
    total_exams: int = 0
    completed_exams: int = 0
    elapsed_seconds: float = 0.0


@dataclass
class CourseContext:
    """刷课上下文 —— 聚合课程的所有相关数据。

    CourseContext 是刷课过程中的数据载体，它聚合了课程信息、章节结构、
    视频映射表、Cookie 和 HTTP 头等所有需要的数据，方便在不同的刷课
    策略（CourseFucker）之间传递，避免重复查询 API。

    属性:
        course: 课程基本信息（Course 实例）。
        chapters: 课程章节列表（树形结构）。
        videos: 视频 ID 到 Video 对象的映射字典（方便快速查找）。
        cookies: 当前会话的 Cookie（可选，部分策略需要携带）。
        headers: 当前会话的 HTTP 头（可选，部分策略需要携带）。
        fucked_time: 已经花费的刷课时间（秒）。
    """
    course: Course
    chapters: list[Chapter] = field(default_factory=list)
    videos: dict[str, Video] = field(default_factory=dict)
    cookies: Optional[dict] = None
    headers: Optional[dict] = None
    fucked_time: int = 0  # 已花费的刷课时间（单位：秒）
