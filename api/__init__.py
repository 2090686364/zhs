"""
API 网关层 —— 智慧树各子系统的 API 客户端统一入口。

本模块为智慧树（Zhihuishu）平台下的各个独立子系统提供了专用的 API 客户端，
每个客户端封装了对应后端的认证方式、加密协议和数据格式：

* :class:`HikeAPIClient` —— ``hikeservice.zhihuishu.com``（MD5 签名）
* :class:`PolymasAPIClient` —— ``cloudapi.polymas.com``（Bearer Token）
* :class:`APIClient` —— 抽象基类，定义了请求/响应的处理模板
"""

from fuckzhs.api.base import APIClient
from fuckzhs.api.hike import HikeAPIClient
from fuckzhs.api.polymas import PolymasAPIClient

__all__ = [
    "APIClient",
    "HikeAPIClient",
    "PolymasAPIClient",
]
