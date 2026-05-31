"""
API 客户端抽象基类模块。

本模块定义了整个 API 层的两个核心抽象层级：

1. :class:`APIClient` —— 最顶层的抽象基类，采用"模板方法"设计模式，
   将 HTTP 请求的生命周期划分为 准备(_prepare_request) -> 发送(request) -> 解析(_parse_response)
   三个步骤。子类只需实现准备和解析两个抽象方法即可接入不同的 API 协议。

2. :class:`BaseZhihuishuClient` —— 智慧树系 API 的共享基类，
   统一处理智慧树平台常见的 ``{"code": ..., "message": ...}`` 响应格式
   和已知的错误码（如 -12 表示验证码错误）。

所有的 API 客户端类（hike）都必须先经过这里的抽象层，
以确保一致的错误处理和会话管理。
"""
from __future__ import annotations

import json
import logging
from abc import ABC, abstractmethod
from typing import Any

import requests

from fuckzhs.core.exceptions import APIError, CaptchaError
from fuckzhs.core.session import ManagedSession

# 获取当前模块的日志记录器，方便各客户端复用同一套日志配置
logger = logging.getLogger(__name__)


class APIClient(ABC):
    """
    API 客户端的抽象基类。

    采用"模板方法（Template Method）"设计模式，定义了调用远程 API 的标准流程：
    ``_prepare_request() -> request() -> _parse_response()``。

    子类必须实现两个抽象方法：
    - :meth:`_prepare_request`：负责加工请求参数（如添加签名、加密、补充时间戳等）
    - :meth:`_parse_response`：负责解析响应数据（如解密、校验错误码、提取数据字段等）

    Args:
        session: 一个 :class:`ManagedSession` 实例，用于管理 HTTP 会话和 Cookie。
    """

    def __init__(self, session: ManagedSession) -> None:
        # 保存会话实例，后续所有 HTTP 请求都通过它发送
        self._session = session

    # ── 模板方法核心 ──────────────────────────────────────────────────

    @abstractmethod
    def _prepare_request(
        self, method: str, url: str, data: dict[str, Any] | None = None
    ) -> tuple[str, dict[str, Any]]:
        """
        在请求发出前对 URL 和请求数据进行预处理。

        子类应在此方法中完成认证参数的注入（如签名、加密、添加 Token 等）。

        Args:
            method: HTTP 方法（GET / POST 等）。
            url: 请求的目标 URL。
            data: 请求的业务数据字典。

        Returns:
            (url, kwargs) 元组，其中 kwargs 将直接解包传给
            ``requests.Session.request()``（如 params、data、json 等参数）。
        """

    @abstractmethod
    def _parse_response(self, resp: requests.Response) -> Any:
        """
        解析（并可能解密/解包）API 返回的原始响应。

        子类应在此方法中统一处理错误码判断、数据解密、字段提取等逻辑。
        遇到业务层面的错误时应主动抛出 :class:`APIError` 或 :class:`CaptchaError`。

        Args:
            resp: requests 库的原始响应对象。

        Returns:
            解析后的业务数据，具体类型由子类决定。
        """

    def request(
        self, method: str, url: str, data: dict[str, Any] | None = None
    ) -> Any:
        """
        发送一个经过预处理的 HTTP 请求，并返回解析后的结果。

        这是模板方法的核心骨架：先准备、再发送、最后解析。
        子类通常不需要重写此方法，而是通过实现上述两个抽象方法来定制行为。

        Args:
            method: HTTP 方法。
            url: 请求 URL。
            data: 业务数据。

        Returns:
            从 :meth:`_parse_response` 返回的解析结果。
        """
        # 第一步：调用子类的准备逻辑，加工 URL 和请求参数
        url, kwargs = self._prepare_request(method, url, data)
        # 第二步：通过托管会话发送实际的 HTTP 请求
        resp = self._session.request(method, url, **kwargs)
        # 第三步：调用子类的解析逻辑，处理响应数据
        return self._parse_response(resp)

    def get(self, url: str, data: dict[str, Any] | None = None) -> Any:
        """便捷方法：发送 GET 请求。"""
        return self.request("GET", url, data)

    def post(self, url: str, data: dict[str, Any] | None = None) -> Any:
        """便捷方法：发送 POST 请求。"""
        return self.request("POST", url, data)


class BaseZhihuishuClient(APIClient):
    """
    智慧树系 API 的共享基类。

    智慧树下的大部分 API（如 studyservice-api、hikeservice、kg-ai-run）
    都使用相同的 ``{"code": ..., "message": ..., "data": ...}`` 响应格式。
    本基类统一处理了这类响应的错误码校验逻辑，减少子类的重复代码。

    已知的错误码：
    - 0 或 200：业务成功
    - -12：触发人机验证（Captcha），此时抛出 :class:`CaptchaError`
    - 其他非预期码：抛出 :class:`APIError`
    """

    # 智慧树 API 约定中表示"成功"的状态码列表
    EXPECTED_OK_CODES: tuple[int, ...] = (0, 200)

    def _parse_response(self, resp: requests.Response) -> Any:
        """
        解析智慧树标准响应格式。

        步骤：
        1. 将响应体解析为 JSON
        2. 如果是字典类型，检查 ``code`` 字段是否在预期成功码中
        3. 若 code 不在成功范围内，根据具体值抛出相应的异常

        Args:
            resp: requests 原始响应对象。

        Returns:
            解析后的 JSON 主体（字典或原始非字典类型）。

        Raises:
            CaptchaError: 当 code == -12 时，表示触发了验证码。
            APIError: 其他非预期状态码。
        """
        # 将 HTTP 响应体解析为 Python 字典/列表
        body = resp.json()
        # 如果返回的不是字典（比如是列表或原始字符串），直接返回不做校验
        if not isinstance(body, dict):
            return body
        # 取出响应中的业务状态码
        code = body.get("code")
        if code is not None and code not in self.EXPECTED_OK_CODES:
            # 构造错误信息：优先取 message 字段，否则用整个 body 的 JSON 字符串
            msg = body.get("message") or json.dumps(body, ensure_ascii=False)
            logger.error("API error %s: %s", code, msg)
            if code == -12:
                # 状态码 -12 表示触发人机验证，需要特殊处理
                raise CaptchaError(msg)
            # 其他错误码统一走 APIError
            raise APIError(f"[{code}] {msg}")
        return body

    def _check_response(self, body: dict[str, Any], ok_code: int = 200) -> dict[str, Any]:
        """
        便捷工具方法：手动校验响应的业务状态码。

        与 _parse_response 不同，此方法不处理 JSON 解析，而是直接检查
        已解析好的字典。在某些场景下，子类可能需要先解密数据再校验，
        这时就可以手动调用此方法。

        Args:
            body: 已解析的响应字典。
            ok_code: 期望的成功状态码，默认 200。

        Returns:
            传入的 body 本身（便于链式调用）。

        Raises:
            CaptchaError: 当 code == -12 时。
            APIError: 其他非预期状态码。
        """
        # 从响应中获取业务状态码（兼容 code 和 status 两种字段名）
        code = body.get("code") or body.get("status")
        if code is not None and int(code) != ok_code:
            msg = body.get("message") or json.dumps(body, ensure_ascii=False)
            if int(code) == -12:
                raise CaptchaError(msg)
            raise APIError(f"[{code}] {msg}")
        return body
