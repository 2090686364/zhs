"""
答案获取策略模块 —— 责任链模式实现

定义答案获取的策略接口和多种策略实现，按以下优先级链式调用：
  1. CacheFirstStrategy —— 优先从本地磁盘缓存中查找已有正确答案
  2. AIAnswerStrategy   —— 缓存未命中时，使用 AI 引擎生成答案
  3. RandomAnswerStrategy —— AI 失败时的随机兜底方案

所有策略实现统一的 AnswerStrategy 接口，可以灵活组合和扩展。
缓存数据持久化到磁盘，可在多次刷课会话间复用，提高效率。
"""
from __future__ import annotations

import json
import logging
import os
import time
from abc import ABC, abstractmethod
from random import randint, sample
from typing import Any, Optional

from fuckzhs.models.exam import Question, Option, QuestionType
from fuckzhs.utils.helpers import get_real_path

logger = logging.getLogger(__name__)


class AnswerStrategy(ABC):
    """答案获取策略的抽象接口。

    所有答案策略实现都必须提供 get_answer() 方法，
    返回 (选项ID列表, 来源标签) 二元组。

    来源标签用于日志记录，区分答案是来自缓存、AI 还是随机。
    """

    @abstractmethod
    def get_answer(self, question: Question) -> tuple[list[int], str] | None:
        """获取指定题目的答案。

        参数:
            question: 待回答的题目对象

        返回:
            tuple[list[int], str] | None:
                (选中的选项 ID 列表, 答案来源标签)
                如果无法提供答案则返回 None
        """


class RandomAnswerStrategy(AnswerStrategy):
    """随机答案策略 —— 兜底方案。

    当所有其他策略都无法提供答案时使用。
    单选选 1 个选项，多选选 2 个选项。
    这是保证刷课流程不被卡住的最后防线。
    """

    def get_answer(self, question: Question) -> tuple[list[int], str]:
        """随机选择指定数量的选项作为答案。

        单选题选择 1 个选项，多选题选择 2 个选项。
        如果选项少于目标数量，则全选。

        参数:
            question: 题目对象

        返回:
            tuple[list[int], str]: (随机选择的选项 ID 列表, "random")
        """
        n = 1 if question.question_type == QuestionType.SINGLE_CHOICE else 2
        n = min(n, len(question.options))
        chosen = sample(question.options, n)
        return [opt.id for opt in chosen], "random"


class AIAnswerStrategy(AnswerStrategy):
    """AI 答案策略 —— 使用 AI 引擎智能作答。

    将题目信息（含选项和参考资料）发送给 AI 引擎，
    由 AI 分析后返回最可能的正确答案。
    """

    def __init__(self, ai_engine, reference_materials: list[dict] | None = None) -> None:
        """初始化 AI 答案策略。

        参数:
            ai_engine: AIEngine 实例，用于调用 AI 获取答案
            reference_materials: 参考资料列表（如 PPT 内容、课程文档等）
        """
        self._engine = ai_engine
        self._reference = reference_materials or []

    def get_answer(self, question: Question) -> tuple[list[int], str] | None:
        """使用 AI 引擎生成答案。

        如果 AI 引擎调用失败或返回空结果，返回 None
        让上层策略（随机）接管。

        参数:
            question: 题目对象

        返回:
            tuple[list[int], str] | None: (选项 ID 列表, "AI") 或 None
        """
        try:
            result = self._engine.answer(question, self._reference)
            if result:
                return result, "AI"
        except Exception as exc:
            logger.warning("AI answer failed: %s", exc)
        return None


class CacheFirstStrategy(AnswerStrategy):
    """缓存优先答案策略 —— 最外层策略。

    优先从本地磁盘缓存中查找题目的正确答案，减少对 AI 接口的调用。
    查找逻辑：
      1. 使用 "题目ID_版本号" 作为键在缓存中查找
      2. 找到且缓存数据有效时，直接返回缓存答案
      3. 未命中时，委托给下一级策略（AI 或随机）
    答完题后，如果从服务端获取到正确答案，将自动缓存供后续复用。

    缓存存储在磁盘的 aiexamAnswer/{课程ID} 目录下，
    以 JSON 格式持久化，可在多次刷课间共享。
    """

    def __init__(
        self,
        course_id: str,
        next_strategy: AnswerStrategy,
        cache_dir: str = "aiexamAnswer",
    ) -> None:
        """初始化缓存优先策略。

        参数:
            course_id: 课程 ID，用于区分不同课程的缓存
            next_strategy: 下级策略（AI 策略或随机策略），缓存未命中时委托
            cache_dir: 缓存根目录，默认为 "aiexamAnswer"
        """
        self._course_id = str(course_id)
        self._next = next_strategy
        self._cache_dir = get_real_path(cache_dir)
        self._cache: dict[str, dict] = {}
        self._all_cache: dict[str, dict] = {}
        self._load_cache()

    # ── 公开接口 ────────────────────────────────────────────────────

    def get_answer(self, question: Question) -> tuple[list[int], str] | None:
        """获取题目答案（优先查缓存）。

        缓存键规则：
          - 版本号 > 1 时："{question_id}_{version}"
          - 版本号 <= 1 时：仅使用 "question_id"
        缓存中的答案以 "#@#" 分隔多个选项 ID。

        参数:
            question: 题目对象

        返回:
            tuple[list[int], str] | None: (选项 ID 列表, 来源标签) 或 None
        """
        qid = str(question.id)
        ver = question.version

        # 在全局缓存中查找
        cached = self._all_cache.get(f"{qid}_{ver}" if ver > 1 else qid)
        if cached and cached.get("answer"):
            time.sleep(randint(3, 5))
            answer_ids = [int(x) for x in cached["answer"].split("#@#") if x]
            if answer_ids:
                return answer_ids, "cached"

        # 缓存未命中，委托给下级策略
        result = self._next.get_answer(question)
        return result

    def save_correct_answer(
        self, question: Question, correct_answer_str: str, correct_content: str
    ) -> None:
        """保存经验证的正确答案到缓存中。

        在考试批改后调用，将服务端返回的正确答案存入缓存，
        以便下次遇到相同题目时直接使用。

        参数:
            question: 题目对象
            correct_answer_str: correct_answer_str: 以 "#@#" 分隔的正确答案 ID 字符串
            correct_content: 正确答案的内容文本
        """
        qid = str(question.id)
        ver = question.version
        key = f"{qid}_{ver}" if ver > 1 else qid
        entry = {
            "version": ver,
            "question": question.content,
            "answer": correct_answer_str,
            "answer_content": correct_content,
        }
        self._cache[key] = entry
        self._all_cache[key] = entry
        self._flush()

    # ── 内部方法 ────────────────────────────────────────────────────

    def _load_cache(self) -> None:
        """从磁盘加载所有已有的答案缓存。

        扫描 aiexamAnswer/{course_id} 目录下的 JSON 文件：
          - 所有以 .json 结尾的文件（除 data.json）
          - 以及 data.json 自身
        将缓存的题目答案加载到 _all_cache 字典中。
        """
        course_dir = os.path.join(self._cache_dir, self._course_id)
        if not os.path.isdir(course_dir):
            return
        # 加载所有单次考试的 JSON 文件
        for fname in os.listdir(course_dir):
            if not fname.endswith(".json") or fname == "data.json":
                continue
            fpath = os.path.join(course_dir, fname)
            try:
                with open(fpath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for k, v in data.items():
                        self._all_cache[k] = v
            except Exception:
                continue
        # 加载全局 data.json（所有考试的缓存汇总）
        data_path = os.path.join(course_dir, "data.json")
        if os.path.exists(data_path):
            try:
                with open(data_path, "r", encoding="utf-8") as f:
                    self._all_cache.update(json.load(f))
            except Exception:
                pass

    def _flush(self) -> None:
        """将当前缓存的正确答案写入磁盘。

        所有缓存统一写入 aiexamAnswer/{course_id}/data.json 文件，
        确保下次刷课时可以直接读取使用。
        """
        course_dir = os.path.join(self._cache_dir, self._course_id)
        os.makedirs(course_dir, exist_ok=True)
        # 全部写入 data.json（跨考试共享缓存）
        data_path = os.path.join(course_dir, "data.json")
        try:
            with open(data_path, "w", encoding="utf-8") as f:
                json.dump(self._all_cache, f, ensure_ascii=False, indent=4)
        except Exception as exc:
            logger.warning("Failed to write answer cache: %s", exc)
