"""
exam 模块 —— 考试作答引擎与答案策略

本模块提供了智慧树平台考试环节的完整自动化方案，涵盖：
  - 考试生命周期管理（打开试卷、获取题目、提交答卷）
  - 多种答案获取策略（缓存优先、AI 生成、随机兜底）
  - AI 答题引擎（支持 OpenAI 兼容接口和知到内置 AI）

典型调用流程：
  1. 创建 ExamContext 实例，传入 API 客户端和答案策略
  2. 调用 start() 方法执行完整考试流程
  3. 根据 ExamResult 判断是否通过
"""

from fuckzhs.exam.exam_ctx import ExamContext
from fuckzhs.exam.answer_strategy import (
    AnswerStrategy,
    CacheFirstStrategy,
    AIAnswerStrategy,
    RandomAnswerStrategy,
)
from fuckzhs.exam.ai_engine import AIEngine

__all__ = [
    "ExamContext",
    "AnswerStrategy",
    "CacheFirstStrategy",
    "AIAnswerStrategy",
    "RandomAnswerStrategy",
    "AIEngine",
]
