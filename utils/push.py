"""
推送通知工具 —— 支持 PushPlus 和 Bark 两种推送渠道。

当刷课任务完成或遇到错误时，可以通过此模块发送推送通知到手机。
目前支持两种推送服务：
- PushPlus（pushplus.plus）：国内常用的消息推送平台
- Bark：iOS 上的开源推送服务，通过自建服务器或公共服务器发送通知

推送函数的共同特点：
1. 使用 GET 请求发送通知（简单可靠）。
2. 所有异常都会被捕获并记录日志，不会中断主流程。
3. 通过 create_push_handlers 工厂函数创建预绑定 token 的处理函数。
"""
from __future__ import annotations

import logging
from functools import partial

import requests

logger = logging.getLogger(__name__)


def pushplus_send(title: str, content: str, token: str) -> None:
    """通过 PushPlus 发送推送通知。

    PushPlus 是一款微信消息推送服务，通过 HTTP GET 请求即可发送通知。
    用户需要在 PushPlus 官网获取专属的 token。

    参数:
        title: 通知标题。
        content: 通知正文内容。
        token: PushPlus 的用户令牌（用于标识接收者）。
    """
    try:
        requests.get(
            f"http://www.pushplus.plus/send?token={token}&title={title}&content={content}",
            timeout=10,
        )
    except Exception as exc:
        # 推送失败不影响主流程，仅记录日志
        logger.warning("PushPlus send failed: %s", exc)


def bark_send(title: str, content: str, token: str) -> None:
    """通过 Bark 发送推送通知。

    Bark 是 iOS 平台的开源推送服务。token 参数实际上是完整的 Bark 服务器 URL
    （格式如 "https://api.day.app/your_key"），通知内容会拼接在 URL 后面。

    参数:
        title: 通知标题。
        content: 通知正文内容。
        token: Bark 的推送 URL（包含用户密钥的完整 URL）。
    """
    try:
        requests.get(f"{token}/{title}/{content}", timeout=10)
    except Exception as exc:
        logger.warning("Bark send failed: %s", exc)


def create_push_handlers(
    pushplus_token: str = "", bark_token: str = ""
) -> tuple:
    """创建推送处理函数（已预绑定 token）。

    使用 functools.partial 将 token 预绑定到推送函数上，返回的函数
    只需要 title 和 content 两个参数即可发送通知。

    如果没有配置某个推送渠道的 token，对应的处理函数会被设为空操作
    （lambda *a, **kw: None），调用时不会产生任何效果。

    参数:
        pushplus_token: PushPlus 的用户令牌（为空则不启用 PushPlus）。
        bark_token: Bark 的推送 URL（为空则不启用 Bark）。

    返回:
        包含两个元素的元组：(pushplus_fn, bark_fn)，每个元素都是
        接收 (title, content) 的可调用对象。
    """
    pp = partial(pushplus_send, token=pushplus_token) if pushplus_token else lambda *a, **kw: None
    bk = partial(bark_send, token=bark_token) if bark_token else lambda *a, **kw: None
    return pp, bk
