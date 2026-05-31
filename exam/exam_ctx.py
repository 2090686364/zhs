"""
考试生命周期管理模块

管理智慧树平台一次完整考试的整个生命周期，包括：
  1. 打开试卷（openExam）
  2. 获取试题列表（getExamSheetInfo）
  3. 逐题获取题目内容（getExamQuestionInfo）
  4. 使用答案策略获取答案并提交（saveAnswer）
  5. 提交整张试卷（submit）
  6. 批改并缓存正确答案
  7. 心跳保活（updateUserUsedTime）

使用 ExamContext 上下文对象封装所有考试操作，
通过 start() 方法统一对外暴露，返回 ExamResult 结果。
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from fuckzhs.core.crypto import EXAM_KEY
from fuckzhs.core.exceptions import ExamError
from fuckzhs.core.progress import progress_bar
from fuckzhs.exam.answer_strategy import (
    AnswerStrategy,
    CacheFirstStrategy,
    AIAnswerStrategy,
    RandomAnswerStrategy,
)
from fuckzhs.exam.ai_engine import AIEngine
from fuckzhs.models.exam import ExamResult, Question, QuestionResult, QuestionType, Option

logger = logging.getLogger(__name__)


class ExamContext:
    """考试上下文管理器 —— 管理一次考试的完整生命周期。

    典型调用流程::

        ctx = ExamContext(api, answer_strategy, config)
        result = ctx.start(
            exam_test_id=...,
            exam_paper_id=...,
            knowledge_id=...,
            course_id=...,
            reference_materials=[...],
        )

    ExamResult 包含是否成功、正确数/总数以及每题详细结果。
    答完全部题目后，会自动批改并在本地缓存正确答案。
    """

    def __init__(self, api, answer_strategy: AnswerStrategy, config: Any = None) -> None:
        """初始化考试上下文。

        参数:
            api: API 客户端，用于发送考试相关的 HTTP 请求
            answer_strategy: 答案获取策略（如 CacheFirstStrategy）
            config: 应用配置（用于控制进度条显示等）
        """
        self._exam_api = api
        self._strategy = answer_strategy
        self._config = config

        # 以下属性在 open_exam 时设置
        self._exam_test_id: int | None = None
        self._exam_paper_id: int | None = None
        self._knowledge_id: int | None = None
        self._course_id: int | None = None

        self._stopped = False
        self._time_update_index = 0

    def start(self, exam_test_id, exam_paper_id, knowledge_id, course_id,
              reference_materials: list | None = None) -> ExamResult:
        """执行完整的考试流程。

        流程步骤：
          1. 打开试卷（openExam API）
          2. 启动心跳线程，维持考试会话活跃
          3. 获取试题列表
          4. 逐题获取题目详情、获取答案、提交答案
          5. 提交整张试卷
          6. 逐题获取批改结果、缓存正确答案
          7. 统计正确率并返回 ExamResult

        参数:
            exam_test_id: 考试测试 ID
            exam_paper_id: 考试试卷 ID
            knowledge_id: 知识点 ID
            course_id: 课程 ID
            reference_materials: 参考资料列表（传递给答案策略）

        返回:
            ExamResult: 考试结果（是否通过、正确数/总数、每题详情）
        """
        self._exam_test_id = exam_test_id
        self._exam_paper_id = exam_paper_id
        self._knowledge_id = knowledge_id
        self._course_id = course_id

        # 第一步：打开试卷
        self._open_exam()
        # 启动后台心跳线程，防止考试会话超时
        heart = threading.Thread(target=self._heartbeat, daemon=True)

        # 第二步：获取试题列表
        sheet = self._get_sheet()
        if not sheet:
            raise ExamError("Exam sheet is empty")

        total = len(sheet)
        details: list[QuestionResult] = []

        # 第三步：逐题作答
        for idx, q_dict in enumerate(sheet):
            qid = q_dict["questionId"]
            version = q_dict.get("version", 1)
            content = self._get_question_content(qid, version)
            if not content:
                continue

            question = self._dict_to_question(content, version)
            answer_ids, source = self._get_answer(question)

            if answer_ids:
                self._save_answer(qid, answer_ids)

            progress_bar(idx + 1, total, "fucking exam", f"({idx+1}/{total}) {source}",
                         enabled=self._config and getattr(self._config, 'progressbar_view', True))

            details.append(QuestionResult(
                question_id=qid,
                correct=False,  # 临时标记，后续批改会更新
                selected_answer="#@#".join(str(a) for a in (answer_ids or [])),
                correct_answer="",
                source=source,
            ))

        # 第四步：提交试卷
        self._submit()
        self._stopped = True

        # 第五步：批改并缓存正确答案
        correct_count = 0
        for i, q_dict in enumerate(sheet):
            qid = q_dict["questionId"]
            version = q_dict.get("version", 1)
            content = self._get_question_content(qid, version)
            if not content:
                continue

            # 解析批改结果
            result = content.get("userAnswerVo") or []
            is_correct = bool(result and result[0].get("isCorrect") == 1)
            correct_ans = [
                {"id": o["id"], "content": o["content"]}
                for o in content.get("optionVos", [])
                if o.get("isCorrect") == 1
            ]
            answer_str = "#@#".join(str(o["id"]) for o in correct_ans)
            answer_content = "\n".join(o["content"] for o in correct_ans)

            if is_correct:
                correct_count += 1

            # 更新题目结果详情
            details[i].correct = is_correct
            details[i].correct_answer = answer_str

            # 将正确答案存入本地缓存，供后续复用
            question = self._dict_to_question(content, version)
            self._strategy.save_correct_answer(question, answer_str, answer_content)

        success = correct_count == total
        logger.info("Exam %s: %d/%d correct", exam_test_id, correct_count, total)
        return ExamResult(success=success, correct=correct_count, total=total, details=details)

    # ── 内部方法 ────────────────────────────────────────────────────

    def _open_exam(self, tried: int = 0) -> None:
        """打开考试试卷。

        调用智慧树 openExam 接口，通知服务端开始考试。
        如果请求失败会最多重试 3 次。

        参数:
            tried: 当前已重试次数（内部递归使用）

        抛出:
            ExamError: 3 次重试后仍失败时抛出
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/exam/user/openExam"
        data = {
            "examTestId": self._exam_test_id,
            "examPaperId": self._exam_paper_id,
            "courseId": self._course_id,
        }
        try:
            self._encrypted_api().post(url, data)
        except Exception as exc:
            if tried < 3:
                logger.warning("openExam failed, retry %d", tried)
                time.sleep(1)
                return self._open_exam(tried + 1)
            raise ExamError(f"openExam failed: {exc}") from exc

    def _get_sheet(self, tried: int = 0) -> list[dict] | None:
        """获取考试试题列表。

        返回的 sheet 包含试卷中所有题目的 ID 和版本号，
        后续通过 get_question_content 逐题获取详细内容。

        参数:
            tried: 当前已重试次数

        返回:
            list[dict] | None: 试题字典列表，获取失败时返回 None

        抛出:
            ExamError: 3 次重试后仍失败时抛出
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/exam/user/getExamSheetInfo"
        data = {"examTestId": self._exam_test_id, "examPaperId": self._exam_paper_id}
        try:
            body = self._encrypted_api().get(url, data)
            return body.get("data", {}).get("partSheetVos", [{}])[0].get("questionSheetVos", [])
        except Exception as exc:
            if tried < 3:
                return self._get_sheet(tried + 1)
            raise ExamError(f"getExamSheetInfo failed: {exc}") from exc

    def _get_question_content(self, qid: int, version: int, tried: int = 0) -> dict | None:
        """获取单个题目的详细内容。

        包括题干、选项列表、已提交的答案等完整信息。
        提交试卷后再次调用此接口可获取批改结果（userAnswerVo 中的 isCorrect 字段）。

        参数:
            qid: 题目 ID
            version: 题目版本号
            tried: 当前已重试次数

        返回:
            dict | None: 题目详细内容字典，获取失败时返回 None
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/question/getExamQuestionInfo"
        data = {
            "examTestId": self._exam_test_id,
            "examPaperId": self._exam_paper_id,
            "questionId": qid,
            "version": version,
        }
        try:
            body = self._encrypted_api().get(url, data)
            return body.get("data")
        except Exception as exc:
            if tried < 3:
                return self._get_question_content(qid, version, tried + 1)
            logger.error("getQuestionContent failed: %s", exc)
            return None

    def _save_answer(self, qid: int, answer_ids: list[int]) -> None:
        """提交单道题目的答案到服务器。

        将选中的选项 ID 以 "#@#" 分隔拼接为字符串提交。
        智慧树的 answer 接口接受此格式的答案数据。

        参数:
            qid: 题目 ID
            answer_ids: 选中的选项 ID 列表
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/answer/saveAnswer"
        data = {
            "recruitId": self._course_id,
            "examTestId": self._exam_test_id,
            "examPaperId": self._exam_paper_id,
            "questionId": qid,
            "dataVos": None,
            "answer": "#@#".join(str(a) for a in answer_ids),
        }
        try:
            self._encrypted_api().post(url, data)
        except Exception as exc:
            logger.error("saveAnswer failed: %s", exc)

    def _submit(self, tried: int = 0) -> None:
        """提交整张考试试卷。

        所有题目都作答完毕后，调用 submit 接口正式交卷。
        交卷后服务器会进行批改并返回每个题目的正确/错误状态。

        参数:
            tried: 当前已重试次数
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/exam/user/submit"
        data = {
            "examTestId": self._exam_test_id,
            "courseId": self._course_id,
            "courseType": 8,
            "examPaperId": self._exam_paper_id,
            "aiKnlowledgeId": self._knowledge_id,
        }
        try:
            self._encrypted_api().post(url, data)
        except Exception as exc:
            if tried < 3:
                return self._submit(tried + 1)
            logger.error("submitExam failed: %s", exc)
        finally:
            self._stopped = True

    def _heartbeat(self, interval: int = 10) -> None:
        """后台心跳线程，定期向服务器发送心跳包维持考试会话活跃。

        智慧树考试有时效限制，如果长时间不操作可能被服务端判定超时。
        此方法在后台每 interval 秒发送一次 updateUserUsedTime 请求，
        模拟用户正在答题的行为。

        参数:
            interval: 心跳间隔（秒），默认 10 秒
        """
        url = "https://studentexamtest.zhihuishu.com/gateway/t/v1/exam/user/updateUserUsedTime"
        data = {
            "examTestId": self._exam_test_id,
            "examPaperId": self._exam_paper_id,
            "heartbeatTime": interval,
        }
        while not self._stopped:
            time.sleep(interval)
            try:
                self._encrypted_api().post(url, data)
                self._time_update_index += 1
                # 每 10 次心跳记录一次日志，避免日志过于频繁
                if self._time_update_index % 10 == 0:
                    logger.info("Exam %s heartbeat #%d", self._exam_test_id, self._time_update_index)
            except Exception as exc:
                logger.warning("heartbeat failed: %s", exc)

    def _encrypted_api(self):
        """获取加密 API 客户端实例。

        当前直接返回原始 API 客户端，
        后续可在此处添加请求级别的加密/签名处理。

        返回:
            加密 API 客户端实例
        """
        return self._exam_api

    # ── 辅助方法 ────────────────────────────────────────────────────

    @staticmethod
    def _dict_to_question(d: dict, version: int = 1) -> Question:
        """将 API 返回的题目字典转换为 Question 领域对象。

        处理字段映射：
          - id -> Question.id
          - content -> Question.content
          - questionType -> Question.question_type（映射为 QuestionType 枚举）
          - optionVos -> Question.options（映射为 Option 对象列表）

        参数:
            d: API 返回的题目原始字典
            version: 题目版本号

        返回:
            Question: 转换后的题目领域对象
        """
        return Question(
            id=d.get("id", 0),
            content=d.get("content", ""),
            question_type=QuestionType(d.get("questionType", 1)),
            options=[
                Option(id=opt["id"], content=opt.get("content", ""))
                for opt in d.get("optionVos", [])
                if "id" in opt and "content" in opt
            ],
            version=version,
        )

    def _get_answer(self, question: Question) -> tuple[list[int] | None, str]:
        """为指定题目获取答案。

        如果题目选项少于 2 个（如判断题只有 1 个选项的特殊情况），
        直接返回唯一选项作为答案，不经过策略链。

        否则，委托给答案策略链（Cache → AI → Random）获取答案。

        参数:
            question: 题目对象

        返回:
            tuple[list[int] | None, str]: (选项 ID 列表, 来源标签)
                来源标签可能为 "auto"（自动识别）、"cached"、"AI"、"random"
        """
        if len(question.options) < 2:
            # 只有一个选项时，直接选中（无需策略判断）
            return [question.options[0].id], "auto"
        result = self._strategy.get_answer(question)
        if result:
            return result
        # 所有策略都失败时，使用随机作为最终兜底
        return RandomAnswerStrategy().get_answer(question)
