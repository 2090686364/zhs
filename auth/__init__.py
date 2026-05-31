"""
认证模块 —— 登录处理程序。

本模块负责智慧树平台的身份认证功能，提供两种登录方式：
- 密码登录（login_password）：使用账号密码进行身份验证
- 二维码登录（login_qr）：通过扫描二维码完成登录

两者都会在 ManagedSession 对象中设置登录所需的 Cookie，
供后续的 API 请求使用。
"""

from fuckzhs.auth.login import login_password, login_qr

__all__ = ["login_password", "login_qr"]
