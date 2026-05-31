"""Unified HTTP session management.

统一的 HTTP 会话管理模块。

该模块封装了 ``requests.Session``，提供以下核心功能：

- Cookie 的序列化与反序列化（支持与 JSON 格式互转，便于持久化保存）
- 自动重试策略（针对 5xx 服务器错误自动重试，提升鲁棒性）
- 代理配置支持（同时支持手动配置和系统环境变量）
- 统一的请求头管理（模拟标准浏览器行为）
- UUID 自动提取（从智慧树的 CASLOGC Cookie 中解析用户标识）

通过 ``ManagedSession`` 类，项目中所有与智慧树平台的 HTTP 通信都共享
同一个会话对象，确保 Cookie、代理和请求头的一致性。
"""
from __future__ import annotations

import json
import logging
import urllib.request
from typing import Any
from urllib.parse import unquote_plus

import requests
from requests.adapters import HTTPAdapter, Retry
from requests.cookies import RequestsCookieJar, create_cookie
from requests.utils import cookiejar_from_dict

logger = logging.getLogger(__name__)


def cookie_jar_to_list(cookie_jar: RequestsCookieJar) -> list[dict]:
    """Serialize a cookie jar to a JSON-compatible list of dicts.

    将 ``RequestsCookieJar`` 序列化为可 JSON 序列化的字典列表。

    ``RequestsCookieJar`` 对象本身不能直接 JSON 序列化（不是可序列化类型），
    此函数提取每个 Cookie 的所有属性（名称、值、域、路径、过期时间等），
    转换为普通字典，便于保存到文件或数据库中。

    Args:
        cookie_jar: requests 的 CookieJar 对象。

    Returns:
        包含每个 Cookie 所有属性的字典列表（可直接用于 json.dump）。
    """
    cookies_list = []
    for cookie in cookie_jar:
        cookies_list.append(
            {
                "name": cookie.name,
                "value": cookie.value,
                "domain": cookie.domain,
                "port": cookie.port,
                "path": cookie.path,
                "expires": cookie.expires,
                "secure": cookie.secure,
                "rest": cookie.__dict__.get("_rest", {}),
                "version": cookie.version,
                "comment": cookie.comment,
                "comment_url": cookie.comment_url,
                "rfc2109": cookie.rfc2109,
                "discard": cookie.discard,
            }
        )
    return cookies_list


def list_to_cookie_jar(cookies_list: list[dict]) -> RequestsCookieJar:
    """Deserialise a list of cookie dicts back into a cookie jar.

    将字典列表反序列化回 ``RequestsCookieJar`` 对象。

    与 ``cookie_jar_to_list`` 互为逆操作。从序列化的 Cookie 字典列表中还原出
    可用的 CookieJar 对象，实现 Cookie 的持久化复用（如：退出程序后再次启动时
    加载之前保存的 Cookie，避免重新登录）。

    Args:
        cookies_list: 包含 Cookie 属性的字典列表（由 cookie_jar_to_list 生成）。

    Returns:
        还原后的 RequestsCookieJar 对象。
    """
    jar = RequestsCookieJar()
    for cd in cookies_list:
        cookie = create_cookie(
            name=cd["name"],
            value=cd["value"],
            domain=cd.get("domain", ""),
            port=cd.get("port", None),
            path=cd.get("path", "/"),
            expires=cd.get("expires", None),
            secure=cd.get("secure", False),
            rest=cd.get("rest", {"HttpOnly": None}),
            version=cd.get("version", 0),
            comment=cd.get("comment", None),
            comment_url=cd.get("comment_url", None),
            rfc2109=cd.get("rfc2109", False),
            discard=cd.get("discard", True),
        )
        jar.set_cookie(cookie)
    return jar


class ManagedSession:
    """Central HTTP session manager.

    集中式 HTTP 会话管理器。

    Handles cookie storage, proxy configuration, retry policy, and
    standard headers.  Replaces one-off ``requests.Session()`` creation
    scattered across the old codebase.

    封装 ``requests.Session``，统一管理 Cookie 存储、代理配置、重试策略和标准请求头。
    替代了旧代码中分散在各处的 ``requests.Session()`` 直接创建方式。

    Args:
        cookies: Initial cookies (dict, list-of-dicts, or CookieJar).
        proxies: Proxy dict (e.g. ``{"http": "...", "https": "..."}``).
        headers: Default request headers.

    核心特性：
    1. 自动重试：对 500/502/503/504 状态码最多重试 5 次，间隔逐渐增加
    2. Cookie 管理：支持 dict / list[dict] / CookieJar 三种输入格式，自动从 CASLOGC 提取 uuid
    3. 代理支持：优先使用手动配置的代理，否则自动使用系统环境变量中的代理设置
    4. 会话分支：通过 ``fork()`` 方法创建共享 Cookie 和代理的子会话（用于并发场景）
    """

    # 默认请求头，模拟 Chrome 101 浏览器在 macOS 上的请求特征
    # 目的是减少被智慧树平台反爬机制识别的风险
    DEFAULT_HEADERS = {
        "Accept": "*/*",
        "sec-ch-ua": '" Not A;Brand";v="99", "Chromium";v="101", "Google Chrome";v="101"',
        "sec-ch-ua-mobile": "?0",
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/100.0.4896.127 Safari/537.36"
        ),
        "sec-ch-ua-platform": "macOS",
        "Accept-Encoding": "gzip, deflate, br",
        "Accept-Language": "en-GB,en;q=0.9",
    }

    def __init__(
        self,
        cookies: dict | list[dict] | RequestsCookieJar | None = None,
        proxies: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """初始化会话管理器。

        创建底层的 requests.Session，配置重试策略、默认请求头，
        然后通过属性设置器设置 Cookie（会自动触发 uuid 提取）和代理。

        Args:
            cookies: 初始 Cookie。支持 dict（名称->值映射）、list[dict]（cookie_jar_to_list 格式）、
                     或直接传入 RequestsCookieJar 对象。
            proxies: 代理配置字典。例如 ``{"http": "http://127.0.0.1:8080", "https": "..."}``。
                     不传时自动使用系统环境变量中的代理设置。
            headers: 自定义请求头。将与 DEFAULT_HEADERS 合并，同名字段覆盖默认值。
        """
        self.session = requests.Session()

        # 配置重试策略：
        # - 最多重试 5 次（避免无限重试）
        # - 退避因子 0.1（重试间隔 = 0.1 * (2^retry_num)，呈指数增长）
        # - 仅对 500/502/503/504 服务端错误状态码触发重试（客户端错误不重试）
        retry = Retry(
            total=5,
            backoff_factor=0.1,
            raise_on_status=True,
            status_forcelist=[500, 502, 503, 504],
        )
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self.session.mount("https://", HTTPAdapter(max_retries=retry))

        # 设置默认请求头
        self.session.headers.update(self.DEFAULT_HEADERS)
        if headers:
            self.session.headers.update(headers)

        # 代理配置优先级：手动传入 > 系统代理自动检测
        self.proxies = proxies or urllib.request.getproxies()
        self._uuid: str | None = None
        self._user_id: str = ""

        # 设置 Cookie（通过属性设置器，同时触发 uuid 提取逻辑）
        if cookies:
            self.cookies = cookies

    # ── cookies property ────────────────────────────────────────────────

    @property
    def cookies(self) -> RequestsCookieJar:
        """获取当前会话的 CookieJar。"""
        return self.session.cookies

    @cookies.setter
    def cookies(self, value: dict | list[dict] | RequestsCookieJar) -> None:
        """设置 Cookie，支持多种输入格式，并自动从 CASLOGC 提取 uuid。

        支持的输入类型：
        - ``dict``: 名称到值的映射，使用 ``cookiejar_from_dict`` 转换为 CookieJar
        - ``list[dict]``: 由 ``cookie_jar_to_list`` 生成的序列化格式
        - ``RequestsCookieJar``: 直接使用，不做转换

        设置 Cookie 后会尝试从 ``CASLOGC`` 字段中提取用户的 uuid：
        - CASLOGC 是智慧树 CAS 登录系统设置的一个 JSON 格式的 Cookie
        - 其中包含用户的 uuid（唯一标识符）
        - 提取到 uuid 后会自动设置 ``exitRecod_<uuid>`` 标记 Cookie，
          用于智慧树平台的退出记录追踪

        使用 ``get_dict()`` 而不是直接遍历 CookieJar，是为了避免
        同名的 Cookie 导致 ``CookieConflictError`` 异常。
        """
        if isinstance(value, dict):
            jar = cookiejar_from_dict(value)
        elif isinstance(value, list):
            jar = list_to_cookie_jar(value)
        else:
            jar = value

        # 清空旧的 Cookie 后重新设置，避免新旧 Cookie 冲突
        self.session.cookies.clear()
        for c in jar:
            self.session.cookies.set_cookie(c)

        # 从 CASLOGC Cookie 中提取用户 uuid 和 userId
        # CASLOGC 是智慧树平台的关键 Cookie，格式为 JSON URL 编码字符串
        try:
            flat = jar.get_dict()  # 使用 get_dict() 避免同名 Cookie 的冲突问题
            cas_log_c = flat.get("CASLOGC") or flat.get("cas_log_c", "")
            if cas_log_c:
                decoded = unquote_plus(cas_log_c)
                cas_data = json.loads(decoded)
                self._uuid = cas_data.get("uuid")
                self._user_id = str(cas_data.get("userId", ""))
        except (KeyError, json.JSONDecodeError):
            logger = logging.getLogger(__name__)
            logger.warning("Could not extract uuid from cookies (CASLOGC missing or malformed)")

        # 设置退出记录标记 Cookie
        # 这个 Cookie 通知智慧树服务器该用户已经建立了会话
        if self._uuid:
            self.session.cookies.set(f"exitRecod_{self._uuid}", "2")

    @property
    def uuid(self) -> str | None:
        """获取从 Cookie 中提取的用户 uuid。

        该 uuid 在后续的 API 请求中常用于标识用户身份。
        如果 Cookie 中没有 CASLOGC 或解析失败，则返回 None。
        """
        return self._uuid

    def get_cas_user_id(self) -> str:
        """从当前 session cookies 中直接读取 userId（用于账号比对）。

        注意：不使用缓存的 _user_id，因为登录后 cookies 由 requests 库
        直接写入底层 Session，不会触发 ManagedSession.cookies setter。
        """
        try:
            flat = self.session.cookies.get_dict()
            cas = flat.get("CASLOGC") or flat.get("cas_log_c", "")
            if cas:
                return str(json.loads(unquote_plus(cas)).get("userId", ""))
        except Exception:
            pass
        return ""

    # ── proxy passthrough ───────────────────────────────────────────────

    @property
    def proxies(self) -> dict[str, str]:
        """获取当前会话的代理配置。"""
        return self.session.proxies

    @proxies.setter
    def proxies(self, value: dict[str, str]) -> None:
        """设置代理配置。更新操作会合并到现有代理配置中。"""
        self.session.proxies.update(value)

    # ── request dispatch ────────────────────────────────────────────────

    def request(self, method: str, url: str, **kwargs) -> requests.Response:
        """发送 HTTP 请求的底层统一方法。

        所有 ``get()`` 和 ``post()`` 最终都通过此方法发送请求。
        此方法自动处理以下事项：
        - 注入代理配置（如果 kwargs 中没有明确指定）
        - 设置默认超时时间（10 秒，避免请求卡死）
        - 记录详细的请求日志（URL、请求头、Cookie、代理、请求体）

        Args:
            method: HTTP 方法（如 "GET"、"POST"、"PUT"、"DELETE" 等）。
            url: 请求目标 URL。
            **kwargs: 传递给 ``requests.Session.request()`` 的额外关键字参数。
                      常用的参数包括：data（请求体）、params（URL 参数）、
                      headers（自定义请求头）、timeout（超时时间）等。

        Returns:
            ``requests.Response`` 对象。
        """
        # 自动注入代理设置（如果调用方没有显式指定代理）
        if "proxies" not in kwargs or kwargs.get("proxies") is None:
            kwargs["proxies"] = self.proxies
        # 设置默认超时时间，防止网络问题导致程序永久挂起
        if "timeout" not in kwargs:
            kwargs["timeout"] = 10
        # 调试日志：记录完整的请求信息，便于排查网络问题
        logger.debug(
            "%s %s\nheaders=%s\ncookies=%s\nproxies=%s\nbody=%s",
            method.upper(),
            url,
            dict(self.session.headers),
            [(c.name, c.value[:40]) for c in self.session.cookies],
            kwargs.get("proxies"),
            kwargs.get("data") or kwargs.get("params") or "",
        )
        return self.session.request(method, url, **kwargs)

    def get(self, url: str, **kwargs) -> requests.Response:
        """发送 HTTP GET 请求。

        便捷方法，等同于调用 ``request("GET", url, **kwargs)``。

        Args:
            url: 请求目标 URL。
            **kwargs: 传递给 request() 的额外参数。

        Returns:
            requests.Response 对象。
        """
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> requests.Response:
        """发送 HTTP POST 请求。

        便捷方法，等同于调用 ``request("POST", url, **kwargs)``。

        Args:
            url: 请求目标 URL。
            **kwargs: 传递给 request() 的额外参数。

        Returns:
            requests.Response 对象。
        """
        return self.request("POST", url, **kwargs)

    # ── factory helpers ─────────────────────────────────────────────────

    def fork(self) -> ManagedSession:
        """Create a new ManagedSession sharing the same cookie jar and proxies.

        创建当前会话的"分支"（子会话），继承相同的 Cookie 和代理配置。

        用于需要从主会话派生出独立请求处理路径的场景（如并发请求）。
        子会话会继承父会话的 Cookie 状态和代理设置，但修改互不影响：
        对子会话 Cookie 的修改不会反映到父会话，反之亦然。

        Returns:
            新的 ``ManagedSession`` 实例，共享当前会话的 Cookie、代理和请求头。
        """
        return ManagedSession(
            cookies=self.cookies,
            proxies=self.proxies,
            headers=dict(self.session.headers),
        )

    def close(self) -> None:
        """关闭底层 Session，释放连接池资源。

        应在不再需要发送请求时调用，避免连接泄漏。
        """
        self.session.close()
