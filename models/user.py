"""
用户与认证数据模型 —— 定义用户信息和登录方式的数据结构。

智慧树平台上每个用户有多个标识符（uid、uuid、user_nid），
这些标识符在不同的 API 场景中使用。User 类统一管理这些信息，
并提供一个便捷的属性来判断认证状态。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


class LoginMethod(Enum):
    """登录方式枚举。

    标识用户本次登录采用的认证方式，影响后续的 token 管理和会话维护策略。
    - PASSWORD: 使用账号密码登录
    - QR_CODE: 使用手机端扫描二维码登录
    """
    PASSWORD = "password"
    QR_CODE = "qr_code"


@dataclass
class User:
    """用户身份信息。

    智慧树平台中用户有多个不同类型的标识符：
    - uid: 基础用户 ID，用于一般 API 请求
    - uuid: 用户唯一标识，用于认证相关场景
    - user_nid: 用户网络标识，部分系统间交互使用

    这些标识符在登录成功后从服务端获取，后续的刷课流程中需要
    将它们组装到 API 请求参数或签名中。

    属性:
        uid: 用户基础 ID。
        uuid: 用户唯一标识（用于认证场景）。
        user_nid: 用户网络标识。
        real_name: 用户的真实姓名。
        username: 登录用户名（手机号或邮箱）。
        login_method: 登录方式（密码或二维码）。
    """
    uid: str = ""
    uuid: str = ""
    user_nid: str = ""
    real_name: str = ""
    username: str = ""
    login_method: LoginMethod = LoginMethod.QR_CODE

    @property
    def is_authenticated(self) -> bool:
        """判断用户是否已通过认证。

        当 uuid 和 uid 都不为空时认为用户已成功登录。
        这是检查认证状态最简便的方式，因为这两个字段是在
        登录成功后才被赋值的。
        """
        return bool(self.uuid) and bool(self.uid)
