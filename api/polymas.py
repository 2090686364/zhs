"""
智慧树 Polymas（cloudapi.polymas.com）API 客户端。

Polymas 是智慧树新一代的 AI 教学平台，与传统的智慧树 API 不同：
- 不使用智慧树的 CAS Cookie 认证，而是使用独立的 Bearer Token
- 采用标准的 RESTful JSON 接口风格（而非 AES 加密或 MD5 签名）
- 需要通过 ``ai-poly`` Cookie 或 Authorization 请求头发送 Token

本模块主要功能：
- Token 的获取、验证、持久化保存和自动刷新
- 课程列表与课程结构的查询
- 学习进度上报
- 学习事件追踪

Token 获取策略（按优先级）：
1. 检查内存中已有的 Token 是否有效
2. 从本地 JSON 文件加载保存的 Token
3. 尝试通过 CAS 单点登录自动获取
4. 提示用户手动输入（从浏览器开发者工具中复制）
"""
from __future__ import annotations

import json
import os
import time
from datetime import datetime, timedelta
from typing import Any

import requests
from requests.cookies import create_cookie

import logging

from fuckzhs.api.base import APIClient
from fuckzhs.core.exceptions import TokenExpired
from fuckzhs.core.session import ManagedSession
from fuckzhs.utils.helpers import get_real_path

# 获取当前模块的日志记录器
logger = logging.getLogger(__name__)


class PolymasAPIClient(APIClient):
    """
    ``cloudapi.polymas.com`` Polymas 教学平台的 API 客户端。

    与 Zhihuishu 原生 API（hike）不同，Polymas 使用
    独立的 Bearer Token 认证机制。Token 可以从智慧树的 ``ai-poly`` Cookie
    中获取，也可以通过 CAS 流程自动获取（有限支持），或由用户手动输入。

    由于认证机制不同，本类没有继承 BaseZhihuishuClient，而是直接继承
    APIClient 并使用自己独立的 ``requests.Session``（``_poly_session``）
    来发送请求，与智慧树的 CAS Cookie 会话解耦。

    Args:
        session: 用于 CAS 认证回退的托管会话。
        token: Polymas Bearer Token（即 ``ai-poly`` Cookie 的值）。
               如果为空字符串，后续会尝试自动获取。
        uid: 智慧树用户 ID。提供默认值 "851311065" 作为兜底。
        user_nid: 智慧树用户 NID。提供默认值 "u7KXVdcHzQ" 作为兜底。
    """

    # Token 持久化文件的名称（保存在项目根目录）
    TOKEN_FILE = "polymas_token.json"
    # Polymas API 的基础 URL
    BASE = "https://cloudapi.polymas.com"

    def __init__(
        self,
        session: ManagedSession,
        token: str = "",
        uid: str = "",
        user_nid: str = "",
    ) -> None:
        # Polymas 需要自己的独立 requests.Session，
        # 因为它的认证机制与智慧树的 CAS Cookie 完全无关。
        self._poly_session = requests.Session()
        # 设置默认请求头：模拟浏览器 UA 和 JSON 内容类型
        self._poly_session.headers.update(
            {
                "User-Agent": (
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36"
                ),
                "Content-Type": "application/json",
            }
        )
        # 保留智慧树会话引用，用于 CAS 认证回退
        self._zhs_session = session
        # Token 和用户身份信息
        self.token = token
        self.uid = uid or "851311065"           # 默认值兜底
        self.user_nid = user_nid or "u7KXVdcHzQ"  # 默认值兜底

    # ── Token 管理 ─────────────────────────────────────────────────────

    def ensure_token(self, expected_user_id: str = "") -> tuple[str, str, str]:
        """
        确保客户端拥有有效的 Token，并返回 ``(token, uid, user_nid)``。

        此方法实现了多级 Token 获取策略（从上到下优先级递减）：
        1. 检查内存中的 Token 是否有效且属于当前用户
        2. 尝试从本地 ``polymas_token.json`` 加载已保存的 Token（校验用户归属）
        3. 尝试通过 CAS 单点登录自动刷新 Token（可能失败）
        4. 提示用户在终端手动输入 Token

        每一步失败后会自动降级到下一步，直到获取到有效的 Token
        或抛出 :class:`TokenExpired` 异常。

        Args:
            expected_user_id: 当前登录用户的 CAS userId。用于校验缓存的 Token
                              是否属于当前用户，防止换号后串号。

        Returns:
            (token, uid, user_nid) 三元组。

        Raises:
            TokenExpired: 所有方式都无法获取有效 Token 时抛出。
        """
        # 第一步：检查内存中已有的 Token
        if self._token_is_valid() and self._uid_matches(expected_user_id):
            return self.token, self.uid, self.user_nid

        # 第二步：尝试从本地文件加载之前保存的 Token
        saved = self._load_saved_token()
        if saved and self._uid_matches(expected_user_id, saved):
            if self._check_token(saved["token"]):
                self.token = saved["token"]
                self.uid = saved.get("uid", self.uid)
                self.user_nid = saved.get("user_nid", self.user_nid)
                return self.token, self.uid, self.user_nid

        # 旧 Token 不属于当前用户或已过期，清除文件
        if saved and expected_user_id:
            logger.info("Polymas token 属于其他用户，已清除")
            self._delete_saved_token()

        # 第三步：尝试通过 CAS 流程自动获取 Token
        token = self._cas_login()
        if token:
            self.token = token
            self._check_token(token)  # 验证并更新 uid、user_nid
            self._save_token()
            return self.token, self.uid, self.user_nid

        # 第四步：所有自动方式都失败，要求用户手动输入
        token = self._manual_token_prompt()
        if not token:
            raise TokenExpired("No Polymas token available")
        self.token = token
        self._save_token()
        return self.token, self.uid, self.user_nid

    def _uid_matches(self, expected: str, saved: dict | None = None) -> bool:
        """检查当前或保存的 token uid 是否与期望的 userId 匹配。"""
        if not expected:
            return True  # 未提供 userId 时跳过检查（兼容旧行为）
        uid = (saved or {}).get("uid") if saved else self.uid
        return not uid or uid == expected

    def _token_is_valid(self) -> bool:
        """
        检查当前内存中的 Token 是否有效。

        简单判断：Token 字符串非空，然后调用 _check_token 做实际验证。

        Returns:
            True 如果 Token 有效，否则 False。
        """
        if not self.token:
            return False
        return self._check_token(self.token)

    def _check_token(self, token: str) -> bool:
        """
        向 Polymas 服务端验证 Token 是否有效。

        对于 CAS 认证模式（token == "cas-auth"），使用 _poly_session
        上的 CAS Cookie 直接验证。

        对于普通 Token，使用独立的会话发送验证请求。

        Args:
            token: 待验证的 Token 或 "cas-auth"。

        Returns:
            True 如果认证有效，否则 False。
        """
        try:
            if token == "cas-auth":
                # CAS 模式：用 _poly_session 的 Cookie 验证
                r = self._poly_session.get(
                    f"{self.BASE}/teachingCenterAi/user/getLoginUserInfo",
                    timeout=10,
                )
            else:
                s = requests.Session()
                s.headers.update({"Authorization": token})
                s.cookies.update({"ai-poly": token})
                r = s.get(
                    f"{self.BASE}/teachingCenterAi/user/getLoginUserInfo",
                    timeout=10,
                )
            if r.status_code == 200 and r.json().get("code") == "200":
                data = r.json().get("data", {})
                self.uid = str(data.get("zhsUid", self.uid))
                self.user_nid = str(data.get("userId", self.user_nid))
                return True
        except Exception:
            pass
        return False

    def _load_saved_token(self) -> dict | None:
        """
        从本地 JSON 文件加载之前保存的 Token。

        文件路径通过 ``TOKEN_FILE`` 指定，相对于项目根目录。

        Returns:
            Token 数据字典（含 token、uid、user_nid 等），
            如果文件不存在或解析失败则返回 None。
        """
        # 获取 Token 文件的绝对路径
        path = get_real_path(self.TOKEN_FILE)
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                # 文件损坏等异常，忽略并返回 None
                pass
        return None

    def _delete_saved_token(self) -> None:
        """删除本地持久化的 Token 文件。"""
        path = get_real_path(self.TOKEN_FILE)
        if os.path.exists(path):
            os.remove(path)

    def _save_token(self) -> None:
        """
        将当前 Token 持久化保存到本地 JSON 文件。

        保存内容包括：token、uid、user_nid 和更新时间。
        这样下次启动程序时可以自动加载 Token，避免重复输入。
        """
        path = get_real_path(self.TOKEN_FILE)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(
                {
                    "token": self.token,
                    "uid": self.uid,
                    "user_nid": self.user_nid,
                    "updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                f,
                indent=2,              # 格式化输出，方便手动查看
                ensure_ascii=False,     # 保留非 ASCII 字符
            )

    def _cas_login(self) -> str | None:
        """
        通过 CAS SSO 会话设置 Polymas 认证。

        Polymas API 接受 ``.polymas.com`` 域下的 CAS Cookie
        （CASLOGC、CASTGC、jt-cas）作为认证凭据。本方法将 QR 登录
        获得的 CAS Cookie 复制到 ``_poly_session``，后续所有 API
        请求自动携带 CAS Cookie 完成认证。

        Returns:
            "cas-auth" 如果 CAS 认证设置成功，否则 None。
        """
        cas_session = self._zhs_session.session

        # 1. 从 CAS 会话中提取 CAS Cookie
        cas_cookies: dict[str, str] = {}
        try:
            flat = cas_session.cookies.get_dict()
            for name in ("CASLOGC", "CASTGC", "jt-cas"):
                val = flat.get(name, "")
                if val:
                    cas_cookies[name] = val
        except Exception:
            pass

        if not cas_cookies:
            logger.debug("CAS cookies 不存在")
            return None

        # 2. 复制到 _poly_session，用于后续 API 调用
        for name, value in cas_cookies.items():
            try:
                self._poly_session.cookies.set_cookie(
                    create_cookie(
                        name=name, value=value,
                        domain=".polymas.com", path="/",
                    )
                )
            except Exception:
                pass

        # 3. 验证 CAS 认证是否有效
        try:
            r = self._poly_session.get(
                f"{self.BASE}/teachingCenterAi/user/getLoginUserInfo",
                timeout=30,
            )
            if r.status_code == 200 and r.json().get("code") == "200":
                data = r.json().get("data", {})
                self.uid = str(data.get("zhsUid", self.uid))
                self.user_nid = str(data.get("userId", self.user_nid))
                logger.info("通过 CAS SSO 设置 Polymas 认证成功")
                return "cas-auth"
        except Exception:
            pass

        return None

    def _manual_token_prompt(self) -> str | None:
        """
        提示用户在终端手动输入 Polymas Token。

        当所有自动方式都失败时，需要用户手动从浏览器中复制 Token。
        指引用户通过 Chrome DevTools（F12）从 Cookie 中获取 ``ai-poly`` 的值。

        Returns:
            用户输入的 Token 字符串，如果用户直接回车则返回 None。
        """
        # 输出操作指南（中文提示，面向国内用户）
        print("\n无法自动获取 Polymas token。")
        print("1. 打开 https://hike-teaching-center.polymas.com/")
        print("2. 登录 → F12 → Application → Cookies → ai-poly")
        return input("粘贴 ai-poly token: ").strip() or None

    # ── 父类抽象方法重写 ──────────────────────────────────────────────

    def _prepare_request(
        self, method: str, url: str, data: dict[str, Any] | None = None
    ) -> tuple[str, dict[str, Any]]:
        """
        准备 Polymas 风格的 REST JSON 请求。

        Polymas 使用标准 REST 接口：
        - POST 请求：数据放在 JSON body 中
        - GET 请求：数据放在 URL 查询参数中
        - 不需要加密或签名（与 Hike 不同）

        Args:
            method: HTTP 方法。
            url: 请求 URL。
            data: 业务数据。

        Returns:
            (url, kwargs) 元组。
        """
        kwargs: dict[str, Any] = {}
        if data is not None and method.upper() == "POST":
            # POST 请求：数据以 JSON 格式放在请求体中
            kwargs["json"] = data
        elif data is not None:
            # GET 请求：数据放在 URL 查询参数中
            kwargs["params"] = data
        return url, kwargs

    def _parse_response(self, resp):
        """
        响应解析：Polymas 返回标准 JSON，直接解析。

        Args:
            resp: requests 原始响应对象。

        Returns:
            解析后的 JSON 数据。
        """
        return resp.json()

    def _request(self, method: str, url: str, **kwargs) -> requests.Response:
        """
        发送带有 Polymas 认证信息的 HTTP 请求。

        与从父类继承的 :meth:`request` 不同，此方法使用独立
        的 ``_poly_session`` 发送请求，并自动在每次请求时注入
        Bearer Token（同时放在 Authorization 头和 Cookie 中）。

        Args:
            method: HTTP 方法。
            url: 请求 URL。
            **kwargs: 传递给 ``requests.Session.request()`` 的额外参数。

        Returns:
            requests 响应对象。
        """
        # 每次请求前更新认证信息（Token 可能在运行时被更新）
        # CAS 认证模式下不设置 Authorization，由 Cookie 提供认证
        if self.token and self.token != "cas-auth":
            self._poly_session.headers.update({"Authorization": self.token})
            self._poly_session.cookies.update({"ai-poly": self.token})
        # 设置默认超时时间
        if "timeout" not in kwargs:
            kwargs["timeout"] = 15
        return self._poly_session.request(method, url, **kwargs)

    # ── API 业务方法 ──────────────────────────────────────────────────

    def get_courses(
        self, school_id: str = "sGDwgZaYFK", status: int = 2
    ) -> list[dict[str, Any]]:
        """
        获取 Polymas 平台的学生课程列表。

        Args:
            school_id: 学校 ID，默认为 ``sGDwgZaYFK``（智慧树测试/通用学校 ID）。
            status: 课程状态筛选。
                    - 0: 未开始
                    - 1: 进行中
                    - 2: 已结束（默认）
                    - 3: 全部

        Returns:
            课程信息字典列表，每个元素包含课程名称、ID、教师等信息。
            没有课程时返回空列表。
        """
        url = f"{self.BASE}/student-course/student/index/queryStudentCourse"
        data = {
            "keyword": "",          # 搜索关键词（空字符串表示不筛选）
            "term": "",             # 学期筛选（空字符串表示不筛选）
            "schoolId": school_id,
            "status": status,
            "page": 1,              # 分页：第 1 页
            "size": 24,             # 每页 24 条
        }
        resp = self._request("POST", url, json=data)
        if resp.status_code == 200:
            result = resp.json()
            if result.get("success"):
                course_list = result.get("data", {}).get("list", [])
                logger.info("Polymas get_courses: %d 门课程 (status=%d)", len(course_list), status)
                return course_list
            else:
                logger.warning("Polymas get_courses 失败: code=%s msg=%s",
                              result.get("code"), result.get("msg", ""))
        else:
            logger.warning("Polymas get_courses HTTP %s: %s", resp.status_code, resp.text[:200])
        return []

    def get_course_structure(
        self, course_id: str, class_id: str
    ) -> tuple[list[dict[str, Any]], str]:
        """
        获取课程的学习目录树结构和图书馆文件夹 ID。

        此方法分两步完成：
        1. 先查询课程的"图书馆"文件夹 ID（即根目录 ID）
        2. 再用该文件夹 ID 查询完整的学习目录树

        Args:
            course_id: 课程 ID。
            class_id: 班级 ID。

        Returns:
            (tree_nodes, library_id) 元组：
            - tree_nodes: 课程目录树节点列表，每个节点代表一个章节或资源。
            - library_id: 图书馆文件夹 ID，后续操作可能需要。
        """
        # 第一步：查询图书馆文件夹 ID
        url = f"{self.BASE}/teacher-course/library/course/findStudyLibraryByCourseId"
        try:
            r = self._request("GET", f"{url}?courseId={course_id}")
            # 默认使用 course_id 作为 library_id
            lib_id = course_id
            if r.status_code == 200 and r.json().get("success"):
                # 用服务端返回的 data 覆盖默认值
                lib_id = str(r.json().get("data", course_id))
        except Exception:
            # 网络异常时用 course_id 作为 fallback
            lib_id = course_id

        # 第二步：使用图书馆文件夹 ID 查询完整目录树
        tree_url = f"{self.BASE}/student-course/study/student/resource/queryTree"
        resp = self._request(
            "POST", tree_url, json={"libraryFolderId": lib_id, "classId": class_id}
        )
        if resp.status_code == 200:
            result = resp.json()
            if result.get("success"):
                return result.get("data", []), lib_id
        return [], lib_id

    def report_progress(
        self,
        resource_id: str,
        course_id: str,
        start_time: int,
        end_time: int,
        study_time: int,
    ) -> float | None:
        """
        上报学习进度（视频观看）并返回完成率。

        在观看视频的过程中定期调用，向 Polymas 服务端同步播放进度。

        Args:
            resource_id: 学习资源 ID。
            course_id: 课程 ID。
            start_time: 开始观看的毫秒级时间戳。
            end_time: 结束观看的毫秒级时间戳。
            study_time: 本次学习时长（秒）。

        Returns:
            float: 课程的完成率（0-100 的百分比），
                   如果上报失败则返回 None。
        """
        now = datetime.now()
        data = {
            "resourceId": resource_id,
            "courseId": course_id,
            "startWatchTime": start_time,
            "endWatchTime": end_time,
            "studyTotalTime": study_time,
            # 开始日期 = 当前时间 - 学习时长
            "startDate": (now - timedelta(seconds=study_time)).strftime(
                "%Y-%m-%d %H:%M:%S"
            ),
            "endDate": now.strftime("%Y-%m-%d %H:%M:%S"),
            "clientType": "Windows",    # 客户端类型标识
        }
        url = f"{self.BASE}/student-course/study/student/record/report"
        resp = self._request("POST", url, json=data)
        if resp.status_code == 200:
            try:
                r = resp.json()
            except ValueError:
                logger.warning(
                    "Polymas report_progress 返回非 JSON: %s", resp.text[:200]
                )
                return None
            if r.get("success"):
                return (r.get("data") or {}).get("completeRate", 0)
        else:
            logger.warning(
                "Polymas report_progress HTTP %s: %s",
                resp.status_code,
                resp.text[:200],
            )
        return None

    def event_track(
        self, resource_id: str, course_id: str, class_id: str
    ) -> None:
        """
        发送学习事件追踪。

        用于向 Polymas 的分析系统上报学习行为事件（如开始学习某资源）。
        这是一个"即发即忘"的调用 —— 即使发送失败也不会影响主流程。

        Args:
            resource_id: 学习资源 ID。
            course_id: 课程 ID。
            class_id: 班级 ID。
        """
        data = {
            "eventTrackingList": [
                {
                    "courseId": course_id,
                    "term": 20262,      # 学期代码（2026 年第二学期）
                    "eventCode": "online_learning.study_resource",  # 事件类型码
                    "userType": "student",                          # 用户角色
                    "properties": {
                        "studyTime": datetime.now().strftime("%Y/%m/%d %H:%M"),
                        "id": resource_id,
                        "classId": class_id,
                        "userNid": self.user_nid,
                    },
                }
            ]
        }
        url = f"{self.BASE}/event-tracking/api/eventTracking/send"
        try:
            self._request("POST", url, json=data)
        except Exception:
            # 追踪上报失败不影响主流程，静默处理
            pass
