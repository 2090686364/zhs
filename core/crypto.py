"""
Cryptographic utilities migrated from zd_utils.py

Provides AES-CBC encryption/decryption, WatchPoint generation,
and the custom XOR-based ev signing algorithm used by Zhihuishu APIs.

该模块提供了与智慧树（Zhihuishu）平台通信所需的加密工具，包括：
- AES-CBC 加解密 —— 用于请求/响应数据的加解密保护
- WatchPoint 算法 —— 用于视频进度上报的时间戳编码序列
- ev 签名算法 —— 基于 XOR 的自定义校验和生成

这些算法源自对智慧树前端 JavaScript 代码的逆向工程，以 Python 重新实现，
确保自动化操作时能与服务端的验证逻辑匹配。
"""
from __future__ import annotations

import json
from base64 import b64decode, b64encode
from typing import Any

from Crypto.Cipher import AES

# ── Constants ────────────────────────────────────────────────────────────────

# AES 加密固定使用的初始化向量（16 字节）
# 该值直接取自智慧树前端 JS 代码中的硬编码常量，不可更改
IV = b"1g3qqdh4jvbskb9x"

# 不同业务场景使用不同的 AES 密钥。
# 这种做法将不同类型数据的加密隔离：即使一个密钥泄露，其他功能的数据也仍然安全。
HOME_KEY = b"7q9oko0vqb3la20r"   # 主页相关接口的数据加密
AI_KEY = b"hw2fdlwcj4cs1mx7"     # AI 相关接口的数据加密
VIDEO_KEY = b"azp53h0kft7qi78q"  # 视频播放相关接口的数据加密（也是 Cipher 类的默认密钥）
QA_KEY = b"kcGOlISPkYKRksSK"     # 问答相关接口的数据加密
EXAM_KEY = b"onbfhdyvz8x7otrp"   # 考试相关接口的数据加密


# ── AES Cipher ───────────────────────────────────────────────────────────────


class Cipher:
    """AES-CBC encryption / decryption.

    AES-CBC 加密 / 解密工具类。

    Args:
        key: AES key (16 bytes). Defaults to VIDEO_KEY.
        iv: Initialisation vector (16 bytes). Defaults to IV.

    封装了 PyCryptodome 库的 AES-CBC 模式实现，自动处理 PKCS7 风格的填充与去填充，
    并提供针对 JSON 序列化的便捷加解密方法（encrypt_json / decrypt_json）。
    """

    def __init__(self, key: bytes = VIDEO_KEY, iv: bytes = IV) -> None:
        self.key = key
        self.iv = iv

    @staticmethod
    def pad(data: str) -> bytes:
        """对明文进行 PKCS7 风格填充。

        AES-CBC 要求输入数据长度必须是 16 字节的倍数。
        填充规则：需要填充 N 个字节时，每个填充字节的值都是 N。
        例如：原文长度 15 → 填充 1 个 ``\\x01``；原文长度 16 → 额外填充 16 个 ``\\x10``。

        Args:
            data: 待填充的原始明文字符串。

        Returns:
            填充后的字节序列（长度是 16 的倍数）。
        """
        pad_len = 16 - len(data) % 16
        return (data + chr(pad_len) * pad_len).encode()

    @staticmethod
    def unpad(data: bytes) -> str:
        """去除 PKCS7 填充，恢复原始明文。

        解密后的数据包含填充字节。根据最后一个字节的值确定需要去除的填充长度。

        Args:
            data: 解密后包含填充的字节序列。

        Returns:
            去除填充后的明文字符串。
        """
        raw = data.decode()
        return raw[: -ord(raw[-1])]

    def encrypt(self, data: str) -> str:
        """使用 AES-CBC 加密明文，返回 Base64 编码的密文字符串。

        Args:
            data: 待加密的明文字符串。

        Returns:
            Base64 编码后的密文字符串（可直接用于 HTTP 传输）。
        """
        cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
        return b64encode(cipher.encrypt(self.pad(data))).decode()

    def decrypt(self, data: str) -> str:
        """解密 Base64 编码的密文，返回原始明文。

        Args:
            data: Base64 编码的密文字符串。

        Returns:
            解密并去填充后的明文字符串。
        """
        cipher = AES.new(self.key, AES.MODE_CBC, self.iv)
        return self.unpad(cipher.decrypt(b64decode(data)))

    def encrypt_json(self, obj: Any) -> str:
        """Convenience: JSON-serialise *obj* then encrypt.

        便捷方法：先将 Python 对象序列化为紧凑格式的 JSON，再进行 AES 加密。

        使用 ``separators=(",", ":")`` 生成无空白字符的紧凑 JSON，
        这与智慧树前端的 JS 实现保持一致。

        Args:
            obj: 可 JSON 序列化的 Python 对象（通常是 dict 或 list）。

        Returns:
            Base64 编码的加密结果。
        """
        return self.encrypt(json.dumps(obj, separators=(",", ":")))

    def decrypt_json(self, data: str) -> Any:
        """Convenience: decrypt then JSON-deserialise.

        便捷方法：先解密 Base64 密文，再将结果从 JSON 反序列化为 Python 对象。

        Args:
            data: Base64 编码的密文字符串。

        Returns:
            反序列化后的 Python 对象（通常是 dict）。
        """
        raw = self.decrypt(data)
        # 去除解密后可能残留的末尾空白字符，避免 JSON 解析失败
        return json.loads(raw.strip())


# ── WatchPoint ───────────────────────────────────────────────────────────────


class WatchPoint:
    """Generates watch-point sequences for video progress reporting.

    生成用于视频进度上报的 "watch point" 时间戳序列。

    The watch point is a comma-separated list of integers that encode
    which time segments have been "watched".

    智慧树平台通过 watch point 机制来验证用户是否真实观看了视频：
    - 客户端每隔一小段时间记录一个编码位置
    - 服务器端通过检查这些位置的连续性和递增规律来判断是否存在刷课行为
    - 如果序列缺失太多或增长不自然，服务器可能判定为违规操作

    这种机制的目的是防止用户直接跳到视频末尾来获取观看时长。
    """

    _WP_INTERVAL = 2  # 相邻 watch point 之间的时间间隔（秒），值越小精度越高

    def __init__(self, init: int = 0) -> None:
        """初始化 WatchPoint 实例。

        Args:
            init: 初始位置的秒数。默认为 0。
        """
        # watch point 列表始终以 [0, 1] 开头作为起始标记
        self.wp: list[int] = [0, 1]
        # 最近一次记录的时间位置（秒），用于计算下次记录的起点
        self.last: int = int(init) or 1

    def add(self, end: int, start: int | None = None) -> None:
        """添加从 *start* 到 *end* 时间段的 watch point 记录。

        每隔 ``_WP_INTERVAL``（2 秒）生成一个编码点。如果未指定 start，
        则自动从上一次记录的 last 位置继续（即连续记录模式）。

        Args:
            end: 当前播放进度的结束时间（秒）。
            start: 起始时间（秒），为 None 时沿用上次记录的位置。
        """
        start = self.last if start is None else start
        end = int(end)
        self.last = end
        # 从 start 到 end，按固定步长生成编码点
        for t in range(start, end + 1)[:: self._WP_INTERVAL]:
            self.wp.append(self.gen(t))

    def get(self) -> str:
        """获取当前完整的 watch point 字符串。

        Returns:
            逗号分隔的编码序列，直接用于提交给服务器的参数。
        """
        return ",".join(map(str, self.wp))

    def reset(self, init: int = 0) -> None:
        """重置 watch point 序列。通常在开始观看新视频时调用。

        Args:
            init: 初始位置（秒），默认为 0。
        """
        self.wp = [0, 1]
        self.last = int(init) or 1

    @staticmethod
    def gen(time_sec: int) -> int:
        """将时间点编码为 watch point 值。

        编码公式：``time_sec // 5 + 2``。

        这是一个简单的线性映射，将连续的时间点映射为递增的整数值。
        服务器端通过检查这些值的递增规律来判定视频观看的有效性。
        除以 5 意味着每 5 秒的时间窗口映射到同一个编码值，
        这给了客户端一定的容错空间，避免因微小的时间偏差导致验证失败。

        Args:
            time_sec: 当前视频播放进度（秒）。

        Returns:
            编码后的 watch point 整数值。
        """
        return int(time_sec // 5 + 2)


# ── ev (XOR-based signing) ───────────────────────────────────────────────────


def get_ev(data: list, key: str = "zzpttjd") -> str:
    """Generate the ``ev`` checksum used by Zhihuishu APIs.

    生成智慧树 API 所需的 ``ev`` 校验和参数。

    Each character of the semicolon-joined data is XOR-ed with a
    repeating key; the result is hex-encoded and concatenated.

    ``ev`` 是一种基于 XOR 的自定义签名算法，源自智慧树前端 JS 代码的逆向分析。
    它将待校验数据以分号拼接成字符串，然后与重复的 XOR 密钥逐字节异或运算，
    结果转为十六进制后取后 4 位拼接。服务端使用同样的算法验证请求合法性，
    防止请求参数被篡改或伪造。

    Args:
        data: 需要参与签名计算的值列表（通常是请求参数的值）。
        key: XOR 密钥。默认值为 ``"zzpttjd"``（对应 d26666 的 ev 值）。

    Returns:
        十六进制编码的 ev 签名字符串。
    """
    key_bytes = [ord(c) for c in key]
    data_str = ";".join(map(str, data))
    ev = ""
    for i, ch in enumerate(data_str):
        xor_val = ord(ch) ^ key_bytes[i % len(key_bytes)]
        tmp = hex(xor_val).replace("0x", "")
        if len(tmp) < 2:
            tmp = "0" + tmp
        ev += tmp[-4:]  # 取后 4 位以对齐前端的 JS 实现；理论上取后 2 位也足够
    return ev


def rev_ev(ev: str, key: str = "zzpttjd") -> str:
    """Reverse ``get_ev`` (for debugging / testing).

    逆向还原 ``get_ev`` 的结果（主要用于调试和测试目的）。

    由于 XOR 运算是可逆的，该函数可以将 ev 字符串反向解析出原始数据。
    这在验证 ev 算法的正确性以及调试网络请求时非常有用。
    注意：该函数在生产代码中通常不会被调用。

    Args:
        ev: ``get_ev()`` 生成的十六进制校验字符串。
        key: XOR 密钥，必须与生成 ev 时使用的密钥一致。

    Returns:
        解码后的原始数据字符串（以分号分隔的原始值）。
    """
    key_bytes = [ord(c) for c in key]
    pairs = list(ev)
    codes: list[int] = []
    while pairs:
        d2, d1 = pairs.pop(), pairs.pop()
        codes.append(int(d1 + d2, 16))
    result = ""
    for i, code in enumerate(codes[::-1]):
        result += chr(code ^ key_bytes[i % len(key_bytes)])
    return result
