"""
智慧树 Hike（hikeservice.zhihuishu.com）子系统 API 客户端。

Hike 子系统主要负责智慧树的" hike 教学"相关功能，包括：
- 我的课程列表获取（hikeservice）
- 学习资源目录树查询（studyresources）
- 视频文件播放地址获取（studyresources）
- 学习记录保存与进度同步（hike-teaching）

技术特点：
- 请求使用 URL 查询参数传递（而非 JSON body）
- 使用 MD5 签名机制对参数进行签名验证（通过 :func:`sign` 工具函数）
- 每次请求自动添加一个毫秒级时间戳参数 ``_``（防缓存）
- 响应为标准 JSON 格式
- 不使用 AES 加密（与旧版 API 不同）
"""
from __future__ import annotations

import logging
import time
from typing import Any

import requests

from fuckzhs.api.base import BaseZhihuishuClient
from fuckzhs.utils.sign import sign

logger = logging.getLogger(__name__)


class HikeAPIClient(BaseZhihuishuClient):
    """
    Hike 子系统的 API 客户端。

    本类封装了 hikeservice、studyresources、hike-teaching 等多个
    关联域名的接口调用。所有请求都通过 URL 参数传递数据，
    部分操作（如保存学习记录）需要使用 MD5 签名。

    签名机制说明：
    - 将请求参数字典按键名排序后拼接为字符串
    - 使用 MD5 算法对拼接后的字符串计算摘要
    - 将摘要作为 ``signature`` 参数附加到请求中

    Args:
        session: 托管会话实例（需已包含智慧树的 CAS 登录 Cookie）。
        uuid: 用户 UUID，从 Cookie 中提取。用于请求签名。
              如果为 None，则签名时使用空字符串。
    """

    def __init__(self, session, uuid: str | None = None) -> None:
        super().__init__(session)
        self._uuid = uuid or self._extract_uuid()

    def _extract_uuid(self) -> str:
        """从 session cookies 的 CASLOGC 中提取用户 uuid。"""
        try:
            from json import loads
            from urllib.parse import unquote_plus

            flat = self._session.session.cookies.get_dict()
            cas = flat.get("CASLOGC") or flat.get("cas_log_c", "")
            if cas:
                return str(loads(unquote_plus(cas)).get("uuid", ""))
        except Exception:
            pass
        return ""

    @property
    def uuid(self) -> str:
        """获取当前 uuid，如果为空则尝试从 session 中重新提取。"""
        if not self._uuid:
            self._uuid = self._extract_uuid()
        return self._uuid or ""

    # ── 父类抽象方法重写 ──────────────────────────────────────────────

    def _prepare_request(
        self, method: str, url: str, data: dict[str, Any] | None = None
    ) -> tuple[str, dict[str, Any]]:
        """
        准备 Hike 风格的 URL 参数请求。

        处理逻辑：
        1. 如果 data 为空，直接返回（无参数请求）
        2. 在参数中自动添加一个 ``_`` 字段，值为当前时间的毫秒级时间戳
           （用于防止浏览器/CDN 缓存，模拟实时性）
        3. 根据 HTTP 方法决定参数传递方式：
           - POST：放在 ``data`` 中（表单编码）
           - GET：放在 ``params`` 中（URL 查询参数）

        Args:
            method: HTTP 方法。
            url: 请求 URL。
            data: 业务数据字典。

        Returns:
            (url, kwargs) 元组。
        """
        if data is None:
            return url, {}

        # 复制参数，避免修改原始字典
        params = dict(data)
        # 自动添加时间戳参数（如果调用方没有手动加）
        if "_" not in params:
            params["_"] = int(time.time() * 1000)

        # 根据 HTTP 方法决定参数的传递方式
        kwargs: dict[str, Any] = {}
        if method.upper() == "POST":
            # POST 请求：参数以表单形式放在请求体中
            kwargs["data"] = params
        else:
            # GET 请求：参数附加在 URL 查询字符串中
            kwargs["params"] = params
        return url, kwargs

    def _parse_response(self, resp: requests.Response) -> dict[str, Any]:
        """
        响应解析：Hike 接口返回标准 JSON，直接解析。

        注意：此处直接调用 ``resp.json()``，没有像父类那样检查
        ``code`` 字段。这是因为部分 Hike 接口的响应格式不统一，
        有的使用 ``rt`` 字段表示结果，有的使用标准 ``code``/``message`` 格式。
        因此将解析工作留给调用方自行处理。

        Args:
            resp: requests 原始响应对象。

        Returns:
            解析后的 JSON 字典。
        """
        body = resp.json()
        return body

    # ── 签名辅助方法 ──────────────────────────────────────────────────

    def _signed_params(
        self,
        course_id: str,
        file_id: str,
        study_total_time: int,
        start_watch_time: int,
        end_watch_time: int,
        start_date: int,
        end_date: int,
    ) -> dict[str, str]:
        """构建带 MD5 签名的请求参数。

        参照旧版 fucker.py 的 saveStuStudyRecord 逻辑：
        1. 构建 camelCase 参数字典（与旧版完全一致）
        2. 所有值转 str
        3. 调用 sign() 生成 MD5 签名

        Returns:
            包含所有参数及签名字段的参数字典（值均为字符串）。
        """
        params = {
            "uuid": self.uuid,
            "courseId": str(course_id),
            "fileId": str(file_id),
            "studyTotalTime": str(study_total_time),
            "startWatchTime": str(start_watch_time),
            "endWatchTime": str(end_watch_time),
            "startDate": str(start_date),
            "endDate": str(end_date),
        }
        params["signature"] = sign(params)
        return params

    # ── 课程列表 ──────────────────────────────────────────────────────

    def get_course_list(self) -> list[dict[str, Any]]:
        """
        获取 hike 教学课程列表。

        返回当前学生参与的所有 hike 课程（正在进行中的）。
        接口返回的数据中包含 ``startInngcourseList`` 字段，
        该字段存放的是当前学期正在进行中的课程列表。

        Returns:
            课程信息字典列表。如果没有课程，返回空列表。
        """
        url = "https://hikeservice.zhihuishu.com/student/course/aided/getMyCourseList"
        # 构造请求参数：用户 UUID 和当前时间的 ISO 格式字符串
        params = {
            "uuid": self._uuid or "",
            "data": time.strftime("%Y-%m-%dT%H:%M:%S.", time.gmtime()) + "000Z",
        }
        body = self.get(url, params)
        # 从嵌套结构中提取课程列表
        return (body.get("result", {}) or {}).get("startInngcourseList", [])

    # ── 资源/播放 ─────────────────────────────────────────────────────

    def query_resource_menu_tree(self, course_id: str) -> dict[str, Any]:
        """
        查询课程的学习资源目录树。

        返回课程下所有学习资源（视频、文档、习题等）的树形组织结构，
        包含各章节的资源层级关系。

        Args:
            course_id: 课程 ID（字符串）。

        Returns:
            资源目录树数据，结构为嵌套字典。
            智慧树通常将实际数据放在 ``rt`` 字段中。
        """
        url = "https://studyresources.zhihuishu.com/studyResources/stuResouce/queryResourceMenuTree"
        return self.get(url, {"courseId": course_id}).get("rt", {})

    def stu_view_file(self, course_id: str, file_id: str) -> dict[str, Any]:
        """
        获取视频文件的播放信息（播放地址等）。

        在播放视频前需要调用此接口，服务端会返回该文件的实际播放 URL、
        文件类型、时长等信息。

        Args:
            course_id: 课程 ID。
            file_id: 文件 ID。

        Returns:
            文件播放信息，包含播放 URL 等。
        """
        url = "https://studyresources.zhihuishu.com/studyResources/stuResouce/stuViewFile"
        return self.get(url, {"courseId": course_id, "fileId": file_id}).get("rt", {})

    # ── 学习记录保存 ───────────────────────────────────────────────────

    def save_study_record(
        self,
        course_id: str,
        file_id: str,
        played_time: int,
        prev_time: int,
        start_date: int,
    ) -> int:
        """
        保存学习记录并返回服务端确认的学习时间。

        这是 Hike 子系统进度同步的核心接口。会周期性调用，
        向服务端上报从 ``prev_time`` 到 ``played_time`` 之间的观看区间。

        签名过程：
        - 使用 ``_signed_params`` 方法生成带 MD5 签名的参数字典
        - 学习时长 = played_time - prev_time（本次上报区间的时长）

        Args:
            course_id: 课程 ID。
            file_id: 文件 ID。
            played_time: 当前播放进度时间（秒）。
            prev_time: 上次上报的播放进度时间（秒）。
            start_date: 学习开始日期时间戳（毫秒）。

        Returns:
            int: 服务端确认并记录的学习时长（秒），一般与 ``played_time - prev_time`` 一致。

        Raises:
            Exception: 如果服务端返回的 rt 为 None。
        """
        url = "https://hike-teaching.zhihuishu.com/stuStudy/saveStuStudyRecord"
        # 构建带签名的请求参数
        params = self._signed_params(
            course_id=course_id,
            file_id=file_id,
            study_total_time=played_time - prev_time,   # 本次学习时长
            start_watch_time=prev_time,                  # 上次上报时间点
            end_watch_time=played_time,                  # 当前播放时间点
            start_date=start_date,                       # 开始学习日期
            end_date=int(time.time() * 1000),            # 当前时间（毫秒）
        )
        body = self.get(url, params)
        rt = body.get("rt")
        if rt is None:
            logger.warning("saveStuStudyRecord 响应异常: %s", body)
            raise Exception(f"saveStuStudyRecord returned None: {body}")
        return int(rt)
