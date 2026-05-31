"""
考试与题目数据模型 —— 定义考试相关的所有数据结构。

本模块定义了智慧树平台考试系统的数据模型，覆盖从获取题目到
提交答案的完整流程：

- QuestionType：题目类型枚举（单选题、多选题、判断题）
- Option：题目的单个选项
- Question：完整的题目（包含选项列表）
- QuestionResult：单道题的答题结果记录
- ExamResult：整个考试的结果汇总

这些模型在考试模块（fuckzhs.exam）中被广泛使用，用于承载
考试 API 的请求和响应数据。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from typing import Optional


class QuestionType(IntEnum):
    """题目类型枚举。

    智慧树考试系统使用数字标识题目类型：
    - SINGLE_CHOICE (1): 单选题，只有一个正确答案
    - MULTIPLE_CHOICE (2): 多选题，有多个正确答案
    - JUDGEMENT (14): 判断题，答案为对或错

    不同类型的题目在答题策略和计分方式上有所不同。
    """
    SINGLE_CHOICE = 1       # 单选题
    MULTIPLE_CHOICE = 2     # 多选题
    JUDGEMENT = 14          # 判断题


@dataclass
class Option:
    """题目的一个选项。

    每个 Option 对应题目中的一个可选答案。对于单选题通常有 4 个选项，
    多选题可能更多，判断题则固定为"对/错"两个选项。

    属性:
        id: 选项的唯一标识（在智慧树系统中用于提交答案）。
        content: 选项的文本内容（HTML 格式，可能包含图片等富文本）。
        is_correct: 是否为正确答案（None 表示未知，通常在答题前不知道答案）。
    """
    id: int
    content: str
    is_correct: Optional[bool] = None  # None 表示未知，答题前通常不知道


@dataclass
class Question:
    """完整的题目数据结构。

    一道题目包含题干、选项列表和题目类型信息。在自动答题流程中，
    系统会根据 Question 的题目类型和选项信息，结合答案引擎（AI/缓存/随机）
    来确定应选择的答案。

    属性:
        id: 题目的唯一标识。
        content: 题干的 HTML 内容。
        question_type: 题目类型（单选/多选/判断）。
        options: 选项列表。
        version: 题目版本号（部分 API 需要携带，用于确认题目版本）。
    """
    id: int
    content: str
    question_type: QuestionType
    options: list[Option] = field(default_factory=list)
    version: int = 1


@dataclass
class QuestionResult:
    """单道题的答题结果记录。

    用于追踪每道题的答题情况，包括用户的答案是否正确、实际选择的答案、
    正确答案是什么，以及答案的来源（缓存、AI 或随机猜测）。
    这些信息在考试结束后可用于评估答题质量和调试。

    属性:
        question_id: 题目 ID。
        correct: 是否正确。
        selected_answer: 用户选择的答案（通常是选项 ID 的字符串表示）。
        correct_answer: 标准答案（选项 ID 的字符串表示）。
        source: 答案来源（cached=缓存/AI=AI 引擎/random=随机猜测）。
    """
    question_id: int
    correct: bool
    selected_answer: str
    correct_answer: str
    source: str = "unknown"  # 答案来源："cached" / "AI" / "random"


@dataclass
class ExamResult:
    """整场考试的结果汇总。

    在考试提交后创建，用于记录考试的整体表现和每道题的详情。
    上层模块（如 UI 显示）可以基于此数据展示考试结果。

    属性:
        success: 考试是否成功提交（不一定等于通过，只是提交状态）。
        correct: 答对的题目数。
        total: 总题目数。
        details: 每道题的答题详情列表。
    """
    success: bool
    correct: int
    total: int
    details: list[QuestionResult] = field(default_factory=list)
