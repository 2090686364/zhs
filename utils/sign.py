"""Hike API MD5 签名工具。

智慧树平台 Hike 体系的 API 在提交学习进度时需要在请求参数中附带
MD5 签名字段。这个签名用于验证请求的合法性，防止请求被篡改。

签名算法：
将所有参数字符串（包括一个固定的 SALT 值）按特定顺序拼接，
然后取 MD5 哈希值。拼接顺序和 SALT 值都是逆向分析得到的。
"""
from __future__ import annotations

from hashlib import md5

# 逆向分析得到的固定盐值，用于 Hike API 的签名计算
SALT = "o6xpt3b#Qy$Z"


def sign(p: dict) -> str:
    """生成 Hike 教学 API 所需的 MD5 签名。

    签名规则：SALT + 所有参数字符串按固定顺序拼接 + uuid（重复尾部），
    然后对拼接结果取 MD5 哈希。

    注意所有参数必须为**字符串类型**，因为签名算法基于字符串拼接实现。

    Args:
        p: 包含 uuid, courseId, fileId, studyTotalTime, startDate,
           endDate, endWatchTime, startWatchTime 的字典。

    Returns:
        32 位小写 MD5 十六进制字符串。
    """
    # 拼接顺序和 uuid 重复出现在尾部都是逆向分析得到的固定格式
    raw = (
        SALT
        + p["uuid"]
        + p["courseId"]
        + p["fileId"]
        + p["studyTotalTime"]
        + p["startDate"]
        + p["endDate"]
        + p["endWatchTime"]
        + p["startWatchTime"]
        + p["uuid"]              # uuid 在尾部重复一次：逆向分析确认
    )
    return md5(raw.encode()).hexdigest()
