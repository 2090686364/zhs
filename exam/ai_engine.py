"""
AI 答题引擎模块

提供智能答题能力，支持两种 AI 引擎后端：
  1. OpenAI 兼容接口 —— 可接入任何兼容 OpenAI API 格式的大模型服务
  2. 知到内置 AI —— 智慧树平台的 ai-knowledge-map-platform 知识图谱 AI

答题流程：
  1. 根据题目信息构建提示词（Prompt），包含课程名称、题型、参考资料
  2. 调用对应的 AI 接口获取回答
  3. 解析 AI 返回的 JSON 格式答案，提取选项 ID

支持流式（Stream）和非流式两种调用方式，
包含自动重试机制和超长提示词的截断处理。
"""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import random
import re
import string
import time
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import requests
import tiktoken

from fuckzhs.models.exam import Question

logger = logging.getLogger(__name__)


class AIEngine:
    """AI 答题引擎。

    支持两种后端：
      - OpenAI 兼容 API（通过 base_url / api_key / model_name 配置）
      - 知到内置知识图谱 AI（use_zhidao=True，使用已登录的 session）

    通过统一的 answer() 接口屏蔽后端差异，外部调用无需关心具体实现。
    """

    def __init__(
        self,
        base_url: str = "",
        api_key: str = "",
        model_name: str = "gpt-4o",
        use_zhidao: bool = False,
        session: requests.Session | None = None,
        stream: bool = False,
        extra: dict[str, Any] | None = None,
    ) -> None:
        """初始化 AI 引擎。

        参数:
            base_url: OpenAI 兼容 API 的基础 URL（如 "https://api.openai.com/v1"）
            api_key: API 密钥
            model_name: 模型名称（如 "gpt-4o", "moonshot-v1-32k"）
            use_zhidao: 是否使用知到内置 AI（True 时忽略 base_url/api_key/model_name）
            session: 已登录的 requests Session（使用知到 AI 时需要传入已认证的 session）
            stream: 是否使用流式响应
            extra: 额外上下文信息，如课程名称（用于构建提示词）
        """
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model_name = model_name
        self._use_zhidao = use_zhidao
        self._stream = stream
        self._extra = extra or {}
        self._session = session or requests.Session()
        # 使用 tiktoken 计算 token 数量，用于提示词截断
        self._encoder = tiktoken.encoding_for_model("gpt-4")
        # 知到 AI 接口签名用的固定前缀
        self._prefix = "8ZflKEagfL"

    def answer(
        self,
        question: Question,
        reference_materials: list[dict] | None = None,
    ) -> list[int] | None:
        """生成题目的答案。

        内部流程：
          1. 构建提示词（含题目信息、选项、参考资料、答题要求）
          2. 如提示词超长则截断到 27900 token 以内
          3. 调用对应后端（OpenAI 或知到 AI）
          4. 解析返回内容，提取答案选项 ID 列表

        参数:
            question: 题目对象（含题干、选项列表、题型等）
            reference_materials: 参考资料列表（可选），用于提供知识背景

        返回:
            list[int] | None: 选中的选项 ID 列表，失败时返回 None
        """
        prompt = self._build_prompt(question, reference_materials or [])
        prompt = self._truncate(prompt)

        if self._use_zhidao:
            completion = self._zhidao_completion(prompt)
        else:
            completion = self._openai_completion(prompt)

        return self._parse_answer(completion)

    # ── 提示词模板 ──────────────────────────────────────────────────

    TYPE_NAMES = {1: "单选题", 2: "多选题", 14: "判断题"}

    def _build_prompt(
        self, question: Question, reference_materials: list[dict]
    ) -> str:
        """构建发送给 AI 的提示词。

        提示词包含以下部分：
          1. 参考资料（如果有的话，使用 markdown 代码块包裹）
          2. 背景设定（假设学生正在学习某课程）
          3. 主题和知识点信息（如果有的话）
          4. 答题要求（题型说明、输出格式要求）
          5. 题目内容和选项列表（JSON 格式）

        参数:
            question: 题目对象
            reference_materials: 参考资料列表

        返回:
            str: 完整的提示词文本
        """
        type_name = self.TYPE_NAMES.get(question.question_type, "未知题型")
        ref_text = ""
        if reference_materials:
            ref_text = "参考资料：\n" + "\n".join(
                f"```{m.get('name', '')}\n{m.get('content', '')}\n```"
                for m in reference_materials
                if m.get("content")
            )

        background = (
            f"假设你是一名学生，正在学习《{self._extra.get('courseName', '未知课程')}》。"
            "需要严格按照考试要求完成一道题目，否则无法及格。\n"
        )
        theme = (
            f"现在，你学习到了{self._extra.get('theme', '未知主题')}。\n"
            if "theme" in self._extra
            else ""
        )
        kp = (
            f"本次考察知识点为{self._extra.get('knowledgePoint', '未知知识点')}。\n"
            if "knowledgePoint" in self._extra
            else ""
        )

        answer_req = (
            f"本题为{type_name}，请从选项中选择"
            f"{'最合适的答案' if question.question_type == QuestionType.SINGLE_CHOICE else '所有正确的答案'}"
            "，回答放到markdown代码块中，例如：\n\n"
            "```answer\n"
            '[{"id": 652308395, "content": "<p>答案内容</p>"}]\n'
            "```\n"
            "答案必须为满足格式的json字符串(列表，单选也要是列表)，否则视为无效答案。"
        )

        choices_json = json.dumps(
            [{"id": o.id, "content": o.content} for o in question.options],
            ensure_ascii=False,
            indent=4,
        )

        return (
            ref_text
            + background
            + theme
            + kp
            + answer_req
            + f"\n\n题目：{question.content}\n\n"
            + f"选项：```choices\n{choices_json}\n```\n"
        )

    def _truncate(self, prompt: str) -> str:
        """当提示词超过 token 限制时进行截断。

        底层 LLM 通常有上下文窗口大小限制（如 32K tokens），
        当提示词超过 27900 token 时，截断末尾部分以留出足够的
        响应空间。

        参数:
            prompt: 原始提示词

        返回:
            str: 截断后的提示词
        """
        tokens = self._encoder.encode(prompt)
        if len(tokens) > 27900:
            tokens = tokens[-27900:]
            prompt = self._encoder.decode(tokens)
            logger.warning("Prompt truncated to %d tokens", len(tokens))
        return prompt

    # ── OpenAI 兼容接口调用 ─────────────────────────────────────────

    def _openai_completion(
        self, prompt: str, max_retries: int = 3, retry_delay: float = 1.0
    ) -> str:
        """调用 OpenAI 兼容的 API 获取回答。

        支持流式和非流式两种模式。
        具备自动重试机制，最多重试 3 次。

        参数:
            prompt: 用户提示词
            max_retries: 最大重试次数
            retry_delay: 重试间隔（秒）

        返回:
            str: AI 返回的文本内容

        抛出:
            Exception: 所有重试均失败时向上抛出异常
        """
        url = f"{self._base_url}/v1/chat/completions"
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._api_key}",
        }
        body = {
            "messages": [{"role": "user", "content": prompt}],
            "model": self._model_name,
            "stream": self._stream,
        }

        for attempt in range(max_retries):
            try:
                resp = requests.post(url, headers=headers, json=body, timeout=30, stream=self._stream)
                resp.raise_for_status()
                if self._stream:
                    return self._parse_stream(resp)
                data = resp.json()
                return data["choices"][0]["message"]["content"]
            except Exception as exc:
                logger.warning("OpenAI attempt %d failed: %s", attempt + 1, exc)
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                else:
                    raise

    # ── 知到内置 AI 调用 ────────────────────────────────────────────

    def _zhidao_completion(
        self, prompt: str, max_retries: int = 3, retry_delay: float = 1.0
    ) -> str:
        """调用知到内置的知识图谱 AI 获取回答。

        知到 AI 需要额外的签名流程（MD5 签名），
        使用 _zhidao_sign 方法进行请求签名。
        支持流式和非流式两种模式。

        参数:
            prompt: 用户提示词
            max_retries: 最大重试次数
            retry_delay: 重试间隔（秒）

        返回:
            str: AI 返回的文本内容

        抛出:
            Exception: 所有重试均失败时向上抛出异常
        """
        base_url = (
            "https://ai-knowledge-map-platform.zhihuishu.com"
            "/knowledgemap/gateway/t/qa/platform/stream"
        )
        body = {
            "messageList": [{"role": "user", "content": prompt}],
            "modelCode": "moonshot-v1-32k",
            "stream": self._stream,
        }
        url, body = self._zhidao_sign(base_url, body)

        for attempt in range(max_retries):
            try:
                resp = self._session.post(url, json=body, timeout=30, stream=self._stream)
                resp.raise_for_status()
                if self._stream:
                    return self._parse_stream(resp)
                # 非流式时，响应内容前面有 5 个字符的前缀，需要去掉
                result = json.loads(resp.text[5:])
                return result["choices"][0]["message"]["content"]
            except Exception as exc:
                logger.warning("Zhidao AI attempt %d failed: %s", attempt + 1, exc)
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                else:
                    raise

    def _zhidao_sign(self, url: str, data: dict) -> tuple[str, dict]:
        """为知到 AI 请求生成 MD5 签名。

        智慧树 API 的签名机制：
          1. 提取请求体中的关键字段（messageList、modelCode、sessionNid、stream）
          2. 拼接成固定格式的 JSON 字符串
          3. 添加固定前缀后进行 MD5 哈希
          4. 将签名结果作为 URL 参数 sign 附加到请求 URL 上

        参数:
            url: 原始请求 URL
            data: 请求体字典

        返回:
            tuple[str, dict]: (签名后的完整 URL, 原始请求体)
        """
        scheme, netloc, path, qs, frag = urlsplit(url)
        qp = dict(parse_qsl(qs))
        # 生成随机会话 ID（如果尚未设置）
        if "sessionNid" not in data:
            data["sessionNid"] = "chatcmpl-" + "".join(
                random.choices(string.ascii_lowercase + string.digits, k=24)
            )
        # 按固定顺序构造待签名字符串
        payload = json.dumps(
            {
                "messageList": "[object Object]",
                "modelCode": data.get("modelCode", ""),
                "sessionNid": data.get("sessionNid", ""),
                "stream": data.get("stream", False),
            },
            separators=(",", ":"),
        ).replace('"true"', "true").replace('"false"', "false")
        # 固定前缀 + payload 进行 MD5 签名
        signature = hashlib.md5((self._prefix + payload).encode("utf-8")).hexdigest()
        qp["sign"] = signature
        new_qs = urlencode(qp)
        signed_url = urlunsplit((scheme, netloc, path, new_qs, frag))
        return signed_url, data

    # ── 流式解析 ────────────────────────────────────────────────────

    @staticmethod
    def _parse_stream(response: requests.Response, aim_start: str = "```answer", aim_end: str = "```") -> str:
        """解析流式（SSE）响应。

        在流式模式下，AI 逐步返回内容片段。
        该方法持续接收数据，直到检测到完整的 ```answer``` 代码块，
        然后提前终止解析以提高效率。

        参数:
            response: 流式 HTTP 响应对象
            aim_start: 目标代码块的起始标记
            aim_end: 目标代码块的结束标记

        返回:
            str: 累积的完整响应文本
        """
        cache = ""
        for line in response.iter_lines():
            if not line:
                continue
            try:
                text = line.decode("utf-8")
                if text.startswith("data: "):
                    text = text[6:]
                json_data = json.loads(text)
                content = json_data.get("choices", [{}])[0].get("delta", {}).get("content", "")
                if content:
                    cache += content
                    if aim_start in cache and aim_end in cache:
                        return cache
            except Exception:
                continue
        return cache

    # ── 答案解析 ────────────────────────────────────────────────────

    @staticmethod
    def _parse_answer(completion: str) -> list[int] | None:
        """从 AI 返回的文本中提取答案选项 ID。

        期望 AI 以如下格式返回答案：
        ```answer
        [{"id": 12345, "content": "<p>答案A</p>"}]
        ```

        解析逻辑：
          1. 使用正则提取 ```answer ... ``` 代码块
          2. 尝试 JSON 解析
          3. JSON 失败时尝试 ast.literal_eval 解析
          4. 提取所有选项 ID 并返回

        参数:
            completion: AI 返回的完整文本

        返回:
            list[int] | None: 选项 ID 列表，解析失败时返回 None
        """
        match = re.search(r"```answer\n(.*?)\n```", completion, re.DOTALL)
        if not match:
            logger.warning("No ```answer``` block found in completion")
            return None
        raw = match.group(1).strip()
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            try:
                parsed = ast.literal_eval(raw)
            except (ValueError, SyntaxError):
                logger.warning("Cannot parse answer: %s", raw[:100])
                return None
        if not isinstance(parsed, list):
            logger.warning("Answer is not a list: %s", type(parsed))
            return None
        ids = []
        for item in parsed:
            if isinstance(item, dict) and "id" in item:
                ids.append(int(item["id"]))
            elif isinstance(item, (int, str)):
                ids.append(int(item))
        return ids or None
