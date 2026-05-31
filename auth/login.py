"""
登录处理 —— 密码登录与二维码登录的具体实现。

本模块封装了智慧树平台认证流程中的核心逻辑：
1. 密码登录流程：先验证凭据，检查是否需要额外验证（如验证码、短信），最后完成登录。
2. 二维码登录流程：获取二维码图片，轮询扫码状态，处理登录票据完成登录。

这两个函数都会在 session 对象中设置 Cookie，调用者无需额外处理。
"""
from __future__ import annotations

import json
import logging
import time
from typing import Callable
from urllib.parse import unquote_plus

from base64 import b64decode

from fuckzhs.core.exceptions import AuthError, CaptchaError
from fuckzhs.core.session import ManagedSession

logger = logging.getLogger(__name__)


def login_password(
    session: ManagedSession,
    username: str,
    password: str,
) -> None:
    """使用用户名和密码进行登录认证。

    密码登录分为三个阶段：
    1. 访问登录页，建立初始会话（获取服务端 Session）。
    2. 调用验证接口检查用户名密码是否正确。
       - status == -2: 账号或密码错误
       - status == -4: 触发验证码保护，需要手动处理
       - status == -9: 需要短信验证
       - status 正常: 返回 uuid 和 pwd 用于后续步骤
    3. 如果服务端要求额外验证（needAuth），则拒绝登录。
    4. 使用验证阶段返回的凭据完成最终登录。

    本函数不直接处理验证码或短信验证，这些情况会抛出异常由上层处理。

    参数:
        session: 受管理的会话对象，登录成功后会自动设置 Cookie。
        username: 智慧树账号（通常是手机号或邮箱）。
        password: 账号密码（明文）。

    抛出:
        AuthError: 凭据无效、需要短信验证或登录后未获取到 Cookie。
        CaptchaError: 服务端要求验证码，暂不支持自动处理。
    """
    # 登录页面的 URL，service 参数指定登录成功后的重定向地址
    login_page = (
        "https://passport.zhihuishu.com/login"
        "?service=https://onlineservice-api.zhihuishu.com/login/gologin"
    )
    # 账号密码验证接口
    valid_url = "https://passport.zhihuishu.com/user/validateAccountAndPassword"
    # 检查是否需要额外验证（如异地登录验证）
    check_url = (
        "https://appcomm-user.zhihuishu.com/app-commserv-user/userInfo/checkNeedAuth"
    )

    # 第一步：访问登录页，获取服务端分配的 Session 和 Cookie
    session.get(login_page)
    # 设置后续请求所需的 HTTP 头，模拟浏览器行为
    session.session.headers.update({
        "Origin": "https://passport.zhihuishu.com",
        "Referer": login_page,
    })

    # 第二步：验证账号密码
    user_info = _api_query(session, valid_url, {"account": username, "password": password})
    status = user_info.get("status")
    if status == -2:
        raise AuthError("用户名或密码错误")
    if status == -4:
        raise CaptchaError("多次尝试失败，需要验证码")
    if status == -9:
        raise AuthError("账户需要短信验证")

    # 验证通过后获取登录凭据：uuid（用户唯一标识）和 pwd（一次性登录密码）
    uid = user_info.get("uuid")
    pwd = user_info.get("pwd")

    # 第三步：检查是否需要额外的安全验证（如异地登录检测）
    need_auth = _api_query(session, check_url, {"uuid": uid}).get("rt", {}).get("needAuth", False)
    if need_auth:
        raise AuthError("账户需要额外验证，请先使用浏览器登录一次")

    # 第四步：使用凭据完成最终登录，获取有效的 Cookie
    session.get(login_page, params={"account": username, "pwd": pwd, "validate": 0})

    # 登录成功后检查是否真的拿到了 Cookie
    if not session.cookies:
        raise AuthError("登录后未获得 Cookie")

    logger.info("Password login successful")


def login_qr(
    session: ManagedSession,
    qr_callback: Callable[[bytes], None],
    image_path: str = "",
) -> None:
    """通过扫描二维码完成登录认证。

    二维码登录流程：
    1. 请求二维码图片数据（base64 编码的 PNG 图像）。
    2. 通过回调函数展示二维码（可在终端渲染或弹出图片窗口）。
    3. 进入轮询循环，每 0.5 秒检查一次扫码状态：
       - status == -1: 尚未扫码，继续等待
       - status == 0: 已扫码但未确认（msg 包含扫码者信息），首次到达时记录日志
       - status == 1: 已确认登录，获取一次性密码（oncePassword）完成登录
       - status == 2: 二维码过期，需要重新获取
       - status == 3: 用户取消了登录
    4. 登录完成后也会做 Cookie 检查，确保认证有效。

    参数:
        session: 受管理的会话对象，登录成功后设置 Cookie。
        qr_callback: 接收 PNG 图片字节数据的回调函数，调用方用它显示二维码。
        image_path: 可选参数。如果非空，二维码图片会同时保存到此目录。

    抛出:
        AuthError: 登录失败、二维码过期、用户取消或未知状态。
    """
    # 登录页（与密码登录使用相同的入口）
    login_page = (
        "https://passport.zhihuishu.com/login"
        "?service=https://onlineservice-api.zhihuishu.com/login/gologin"
    )
    # 获取二维码图片的接口
    qr_page = "https://passport.zhihuishu.com/qrCodeLogin/getLoginQrImg"
    # 轮询扫码状态的接口
    query_page = "https://passport.zhihuishu.com/qrCodeLogin/getLoginQrInfo"

    # 获取二维码：接口返回 qrToken（用于状态轮询）和 img（base64 PNG 数据）
    r = session.get(qr_page).json()
    qr_token = r["qrToken"]
    img_bytes = b64decode(r["img"])

    # 如果指定了保存路径，将二维码图片保存到本地文件
    if image_path:
        import os
        fname = time.strftime("qr-%Y%m%d-%H%M%S.png")
        os.makedirs(image_path, exist_ok=True)
        with open(os.path.join(image_path, fname), "wb") as f:
            f.write(img_bytes)
        logger.info("QR image saved to %s", fname)

    # 调用回调函数显示二维码（由 UI 层实现具体的显示逻辑）
    qr_callback(img_bytes)

    # 轮询循环：不断检查用户是否已扫码
    scanned = False
    while True:
        time.sleep(0.5)
        resp = session.get(query_page, params={"qrToken": qr_token}).json()
        msg = resp.get("msg", "")
        status = resp.get("status", -1)

        if status == -1:
            continue  # 尚未扫码，继续轮询等待
        if status == 0:
            if not scanned:
                scanned = True
                logger.info("QR scanned: %s", msg)
            continue  # 已扫码但手机端尚未确认登录
        if status == 1:
            logger.info("One-time code received")
            # 使用服务端返回的一次性密码完成最终登录
            session.get(login_page, params={"pwd": resp["oncePassword"]})
            if not session.cookies:
                raise AuthError("QR login succeeded but no cookies received")
            logger.info("QR login successful")
            return
        if status == 2:
            raise AuthError("QR code expired — will retry")
        if status == 3:
            raise AuthError("Login cancelled by user")
        raise AuthError(f"Unknown QR status {status}: {msg}")


# ── 内部辅助函数 ──────────────────────────────────────────────────────────────


def _api_query(session, url: str, data: dict) -> dict:
    """通用的认证 API 请求辅助函数。

    认证相关接口有固定的 HTTP 头和 POST 参数格式，该函数封装了这些通用逻辑，
    避免在多个地方重复设置 Origin 和 Referer。

    参数:
        session: 会话对象，用于发起 HTTP 请求。
        url: 认证 API 的完整 URL。
        data: POST 请求的表单参数字典。

    返回:
        API 响应的 JSON 解析结果（字典类型）。
    """
    session.session.headers.update({
        "Origin": "https://passport.zhihuishu.com",
        "Referer": "https://passport.zhihuishu.com/",
    })
    resp = session.post(url, data=data)
    return resp.json()
